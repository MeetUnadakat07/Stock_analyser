"""
Pluggable Indian Market Providers (Upstox Official Developer API & NSE Official File/Feed Adapter)
with explicit Terms-of-Use documentation and graceful degradation.

Source Terms & Fragility Assessment:
1. NSE India Web Portal (nseindia.com/api/*):
   - Terms of Use explicitly prohibit systematic/automated scraping and redistribution without
     a commercial license from NSE Data & Analytics Limited.
   - Endpoints are protected by Akamai Bot Manager (returning HTTP 401/403 without browser
     session cookies). This codebase NEVER spoofs headers/cookies to bypass WAF controls.
   - Instead, OfficialNseFileProvider ingests user-supplied official NSE EOD MTO delivery CSVs
     and SEBI Reg-31 shareholding JSON/CSV files from OFFICIAL_FEED_DIR, and degrades gracefully
     to None with status='restricted' when absent.

2. Upstox Developer API v2 (api.upstox.com):
   - Official, documented REST API with zero monthly subscription fee for personal analytics.
   - Requires a daily OAuth 2.0 access token via UPSTOX_ACCESS_TOKEN environment variable
     and an instrument_key mapping (via UPSTOX_INSTRUMENT_MAP_JSON or NSE_EQ|ISIN).
   - Without UPSTOX_ACCESS_TOKEN, degrades gracefully to None with status='unconfigured'.
"""
import csv
import json
import logging
import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional
import requests

from backend.infra.cache import CacheBackend, TTLCache, utc_now_iso
from backend.infra.resilience import RateLimitExceeded, TokenBucketRateLimiter, retry_with_backoff
from backend.providers.base import (
    DerivativesProvider,
    DerivativesResult,
    FieldSnapshot,
    FundamentalsProvider,
    FundamentalsResult,
)

logger = logging.getLogger(__name__)

NSE_TERMS_NOTE = (
    "Direct automated scraping of nseindia.com is disabled (NSE Terms prohibit automated "
    "extraction and Akamai WAF blocks unauthenticated clients). Provide official NSE MTO / "
    "SEBI Reg-31 files in OFFICIAL_FEED_DIR or connect a licensed NSE Data & Analytics feed."
)


def _base_ticker(symbol: str) -> str:
    s = symbol.strip().upper()
    if s.endswith(".NS") or s.endswith(".BO"):
        return s.rsplit(".", 1)[0]
    return s


