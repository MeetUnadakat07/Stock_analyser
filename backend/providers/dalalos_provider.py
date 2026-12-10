"""
DalalOS REST API Data Provider (https://dalalos.in / https://mcp.dalalos.in/v1).

Verified route -> JSON path -> unit mappings (from official DalalOS OpenAPI + REST docs):
- GET /stocks/{q}/derivatives-positioning -> data.pcr (ratio, unitless put/call OI ratio)
- GET /stocks/{q}/quote -> data.deliv_pct (percent 0..100); withheld/unavailable if
  envelope.exchange_prices in ("withheld", "not_for_redistribution")
- GET /stocks/{q}/shareholding -> data.periods[0].promoter_pct (percent 0..100)
- GET /stocks/{q}/pledge-trend -> data.latest_pledged_pct or data.periods[0].pledged_pct
  (percent 0..100, percent of promoter shares pledged)
- GET /stocks/{q}/peers -> data.peers[is_query=true].roce (fraction -> *100 to percent)
  plus peer valuation/ROCE comparison table in a single 1-credit call
- GET /stocks/{q}/financials?period_type=quarterly&limit=8 -> fallback ROCE derivation:
  TTM EBIT / average(total_debt + stockholders_equity) * 100 (labeled "derived")
- GET /search?q=<symbol>&limit=5 -> resolves renamed/merged/demerged NSE symbols
  (resolved_via = rename | merger | demerger_successor)

Credits & Rate Limits:
- Free plan limits: 10 requests/min and 2 concurrent; 50 REST credits/month.
- Configured via env DALALOS_REQUESTS_PER_MIN (default 8) and DALALOS_MAX_CONCURRENCY
  (default 2), with burst capacity >= 7 and blocking wait up to 30s instead of dropping.
- Failed or rate-limited calls are NEVER cached; HTTP 402 trips a daily circuit breaker.
- DALALOS_API_KEY is read strictly server-side from environment variables and never logged.
"""
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import os
import threading
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlencode
import requests

from backend.infra.cache import CacheBackend, TTLCache
from backend.infra.resilience import TokenBucketRateLimiter, retry_with_backoff
from backend.providers.base import (
    DerivativesProvider,
    DerivativesResult,
    FieldSnapshot,
    FundamentalsProvider,
    FundamentalsResult,
)
from backend.scoring_config import ALIAS_CACHE_TTL_SECONDS

logger = logging.getLogger(__name__)

DALALOS_BASE_URL = "https://mcp.dalalos.in/v1"
QUOTE_TTL_SECONDS = 12 * 3600          # 12 hours
DERIVATIVES_TTL_SECONDS = 12 * 3600    # 12 hours
LONG_TTL_SECONDS = 7 * 24 * 3600       # 7 days
DEFAULT_REQUESTS_PER_MIN = 8.0
DEFAULT_MAX_CONCURRENCY = 2
DEFAULT_RATE_LIMIT_WAIT_SECONDS = 30.0

_NON_APPLICABLE_TYPES = {"bank", "nbfc", "insurer"}


def _base_ticker(symbol: str) -> str:
    s = (symbol or "").strip().upper()
    if s.endswith(".NS") or s.endswith(".BO"):
        return s.rsplit(".", 1)[0]
    return s


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num
    except (TypeError, ValueError):
        return None


def _env_float(name: str, default: float, min_val: float = 0.5) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(min_val, float(raw))
    except ValueError:
        return default