class UpstoxDerivativesProvider(DerivativesProvider):
    """
    Official Upstox Developer API v2 provider for Option Chain / Put-Call Ratio (PCR).
    Requires UPSTOX_ACCESS_TOKEN and an instrument key (e.g. 'NSE_EQ|INE002A01018' via
    UPSTOX_INSTRUMENT_MAP_JSON or passed mapping).
    """

    provider_name = "upstox_v2"
    BASE_URL = "https://api.upstox.com/v2"

    def __init__(
        self,
        access_token: Optional[str] = None,
        instrument_map: Optional[Dict[str, str]] = None,
        cache: Optional[CacheBackend] = None,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        ttl_seconds: int = 300,
        http_get: Callable[..., Any] = requests.get,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ):
        self.access_token = (
            access_token if access_token is not None else os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
        )
        if instrument_map is not None:
            self.instrument_map = instrument_map
        else:
            raw_map = os.getenv("UPSTOX_INSTRUMENT_MAP_JSON", "").strip()
            try:
                self.instrument_map = json.loads(raw_map) if raw_map else {}
            except json.JSONDecodeError:
                self.instrument_map = {}

        self.cache = cache or TTLCache()
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter(rate_per_second=5.0, capacity=10)
        self.ttl_seconds = ttl_seconds
        self.http_get = http_get
        self._sleep_fn = sleep_fn

    def fetch_derivatives_and_flows(self, symbol: str) -> DerivativesResult:
        base = _base_ticker(symbol)
        if not self.access_token:
            return DerivativesResult(
                fields={
                    "pcr": FieldSnapshot(
                        value=None,
                        as_of=None,
                        source=self.provider_name,
                        status="unconfigured",
                        note="Set UPSTOX_ACCESS_TOKEN (free Upstox Developer OAuth token) for official PCR/Option Chain.",
                    )
                },
                source_notes=["Upstox Option Chain provider unconfigured (no UPSTOX_ACCESS_TOKEN)."],
            )

        instrument_key = self.instrument_map.get(base) or self.instrument_map.get(symbol.upper())
        if not instrument_key:
            return DerivativesResult(
                fields={
                    "pcr": FieldSnapshot(
                        value=None,
                        as_of=None,
                        source=self.provider_name,
                        status="unconfigured",
                        note=f"No Upstox instrument_key mapped for {base} in UPSTOX_INSTRUMENT_MAP_JSON.",
                    )
                },
                source_notes=[f"Upstox instrument_key not mapped for {base}."],
            )

        cache_key = f"upstox:pcr:{base}"
        cached_hit = self.cache.get(cache_key)
        if cached_hit is not None:
            payload, _ = cached_hit
            return DerivativesResult(
                fields={
                    "pcr": FieldSnapshot(
                        value=payload["pcr"],
                        as_of=payload["as_of"],
                        source=self.provider_name,
                        status="ok",
                        cached=True,
                        note=payload.get("note"),
                    )
                },
                source_notes=[f"PCR from cached Upstox Option Chain ({base})."],
            )

        def _query() -> Dict[str, Any]:
            if not self.rate_limiter.acquire(max_wait=5.0):
                raise RateLimitExceeded("Upstox API rate limit reached.")

            headers = {
                "Accept": "application/json",
                "Authorization": f"Bearer {self.access_token}",
            }
            # Fetch active option contracts or market PCR endpoint
            resp = self.http_get(
                f"{self.BASE_URL}/option/contract",
                params={"instrument_key": instrument_key},
                headers=headers,
                timeout=10,
            )
            if resp.status_code == 401:
                raise PermissionError("Upstox access token expired or invalid (HTTP 401).")
            if resp.status_code == 429 or resp.status_code >= 500:
                raise RuntimeError(f"Upstox transient HTTP {resp.status_code}")
            if resp.status_code != 200:
                raise ValueError(f"Upstox HTTP {resp.status_code}")

            contracts = (resp.json() or {}).get("data") or []
            if not contracts:
                raise ValueError(f"No F&O option contracts available on Upstox for {base}.")

            expiry_date = contracts[0].get("expiry")
            chain_resp = self.http_get(
                f"{self.BASE_URL}/option/chain",
                params={"instrument_key": instrument_key, "expiry_date": expiry_date},
                headers=headers,
                timeout=10,
            )
            if chain_resp.status_code == 429 or chain_resp.status_code >= 500:
                raise RuntimeError(f"Upstox chain transient HTTP {chain_resp.status_code}")
            if chain_resp.status_code != 200:
                raise ValueError(f"Upstox option/chain HTTP {chain_resp.status_code}")

            rows = (chain_resp.json() or {}).get("data") or []
            total_call_oi = 0.0
            total_put_oi = 0.0
            for strike in rows:
                call_oi = (strike.get("call_options") or {}).get("market_data", {}).get("oi") or 0.0
                put_oi = (strike.get("put_options") or {}).get("market_data", {}).get("oi") or 0.0
                total_call_oi += float(call_oi)
                total_put_oi += float(put_oi)

            if total_call_oi <= 0:
                raise ValueError("Call OI is zero; cannot compute PCR.")

            pcr = round(total_put_oi / total_call_oi, 2)
            as_of = utc_now_iso()
            return {
                "pcr": pcr,
                "as_of": as_of,
                "note": f"Computed from Upstox Option Chain (expiry {expiry_date}, Put OI / Call OI).",
            }

        retry_kwargs: Dict[str, Any] = {
            "max_retries": 2,
            "initial_delay": 0.5,
            "non_retry_exceptions": (PermissionError, ValueError, RateLimitExceeded),
        }
        if self._sleep_fn is not None:
            retry_kwargs["sleep_fn"] = self._sleep_fn

        try:
            res = retry_with_backoff(_query, **retry_kwargs)
            self.cache.set(cache_key, res, self.ttl_seconds)
            return DerivativesResult(
                fields={
                    "pcr": FieldSnapshot(
                        value=res["pcr"],
                        as_of=res["as_of"],
                        source=self.provider_name,
                        status="ok",
                        cached=False,
                        note=res["note"],
                    )
                },
                source_notes=[f"PCR computed via Upstox API v2 ({base})."],
            )
        except Exception as exc:
            logger.warning("Upstox PCR fetch failed for %s: %s", base, exc)
            return DerivativesResult(
                fields={
                    "pcr": FieldSnapshot(
                        value=None,
                        as_of=None,
                        source=self.provider_name,
                        status="error",
                        note=f"Upstox PCR unavailable ({exc}).",
                    )
                },
                source_notes=[f"Upstox PCR error for {base}: {exc}"],
            )


class OfficialNseFileProvider:
    """
    Reads user-provided official NSE EOD MTO delivery CSV/DAT and SEBI Reg-31
    shareholding JSON/CSV files from OFFICIAL_FEED_DIR.

    Expected optional files inside OFFICIAL_FEED_DIR:
    - delivery_mto.csv: columns [SYMBOL, SERIES, DELIVERY_PCT, AS_OF] (or NSE MTO format)
    - shareholding.json: {"RELIANCE": {"promoter_holding_pct": 50.3, "promoter_pledge_pct": 0.0, "as_of": "2026-09-30T00:00:00Z"}}
    """

    provider_name = "official_nse_file_feed"

    def __init__(self, feed_dir: Optional[str] = None):
        raw_dir = feed_dir if feed_dir is not None else os.getenv("OFFICIAL_FEED_DIR", "").strip()
        self.feed_dir = Path(raw_dir) if raw_dir else None

    def get_delivery_pct(self, symbol: str) -> FieldSnapshot:
        base = _base_ticker(symbol)
        if not self.feed_dir or not (self.feed_dir / "delivery_mto.csv").exists():
            return FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="restricted",
                note=NSE_TERMS_NOTE,
            )

        path = self.feed_dir / "delivery_mto.csv"
        try:
            with path.open("r", encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                for row in reader:
                    sym = (row.get("SYMBOL") or row.get("symbol") or "").strip().upper()
                    series = (row.get("SERIES") or row.get("series") or "EQ").strip().upper()
                    if sym == base and series == "EQ":
                        raw_pct = row.get("DELIVERY_PCT") or row.get("delivery_pct")
                        if raw_pct is not None and str(raw_pct).strip() != "":
                            as_of = (row.get("AS_OF") or row.get("as_of") or "").strip() or utc_now_iso()
                            return FieldSnapshot(
                                value=round(float(raw_pct), 2),
                                as_of=as_of,
                                source=self.provider_name,
                                status="ok",
                                note="From official NSE EOD MTO delivery file.",
                            )
        except Exception as exc:
            logger.warning("Failed reading delivery_mto.csv for %s: %s", base, exc)

        return FieldSnapshot(
            value=None,
            as_of=None,
            source=self.provider_name,
            status="unavailable",
            note=f"Symbol {base} (EQ) not found in delivery_mto.csv.",
        )

    def get_shareholding(self, symbol: str) -> Dict[str, FieldSnapshot]:
        base = _base_ticker(symbol)
        if not self.feed_dir or not (self.feed_dir / "shareholding.json").exists():
            restricted = lambda label: FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="restricted",
                note=f"{label}: {NSE_TERMS_NOTE}",
            )
            return {
                "promoter_holding_pct": restricted("Promoter Holding %"),
                "promoter_pledge_pct": restricted("Promoter Pledge %"),
            }

        path = self.feed_dir / "shareholding.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            entry = data.get(base)
            if isinstance(entry, dict):
                as_of = entry.get("as_of") or utc_now_iso()
                holding = entry.get("promoter_holding_pct")
                pledge = entry.get("promoter_pledge_pct")
                return {
                    "promoter_holding_pct": FieldSnapshot(
                        value=round(float(holding), 2) if holding is not None else None,
                        as_of=as_of if holding is not None else None,
                        source=self.provider_name if holding is not None else "unavailable",
                        status="ok" if holding is not None else "unavailable",
                        note="From official SEBI Reg-31 shareholding file." if holding is not None else None,
                    ),
                    "promoter_pledge_pct": FieldSnapshot(
                        value=round(float(pledge), 2) if pledge is not None else None,
                        as_of=as_of if pledge is not None else None,
                        source=self.provider_name if pledge is not None else "unavailable",
                        status="ok" if pledge is not None else "unavailable",
                        note="From official SEBI Reg-31 encumbrance filing." if pledge is not None else None,
                    ),
                }
        except Exception as exc:
            logger.warning("Failed reading shareholding.json for %s: %s", base, exc)

        return {
            "promoter_holding_pct": FieldSnapshot(
                value=None, as_of=None, source=self.provider_name, status="unavailable",
                note=f"No shareholding filing entry for {base}."
            ),
            "promoter_pledge_pct": FieldSnapshot(
                value=None, as_of=None, source=self.provider_name, status="unavailable",
                note=f"No pledge filing entry for {base}."
            ),
        }