def _env_int(name: str, default: int, min_val: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(min_val, int(raw))
    except ValueError:
        return default


def _utc_today_and_ttl(now_fn: Optional[Callable[[], datetime]] = None) -> tuple[str, int]:
    now = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    ttl = max(60, int((tomorrow - now).total_seconds()))
    return now.date().isoformat(), ttl


class _NonRetryableDalalOSError(Exception):
    def __init__(self, status_code: int, reason_code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.reason_code = reason_code
        self.message = message


class _TransientDalalOSError(Exception):
    def __init__(self, status_code: Optional[int], reason_code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.reason_code = reason_code
        self.message = message


class DalalOSClient:
    """
    HTTP client for DalalOS REST API v1 with Bearer auth, TTL cache, waiting
    token-bucket rate limiting, bounded concurrency, 402 daily circuit breaker,
    and strict key secrecy.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DALALOS_BASE_URL,
        cache: Optional[CacheBackend] = None,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        requests_per_min: Optional[float] = None,
        max_concurrency: Optional[int] = None,
        rate_limit_wait_seconds: float = DEFAULT_RATE_LIMIT_WAIT_SECONDS,
        http_get: Optional[Callable[..., Any]] = None,
        timeout: float = 15.0,
        sleep_fn: Optional[Callable[[float], None]] = None,
        now_fn: Optional[Callable[[], datetime]] = None,
    ):
        self._api_key = (
            api_key.strip() if api_key is not None else os.getenv("DALALOS_API_KEY", "").strip()
        )
        self.base_url = base_url.rstrip("/")
        self.cache = cache or TTLCache()

        rpm = (
            max(0.5, float(requests_per_min))
            if requests_per_min is not None
            else _env_float("DALALOS_REQUESTS_PER_MIN", DEFAULT_REQUESTS_PER_MIN)
        )
        burst_cap = max(7, int(math.ceil(rpm)))
        self.requests_per_min = rpm
        self.max_concurrency = (
            max(1, int(max_concurrency))
            if max_concurrency is not None
            else _env_int("DALALOS_MAX_CONCURRENCY", DEFAULT_MAX_CONCURRENCY)
        )
        self.rate_limit_wait_seconds = max(0.0, float(rate_limit_wait_seconds))

        if rate_limiter is not None:
            self.rate_limiter = rate_limiter
        else:
            rl_kwargs: Dict[str, Any] = {
                "rate_per_second": rpm / 60.0,
                "capacity": burst_cap,
            }
            if sleep_fn is not None:
                rl_kwargs["sleep_fn"] = sleep_fn
            self.rate_limiter = TokenBucketRateLimiter(**rl_kwargs)

        self._concurrency_sem = threading.Semaphore(self.max_concurrency)
        self._session = requests.Session()
        self._http_get = http_get or self._session.get
        self.timeout = timeout
        self._sleep_fn = sleep_fn
        self._now_fn = now_fn

        self._breaker_lock = threading.Lock()
        self._quota_exhausted_date: Optional[str] = None
        self.credits_charged_total: int = 0
        self.last_credits_by_path: Dict[str, int] = {}

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def _cache_key(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        qs = urlencode(sorted(params.items())) if params else ""
        return f"dalalos:v1:{path}?{qs}" if qs else f"dalalos:v1:{path}"

    def _quota_breaker_key(self, day_str: str) -> str:
        return f"dalalos:v1:circuit:quota_exhausted:{day_str}"

    def _is_quota_exhausted(self) -> bool:
        today, _ = _utc_today_and_ttl(self._now_fn)
        with self._breaker_lock:
            if self._quota_exhausted_date == today:
                return True
        if self.cache.get(self._quota_breaker_key(today)) is not None:
            with self._breaker_lock:
                self._quota_exhausted_date = today
            return True
        return False

    def _trip_quota_breaker(self) -> None:
        today, ttl = _utc_today_and_ttl(self._now_fn)
        with self._breaker_lock:
            self._quota_exhausted_date = today
        self.cache.set(self._quota_breaker_key(today), {"tripped": True}, ttl_seconds=ttl)
        logger.warning("DalalOS 402 quota_exhausted circuit breaker tripped for %s (TTL %ds).", today, ttl)

    def _error_envelope(
        self,
        reason_code: str,
        error: str,
        http_status: Optional[int] = None,
        source: str = "dalalos",
    ) -> Dict[str, Any]:
        return {
            "status": "error",
            "data": None,
            "source": source,
            "as_of": None,
            "cached_at": None,
            "exchange_prices": None,
            "reason_code": reason_code,
            "error": error,
            "http_status": http_status,
            "credits_charged": 0,
            "_cached": False,
        }

    def _request(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        ttl_seconds: int = LONG_TTL_SECONDS,
    ) -> Dict[str, Any]:
        """
        Execute GET request against DalalOS with cache-first lookup.
        Only HTTP 200 status='success' answers are cached; skipped/failed calls
        are NEVER cached. HTTP 402 trips a rest-of-day circuit breaker.
        """
        cache_key = self._cache_key(path, params)
        cached_val = self.cache.get(cache_key)
        if cached_val is not None:
            payload, _ = cached_val
            out = dict(payload)
            out["_cached"] = True
            return out

        if not self.is_configured:
            return self._error_envelope(
                reason_code="unconfigured",
                error="DALALOS_API_KEY is not configured.",
                source="unavailable",
            )

        if self._is_quota_exhausted():
            return self._error_envelope(
                reason_code="quota_exhausted",
                error="quota_exhausted: DalalOS monthly REST credit quota exhausted for today (HTTP 402 circuit breaker active).",
                http_status=402,
            )

        if not self.rate_limiter.acquire(max_wait=self.rate_limit_wait_seconds):
            wait_secs = int(round(self.rate_limit_wait_seconds))
            return self._error_envelope(
                reason_code="rate_limited_local",
                error=f"rate_limited_local: waited {wait_secs}s",
                http_status=None,
            )

        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }

        def _do_call() -> Dict[str, Any]:
            with self._concurrency_sem:
                try:
                    resp = self._http_get(
                        url,
                        params=params,
                        headers=headers,
                        timeout=self.timeout,
                    )
                except requests.RequestException as exc:
                    raise _TransientDalalOSError(
                        None,
                        "network_error",
                        f"network_error: DalalOS request failed ({type(exc).__name__}).",
                    )

            code = getattr(resp, "status_code", 200)
            resp_headers = getattr(resp, "headers", None) or {}
            raw_credits = None
            if hasattr(resp_headers, "get"):
                raw_credits = resp_headers.get("X-DalalOS-Credits-Charged")
            credits_charged: Optional[int] = None
            if raw_credits is not None:
                try:
                    credits_charged = int(raw_credits)
                except (TypeError, ValueError):
                    credits_charged = None

            try:
                body = resp.json() if getattr(resp, "text", None) or hasattr(resp, "json") else {}
                if not isinstance(body, dict):
                    body = {}
            except (ValueError, json.JSONDecodeError):
                body = {}

            reason = body.get("reason_code") or ""
            err_msg = body.get("error") or ""

            if code in (401, 403):
                raise _NonRetryableDalalOSError(
                    code,
                    "auth_error",
                    f"auth_error: DalalOS authentication/plan authorization failed (HTTP {code}: {reason or 'unauthorized'}).",
                )
            if code == 402:
                raise _NonRetryableDalalOSError(
                    402,
                    "quota_exhausted",
                    "quota_exhausted: DalalOS monthly REST credit quota exhausted (HTTP 402).",
                )
            if code == 404:
                raise _NonRetryableDalalOSError(
                    404,
                    reason or "not_found",
                    "no_data: Ticker not found in DalalOS (HTTP 404).",
                )
            if code == 400:
                raise _NonRetryableDalalOSError(
                    400,
                    reason or "bad_request",
                    f"bad_request: DalalOS rejected request (HTTP 400: {err_msg or reason}).",
                )
            if code == 429:
                raise _TransientDalalOSError(
                    429,
                    "rate_limited_remote",
                    "rate_limited_remote: DalalOS upstream rate limit exceeded (HTTP 429).",
                )
            if code >= 500:
                raise _TransientDalalOSError(
                    code,
                    reason or "server_error",
                    f"server_error: DalalOS upstream error (HTTP {code}).",
                )
            if code >= 400:
                raise _NonRetryableDalalOSError(
                    code,
                    reason or "http_error",
                    f"http_error: DalalOS returned HTTP {code}.",
                )

            if credits_charged is not None:
                self.credits_charged_total += credits_charged
                self.last_credits_by_path[path] = credits_charged
            logger.info("DalalOS %s -> HTTP %s (credits=%s)", path, code, credits_charged)

            return {
                "status": body.get("status", "success"),
                "data": body.get("data"),
                "source": body.get("source") or "dalalos",
                "as_of": body.get("as_of"),
                "cached_at": body.get("cached_at"),
                "exchange_prices": body.get("exchange_prices"),
                "resolved_via": body.get("resolved_via"),
                "reason_code": body.get("reason_code"),
                "error": body.get("error"),
                "stale": bool(body.get("stale", False)),
                "http_status": code,
                "credits_charged": credits_charged,
                "_cached": False,
            }

        retry_kwargs: Dict[str, Any] = {
            "max_retries": 2,
            "initial_delay": 0.5,
            "retry_exceptions": (_TransientDalalOSError,),
            "non_retry_exceptions": (_NonRetryableDalalOSError,),
        }
        if self._sleep_fn is not None:
            retry_kwargs["sleep_fn"] = self._sleep_fn

        try:
            result = retry_with_backoff(_do_call, **retry_kwargs)
            # Only cache HTTP 200 status='success' responses (including legitimate no_data).
            if result.get("status") == "success":
                self.cache.set(cache_key, result, ttl_seconds=ttl_seconds)
            return result
        except _NonRetryableDalalOSError as exc:
            logger.warning("DalalOS %s -> HTTP %s (%s)", path, exc.status_code, exc.reason_code)
            if exc.status_code == 402:
                self._trip_quota_breaker()
            return self._error_envelope(
                reason_code=exc.reason_code,
                error=exc.message,
                http_status=exc.status_code,
            )
        except _TransientDalalOSError as exc:
            logger.warning("DalalOS %s transient failure after retries: %s", path, exc.message)
            return self._error_envelope(
                reason_code=exc.reason_code,
                error=exc.message,
                http_status=exc.status_code,
            )

    def fetch_derivatives_positioning(self, symbol: str) -> Dict[str, Any]:
        base = _base_ticker(symbol)
        return self._request(
            f"/stocks/{base}/derivatives-positioning", ttl_seconds=DERIVATIVES_TTL_SECONDS
        )

    def fetch_quote(self, symbol: str) -> Dict[str, Any]:
        base = _base_ticker(symbol)
        return self._request(f"/stocks/{base}/quote", ttl_seconds=QUOTE_TTL_SECONDS)

    def fetch_shareholding(self, symbol: str) -> Dict[str, Any]:
        base = _base_ticker(symbol)
        return self._request(f"/stocks/{base}/shareholding", ttl_seconds=LONG_TTL_SECONDS)

    def fetch_pledge_trend(self, symbol: str) -> Dict[str, Any]:
        base = _base_ticker(symbol)
        return self._request(f"/stocks/{base}/pledge-trend", ttl_seconds=LONG_TTL_SECONDS)

    def fetch_peers(self, symbol: str, limit: int = 8) -> Dict[str, Any]:
        base = _base_ticker(symbol)
        return self._request(
            f"/stocks/{base}/peers",
            params={"limit": int(limit)},
            ttl_seconds=LONG_TTL_SECONDS,
        )

    def fetch_financials(self, symbol: str) -> Dict[str, Any]:
        base = _base_ticker(symbol)
        return self._request(
            f"/stocks/{base}/financials",
            params={"period_type": "quarterly", "limit": 8},
            ttl_seconds=LONG_TTL_SECONDS,
        )

    def resolve_symbol(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Resolve a renamed / merged / demerged NSE symbol via ONE GET /search?q=<symbol> call.
        Caches verified resolved symbols for 30 days. Never caches failed/skipped lookups.
        """
        base = _base_ticker(symbol)
        if not base or not self.is_configured:
            return None

        resolve_cache_key = f"dalalos:v1:symbol_resolve:{base}"
        cached_hit = self.cache.get(resolve_cache_key)
        if cached_hit is not None:
            payload, _ = cached_hit
            out = dict(payload)
            out["cached"] = True
            return out

        env = self._request("/search", params={"q": base, "limit": 5}, ttl_seconds=ALIAS_CACHE_TTL_SECONDS)
        if env.get("status") != "success":
            return None

        data = env.get("data")
        if isinstance(data, dict):
            rows = data.get("results") or data.get("matches") or []
        elif isinstance(data, list):
            rows = data
        else:
            rows = []

        if not rows:
            return None

        chosen: Optional[Dict[str, Any]] = None
        for row in rows:
            if not isinstance(row, dict):
                continue
            via = (row.get("resolved_via") or env.get("resolved_via") or "").strip()
            sym = (row.get("nse_symbol") or "").strip().upper()
            if sym and via in ("rename", "merger", "demerger_successor", "common_name"):
                chosen = row
                break
        if chosen is None:
            for row in rows:
                if isinstance(row, dict) and (row.get("nse_symbol") or "").strip():
                    chosen = row
                    break

        if chosen is None:
            return None

        resolved_sym = (chosen.get("nse_symbol") or "").strip().upper()
        if not resolved_sym:
            return None

        resolution = {
            "original_symbol": base,
            "resolved_symbol": resolved_sym,
            "resolved_via": (chosen.get("resolved_via") or env.get("resolved_via") or "search").strip(),
            "company_name": chosen.get("name"),
            "cached": False,
        }
        self.cache.set(resolve_cache_key, resolution, ttl_seconds=ALIAS_CACHE_TTL_SECONDS)
        return resolution


def _derive_roce_from_financials(fin_env: Dict[str, Any]) -> FieldSnapshot:
    """
    Fallback ROCE computation from GET /stocks/{q}/financials:
      ROCE = TTM EBIT / average(total_debt + stockholders_equity)
    Result normalized to percent and explicitly labeled "derived".
    """
    cached = bool(fin_env.get("_cached", False))
    data = fin_env.get("data")
    if not isinstance(data, dict) or fin_env.get("status") != "success":
        return FieldSnapshot(
            value=None,
            as_of=None,
            source="unavailable",
            status="unavailable",
            cached=cached,
            note=fin_env.get("error") or "no_data: DalalOS financials unavailable for ROCE derivation.",
        )

    comp_type = (data.get("company_type") or "").strip().lower()
    if comp_type in _NON_APPLICABLE_TYPES:
        return FieldSnapshot(
            value=None,
            as_of=fin_env.get("as_of"),
            source="unavailable",
            status="unavailable",
            cached=cached,
            note=f"not_applicable: ROCE is not applicable to {comp_type} entities.",
        )

    periods: List[Dict[str, Any]] = data.get("periods") or []
    ttm: Dict[str, Any] = data.get("ttm") or {}

    ttm_ebit = _to_float(ttm.get("operating_income"))
    if ttm_ebit is None:
        ttm_ebit = _to_float(ttm.get("ebit_ex_other_income"))
    if ttm_ebit is None and len(periods) >= 4:
        q_ebits = [
            _to_float((p.get("income") or {}).get("operating_income"))
            or _to_float((p.get("income") or {}).get("ebit_ex_other_income"))
            for p in periods[:4]
        ]
        if all(v is not None for v in q_ebits):
            ttm_ebit = sum(float(v) for v in q_ebits if v is not None)

    ce_points: List[float] = []
    for p in periods:
        bs = p.get("balance_sheet") or {}
        eq = _to_float(bs.get("stockholders_equity"))
        debt = _to_float(bs.get("total_debt"))
        if eq is not None and debt is not None:
            ce_points.append(debt + eq)

    avg_ce: Optional[float] = None
    if len(ce_points) >= 5:
        avg_ce = (ce_points[0] + ce_points[4]) / 2.0
    elif len(ce_points) >= 2:
        avg_ce = (ce_points[0] + ce_points[-1]) / 2.0
    elif len(ce_points) == 1:
        avg_ce = ce_points[0]

    if ttm_ebit is None or avg_ce is None or avg_ce <= 0:
        return FieldSnapshot(
            value=None,
            as_of=fin_env.get("as_of"),
            source="unavailable",
            status="unavailable",
            cached=cached,
            note="no_data: Insufficient TTM EBIT or capital employed inputs in DalalOS financials.",
        )

    roce_pct = round((ttm_ebit / avg_ce) * 100.0, 2)
    as_of = (
        fin_env.get("as_of")
        or ttm.get("period_end")
        or (periods[0].get("period_end") if periods else None)
        or fin_env.get("cached_at")
    )
    return FieldSnapshot(
        value=roce_pct,
        as_of=as_of,
        source="dalalos (derived)",
        status="ok",
        cached=cached,
        note="Derived from DalalOS TTM EBIT / average(total_debt + stockholders_equity) (derived).",
    )


class DalalOSFundamentalsProvider(FundamentalsProvider):
    """
    Official DalalOS provider for SEBI/BSE-sourced promoter holding %, promoter pledge %,
    and ROCE % (from /peers single call, with TTM financials derivation fallback).
    """

    provider_name = "dalalos"

    def __init__(self, client: Optional[DalalOSClient] = None):
        self.client = client or DalalOSClient()

    def fetch_fundamentals(self, symbol: str) -> FundamentalsResult:
        base = _base_ticker(symbol)
        if not self.client.is_configured:
            unconf = lambda label: FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unconfigured",
                cached=False,
                note=f"{label}: DALALOS_API_KEY not configured.",
            )
            return FundamentalsResult(
                fields={
                    "promoter_holding_pct": unconf("Promoter Holding %"),
                    "promoter_pledge_pct": unconf("Promoter Pledge %"),
                    "roce_pct": unconf("ROCE %"),
                },
                source_notes=["DalalOS unconfigured (set DALALOS_API_KEY)."],
            )

        fields: Dict[str, FieldSnapshot] = {}
        notes: List[str] = []
        company_name: Optional[str] = None
        sector: Optional[str] = None

        # Sequential per-ticker DalalOS calls
        # 1. Promoter Holding % -> GET /stocks/{q}/shareholding
        shp_env = self.client.fetch_shareholding(base)
        shp_cached = bool(shp_env.get("_cached", False))
        shp_data = shp_env.get("data")
        if shp_env.get("status") == "success" and isinstance(shp_data, dict):
            company_name = company_name or shp_data.get("name")
            periods = shp_data.get("periods") or []
            latest = periods[0] if periods and isinstance(periods[0], dict) else {}
            prom_pct = _to_float(latest.get("promoter_pct"))
            as_of = shp_env.get("as_of") or latest.get("period_end") or shp_env.get("cached_at")
            if prom_pct is not None:
                fields["promoter_holding_pct"] = FieldSnapshot(
                    value=round(prom_pct, 2),
                    as_of=as_of,
                    source="dalalos",
                    status="ok",
                    cached=shp_cached,
                    note="From BSE/SEBI shareholding pattern via DalalOS.",
                )
            else:
                reason = shp_env.get("reason_code") or "no_data"
                fields["promoter_holding_pct"] = FieldSnapshot(
                    value=None,
                    as_of=as_of,
                    source="unavailable",
                    status="unavailable",
                    cached=shp_cached,
                    note=f"{reason}: DalalOS shareholding returned no promoter holding data for {base}.",
                )
        else:
            fields["promoter_holding_pct"] = FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unavailable",
                cached=shp_cached,
                note=shp_env.get("error") or f"{shp_env.get('reason_code') or 'no_data'}: DalalOS shareholding unavailable.",
            )

        # 2. Promoter Pledge % -> GET /stocks/{q}/pledge-trend
        pledge_env = self.client.fetch_pledge_trend(base)
        pledge_cached = bool(pledge_env.get("_cached", False))
        pledge_data = pledge_env.get("data")
        if pledge_env.get("status") == "success" and isinstance(pledge_data, dict):
            company_name = company_name or pledge_data.get("name")
            periods = pledge_data.get("periods") or []
            latest = periods[0] if periods and isinstance(periods[0], dict) else {}
            disclosed = latest.get("pledge_disclosed", True)
            raw_pledge = _to_float(pledge_data.get("latest_pledged_pct"))
            if raw_pledge is None:
                raw_pledge = _to_float(latest.get("pledged_pct"))
            as_of = pledge_env.get("as_of") or latest.get("period_end") or pledge_env.get("cached_at")
            if disclosed is False:
                fields["promoter_pledge_pct"] = FieldSnapshot(
                    value=None,
                    as_of=as_of,
                    source="unavailable",
                    status="unavailable",
                    cached=pledge_cached,
                    note="not_applicable: Promoter pledge not disclosed for this filing.",
                )
            elif raw_pledge is None:
                reason = pledge_env.get("reason_code") or "no_data"
                fields["promoter_pledge_pct"] = FieldSnapshot(
                    value=None,
                    as_of=as_of,
                    source="unavailable",
                    status="unavailable",
                    cached=pledge_cached,
                    note=f"{reason}: Promoter pledge % unavailable in DalalOS pledge-trend for {base}.",
                )
            else:
                fields["promoter_pledge_pct"] = FieldSnapshot(
                    value=round(raw_pledge, 2),
                    as_of=as_of,
                    source="dalalos",
                    status="ok",
                    cached=pledge_cached,
                    note="From BSE/SEBI encumbrance filing via DalalOS.",
                )
        else:
            fields["promoter_pledge_pct"] = FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unavailable",
                cached=pledge_cached,
                note=pledge_env.get("error") or f"{pledge_env.get('reason_code') or 'no_data'}: DalalOS pledge-trend unavailable.",
            )

        # 3. ROCE % -> GET /stocks/{q}/peers (unit: fraction -> *100), fallback /financials
        peers_env = self.client.fetch_peers(base)
        peers_cached = bool(peers_env.get("_cached", False))
        peers_data = peers_env.get("data")
        roce_snap: Optional[FieldSnapshot] = None
        should_try_financials = False

        if peers_env.get("status") == "success" and isinstance(peers_data, dict):
            company_name = company_name or peers_data.get("query_name")
            peer_rows = peers_data.get("peers") or []
            query_row = next(
                (
                    r
                    for r in peer_rows
                    if isinstance(r, dict)
                    and (r.get("is_query") is True or (r.get("nse_symbol") or "").upper() == base)
                ),
                None,
            )
            if query_row is not None:
                comp_type = (query_row.get("company_type") or "").strip().lower()
                null_reasons = query_row.get("null_reasons") or {}
                raw_roce = _to_float(query_row.get("roce"))
                as_of = peers_env.get("as_of") or peers_env.get("cached_at")
                if raw_roce is not None:
                    roce_snap = FieldSnapshot(
                        value=round(raw_roce * 100.0, 2),
                        as_of=as_of,
                        source="dalalos",
                        status="ok",
                        cached=peers_cached,
                        note="TTM EBIT / average capital employed (debt + equity) from DalalOS.",
                    )
                elif (
                    comp_type in _NON_APPLICABLE_TYPES
                    or null_reasons.get("roce") == "not_applicable_company_type"
                ):
                    roce_snap = FieldSnapshot(
                        value=None,
                        as_of=as_of,
                        source="unavailable",
                        status="unavailable",
                        cached=peers_cached,
                        note=f"not_applicable: ROCE is not applicable to {comp_type or 'financial'} entities.",
                    )
                else:
                    should_try_financials = True
            else:
                should_try_financials = True
        elif peers_env.get("reason_code") not in (
            "auth_error",
            "quota_exhausted",
            "rate_limited_local",
            "rate_limited_remote",
            "not_found",
        ):
            should_try_financials = True

        if roce_snap is None and should_try_financials:
            fin_env = self.client.fetch_financials(base)
            fin_data = fin_env.get("data")
            if isinstance(fin_data, dict):
                company_name = company_name or fin_data.get("name")
                sector = sector or fin_data.get("sector")
            roce_snap = _derive_roce_from_financials(fin_env)
        elif roce_snap is None:
            roce_snap = FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unavailable",
                cached=peers_cached,
                note=peers_env.get("error") or f"{peers_env.get('reason_code') or 'no_data'}: DalalOS ROCE unavailable.",
            )

        fields["roce_pct"] = roce_snap
        if any(s.status == "ok" for s in fields.values()):
            notes.append("Indian shareholding/pledge and ROCE sourced from DalalOS (BSE/SEBI XBRL).")
        else:
            notes.append("DalalOS fundamentals returned no data or encountered a limit.")

        return FundamentalsResult(
            company_name=company_name,
            sector=sector,
            fields=fields,
            source_notes=notes,
        )