class CompositeFundamentalsProvider(FundamentalsProvider):
    """Combines Yahoo fundamentals with DalalOS (priority) and local SEBI Reg-31 file fallback."""

    provider_name = "composite_fundamentals"

    def __init__(
        self,
        primary: FundamentalsProvider,
        shareholding_provider: Optional[OfficialNseFileProvider] = None,
        dalalos_provider: Optional[FundamentalsProvider] = None,
    ):
        self.primary = primary
        self.shareholding_provider = shareholding_provider or OfficialNseFileProvider()
        self.dalalos_provider = dalalos_provider

    def fetch_fundamentals(self, symbol: str, include_dalalos: bool = True) -> FundamentalsResult:
        res = self.primary.fetch_fundamentals(symbol)

        dal_fields: Dict[str, FieldSnapshot] = {}
        if include_dalalos and self.dalalos_provider is not None:
            dal_res = self.dalalos_provider.fetch_fundamentals(symbol)
            dal_fields = dal_res.fields
            if not res.company_name and dal_res.company_name:
                res.company_name = dal_res.company_name
            if not res.sector and dal_res.sector:
                res.sector = dal_res.sector
            res.source_notes.extend(dal_res.source_notes)

        shp = self.shareholding_provider.get_shareholding(symbol)

        # Priority for DalalOS-covered fundamental fields: DalalOS -> OfficialNseFileProvider -> unavailable/unconfigured
        for field_key in ("roce_pct", "promoter_holding_pct", "promoter_pledge_pct"):
            dal_snap = dal_fields.get(field_key)
            file_snap = shp.get(field_key)
            if dal_snap is not None and dal_snap.status == "ok":
                res.fields[field_key] = dal_snap
            elif file_snap is not None and file_snap.status == "ok":
                res.fields[field_key] = file_snap
            elif dal_snap is not None:
                res.fields[field_key] = dal_snap
            elif file_snap is not None:
                res.fields[field_key] = file_snap

        if any(res.fields[k].status == "ok" for k in ("promoter_holding_pct", "promoter_pledge_pct") if k in res.fields):
            src_used = next(
                (res.fields[k].source for k in ("promoter_holding_pct", "promoter_pledge_pct") if k in res.fields and res.fields[k].status == "ok"),
                "official_feed",
            )
            res.source_notes.append(f"Shareholding/pledge loaded from {src_used}.")
        else:
            res.source_notes.append(
                "Promoter holding/pledge unavailable (set DALALOS_API_KEY or supply OFFICIAL_FEED_DIR/shareholding.json)."
            )
        return res


class CompositeDerivativesProvider(DerivativesProvider):
    """Combines India VIX (^INDIAVIX), DalalOS (priority) and Upstox/NSE MTO file fallbacks."""

    provider_name = "composite_derivatives"

    def __init__(
        self,
        vix_provider: DerivativesProvider,
        pcr_provider: Optional[DerivativesProvider] = None,
        delivery_provider: Optional[OfficialNseFileProvider] = None,
        dalalos_provider: Optional[DerivativesProvider] = None,
    ):
        self.vix_provider = vix_provider
        self.pcr_provider = pcr_provider or UpstoxDerivativesProvider()
        self.delivery_provider = delivery_provider or OfficialNseFileProvider()
        self.dalalos_provider = dalalos_provider

    def fetch_derivatives_and_flows(self, symbol: str) -> DerivativesResult:
        fields: Dict[str, FieldSnapshot] = {}
        notes = []

        vix_res = self.vix_provider.fetch_derivatives_and_flows(symbol)
        fields.update(vix_res.fields)
        notes.extend(vix_res.source_notes)

        dal_fields: Dict[str, FieldSnapshot] = {}
        if self.dalalos_provider is not None:
            dal_res = self.dalalos_provider.fetch_derivatives_and_flows(symbol)
            dal_fields = dal_res.fields
            notes.extend(dal_res.source_notes)

        # Priority for PCR: DalalOS -> Upstox -> unconfigured/unavailable
        dal_pcr = dal_fields.get("pcr")
        if dal_pcr is not None and dal_pcr.status == "ok":
            fields["pcr"] = dal_pcr
        else:
            pcr_res = self.pcr_provider.fetch_derivatives_and_flows(symbol)
            upstox_pcr = pcr_res.fields.get("pcr")
            notes.extend(pcr_res.source_notes)
            if upstox_pcr is not None and upstox_pcr.status == "ok":
                fields["pcr"] = upstox_pcr
            elif dal_pcr is not None:
                fields["pcr"] = dal_pcr
            elif upstox_pcr is not None:
                fields["pcr"] = upstox_pcr

        # Priority for Delivery %: DalalOS (unless withheld/unavailable) -> OfficialNseFileProvider
        dal_deliv = dal_fields.get("delivery_pct")
        if dal_deliv is not None and dal_deliv.status == "ok":
            fields["delivery_pct"] = dal_deliv
        else:
            file_deliv = self.delivery_provider.get_delivery_pct(symbol)
            if file_deliv.status == "ok":
                fields["delivery_pct"] = file_deliv
            elif dal_deliv is not None:
                fields["delivery_pct"] = dal_deliv
            else:
                fields["delivery_pct"] = file_deliv
                notes.append("Delivery % unavailable (NSE scraping disabled per Terms).")

        return DerivativesResult(fields=fields, source_notes=notes)