class DalalOSDerivativesProvider(DerivativesProvider):
    """
    Official DalalOS provider for:
    - PCR via GET /stocks/{q}/derivatives-positioning (data.pcr)
    - Delivery % via GET /stocks/{q}/quote (data.deliv_pct), strictly respecting
      envelope.exchange_prices redistribution limits ("withheld" / "not_for_redistribution").
    """

    provider_name = "dalalos"

    def __init__(self, client: Optional[DalalOSClient] = None):
        self.client = client or DalalOSClient()

    def fetch_derivatives_and_flows(self, symbol: str) -> DerivativesResult:
        base = _base_ticker(symbol)
        if not self.client.is_configured:
            return DerivativesResult(
                fields={
                    "pcr": FieldSnapshot(
                        value=None,
                        as_of=None,
                        source="unavailable",
                        status="unconfigured",
                        cached=False,
                        note="DALALOS_API_KEY not configured.",
                    ),
                    "delivery_pct": FieldSnapshot(
                        value=None,
                        as_of=None,
                        source="unavailable",
                        status="unconfigured",
                        cached=False,
                        note="DALALOS_API_KEY not configured.",
                    ),
                },
                source_notes=["DalalOS derivatives/delivery unconfigured (set DALALOS_API_KEY)."],
            )

        fields: Dict[str, FieldSnapshot] = {}
        notes: List[str] = []

        # 1. PCR -> GET /stocks/{q}/derivatives-positioning
        deriv_env = self.client.fetch_derivatives_positioning(base)
        deriv_cached = bool(deriv_env.get("_cached", False))
        deriv_data = deriv_env.get("data")
        if deriv_env.get("status") == "success" and isinstance(deriv_data, dict):
            raw_pcr = _to_float(deriv_data.get("pcr"))
            as_of = deriv_env.get("as_of") or deriv_data.get("trade_date") or deriv_env.get("cached_at")
            if raw_pcr is not None:
                fields["pcr"] = FieldSnapshot(
                    value=round(raw_pcr, 4),
                    as_of=as_of,
                    source="dalalos",
                    status="ok",
                    cached=deriv_cached,
                    note="NSE F&O Put-Call OI ratio from DalalOS.",
                )
            else:
                reason = deriv_env.get("reason_code") or "no_data"
                label = "not_applicable" if reason == "not_applicable" else "no_data"
                fields["pcr"] = FieldSnapshot(
                    value=None,
                    as_of=as_of,
                    source="unavailable",
                    status="unavailable",
                    cached=deriv_cached,
                    note=f"{label}: No NSE F&O PCR available for {base}.",
                )
        else:
            fields["pcr"] = FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unavailable",
                cached=deriv_cached,
                note=deriv_env.get("error") or f"{deriv_env.get('reason_code') or 'no_data'}: DalalOS derivatives-positioning unavailable.",
            )

        # 2. Delivery % -> GET /stocks/{q}/quote (must honor exchange_prices flag)
        quote_env = self.client.fetch_quote(base)
        quote_cached = bool(quote_env.get("_cached", False))
        quote_data = quote_env.get("data")
        exch_flag = (quote_env.get("exchange_prices") or "").strip().lower()
        as_of_q = (
            quote_env.get("as_of")
            or ((quote_data.get("week52") or {}).get("as_of") if isinstance(quote_data, dict) else None)
            or quote_env.get("cached_at")
        )

        if exch_flag in ("withheld", "not_for_redistribution"):
            fields["delivery_pct"] = FieldSnapshot(
                value=None,
                as_of=as_of_q,
                source="unavailable",
                status="unavailable",
                cached=quote_cached,
                note=(
                    f"Delivery % unavailable: DalalOS marked exchange_prices='{exch_flag}' "
                    "(exchange redistribution restriction)."
                ),
            )
            notes.append(f"DalalOS quote flagged exchange_prices='{exch_flag}'; delivery_pct withheld.")
        elif quote_env.get("status") == "success" and isinstance(quote_data, dict):
            raw_deliv = _to_float(quote_data.get("deliv_pct"))
            if raw_deliv is not None:
                fields["delivery_pct"] = FieldSnapshot(
                    value=round(raw_deliv, 2),
                    as_of=as_of_q,
                    source="dalalos",
                    status="ok",
                    cached=quote_cached,
                    note="NSE EOD delivery % from DalalOS quote (internal use; exchange limits may apply).",
                )
            else:
                reason = quote_env.get("reason_code") or "no_data"
                fields["delivery_pct"] = FieldSnapshot(
                    value=None,
                    as_of=as_of_q,
                    source="unavailable",
                    status="unavailable",
                    cached=quote_cached,
                    note=f"{reason}: Delivery % absent in DalalOS quote for {base}.",
                )
        else:
            fields["delivery_pct"] = FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unavailable",
                cached=quote_cached,
                note=quote_env.get("error") or f"{quote_env.get('reason_code') or 'no_data'}: DalalOS quote unavailable.",
            )

        return DerivativesResult(fields=fields, source_notes=notes)
