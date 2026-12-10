"""
Yahoo Finance (yfinance) Providers for OHLCV, Fundamentals, and India VIX (^INDIAVIX).

Uses TTLCache / RedisCache, exponential backoff retries, and token-bucket rate limiting.
Never substitutes hardcoded defaults when Yahoo Finance omits a field.
"""
from datetime import datetime, timezone
import logging
import math
from typing import Any, Callable, Dict, Optional
import pandas as pd
import yfinance as yf

from backend.infra.cache import CacheBackend, TTLCache, utc_now_iso
from backend.infra.resilience import RateLimitExceeded, TokenBucketRateLimiter, retry_with_backoff
from backend.providers.base import (
    DerivativesProvider,
    DerivativesResult,
    FieldSnapshot,
    FundamentalsProvider,
    FundamentalsResult,
    PriceProvider,
    PriceSeriesResult,
)

logger = logging.getLogger(__name__)


def _finite_or_none(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _df_latest_iso(df: pd.DataFrame) -> str:
    """Extract ISO-8601 timestamp from the latest DataFrame index entry."""
    if df is not None and not df.empty:
        idx_val = df.index[-1]
        if hasattr(idx_val, "to_pydatetime"):
            dt = idx_val.to_pydatetime()
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return utc_now_iso()


def _serialize_df(df: pd.DataFrame) -> Dict[str, Any]:
    """Serialize OHLCV DataFrame into JSON-safe dict for Redis/TTL cache compatibility."""
    df_copy = df.copy()
    df_copy.index = [
        idx.isoformat() if hasattr(idx, "isoformat") else str(idx) for idx in df_copy.index
    ]
    return df_copy.to_dict(orient="split")


def _deserialize_df(payload: Any) -> pd.DataFrame:
    if isinstance(payload, pd.DataFrame):
        return payload
    df = pd.DataFrame(**payload)
    try:
        df.index = pd.to_datetime(df.index, utc=True)
    except (ValueError, TypeError):
        pass
    return df


class YFinancePriceProvider(PriceProvider):
    """Fetches NSE (.NS) / BSE (.BO) OHLCV history via yfinance."""

    provider_name = "yfinance"

    def __init__(
        self,
        cache: Optional[CacheBackend] = None,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        ttl_seconds: int = 300,
        ticker_factory: Callable[[str], Any] = yf.Ticker,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ):
        self.cache = cache or TTLCache()
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter(rate_per_second=2.0, capacity=5)
        self.ttl_seconds = ttl_seconds
        self.ticker_factory = ticker_factory
        self._sleep_fn = sleep_fn

    def fetch_ohlcv(
        self, ticker: str, period: str = "1y", interval: str = "1d"
    ) -> PriceSeriesResult:
        clean = ticker.strip().upper()
        if not clean:
            raise ValueError("Ticker symbol cannot be empty.")

        cache_key = f"yf:ohlcv:{clean}:{period}:{interval}"
        cached_hit = self.cache.get(cache_key)
        if cached_hit is not None:
            payload, _ = cached_hit
            df = _deserialize_df(payload["df"])
            return PriceSeriesResult(
                df=df,
                symbol=payload["symbol"],
                as_of=payload["as_of"],
                source=self.provider_name,
                cached=True,
                status="ok",
            )

        candidates = (
            [clean]
            if (clean.endswith(".NS") or clean.endswith(".BO"))
            else [f"{clean}.NS", f"{clean}.BO"]
        )

        def _query() -> PriceSeriesResult:
            if not self.rate_limiter.acquire(max_wait=5.0):
                raise RateLimitExceeded("Yahoo Finance price rate limit reached.")

            for sym in candidates:
                t_obj = self.ticker_factory(sym)
                df = t_obj.history(period=period, interval=interval)
                if df is not None and not df.empty:
                    as_of = _df_latest_iso(df)
                    self.cache.set(
                        cache_key,
                        {"df": _serialize_df(df), "symbol": sym, "as_of": as_of},
                        self.ttl_seconds,
                    )
                    return PriceSeriesResult(
                        df=df,
                        symbol=sym,
                        as_of=as_of,
                        source=self.provider_name,
                        cached=False,
                        status="ok",
                    )

            raise ValueError(
                f"No market data could be retrieved for ticker '{clean}'. "
                "Please verify the NSE/BSE symbol."
            )

        retry_kwargs: Dict[str, Any] = {
            "max_retries": 2,
            "initial_delay": 0.5,
            "non_retry_exceptions": (ValueError, RateLimitExceeded),
        }
        if self._sleep_fn is not None:
            retry_kwargs["sleep_fn"] = self._sleep_fn

        return retry_with_backoff(_query, **retry_kwargs)


class YFinanceFundamentalsProvider(FundamentalsProvider):
    """Fetches available fundamental metrics from Yahoo Finance info."""

    provider_name = "yfinance"

    def __init__(
        self,
        cache: Optional[CacheBackend] = None,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        ttl_seconds: int = 3600,
        ticker_factory: Callable[[str], Any] = yf.Ticker,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ):
        self.cache = cache or TTLCache()
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter(rate_per_second=2.0, capacity=5)
        self.ttl_seconds = ttl_seconds
        self.ticker_factory = ticker_factory
        self._sleep_fn = sleep_fn

    def fetch_fundamentals(self, symbol: str) -> FundamentalsResult:
        cache_key = f"yf:info:{symbol}"
        cached_hit = self.cache.get(cache_key)
        cached_flag = False

        if cached_hit is not None:
            payload, fetched_at = cached_hit
            info = payload
            cached_flag = True
        else:
            def _query() -> Dict[str, Any]:
                if not self.rate_limiter.acquire(max_wait=5.0):
                    raise RateLimitExceeded("Yahoo Finance fundamentals rate limit reached.")
                t_obj = self.ticker_factory(symbol)
                info_dict = dict(t_obj.info or {})

                # Extract optional multi-period Total Debt from balance_sheet for rising-debt risk check
                debt_trend = self._extract_debt_trend(t_obj)
                if debt_trend is not None:
                    info_dict["_debt_trend"] = debt_trend

                # Extract optional upcoming earnings ISO date
                next_earnings = self._extract_next_earnings_date(t_obj, info_dict)
                if next_earnings is not None:
                    info_dict["_next_earnings_date"] = next_earnings

                return info_dict

            retry_kwargs: Dict[str, Any] = {
                "max_retries": 2,
                "initial_delay": 0.5,
                "non_retry_exceptions": (RateLimitExceeded,),
            }
            if self._sleep_fn is not None:
                retry_kwargs["sleep_fn"] = self._sleep_fn

            try:
                info = retry_with_backoff(_query, **retry_kwargs)
                fetched_at = self.cache.set(cache_key, info, self.ttl_seconds)
            except Exception as exc:
                logger.warning("Fundamentals fetch failed for %s: %s", symbol, exc)
                info = {}
                fetched_at = utc_now_iso()

        return self.parse_info_dict(symbol=symbol, info=info, as_of=fetched_at, cached=cached_flag)

    @staticmethod
    def _extract_debt_trend(t_obj: Any) -> Optional[Dict[str, float]]:
        try:
            bs = getattr(t_obj, "balance_sheet", None)
            if bs is None or not isinstance(bs, pd.DataFrame) or bs.empty or bs.shape[1] < 2:
                return None
            for label in ("Total Debt", "TotalDebt", "Long Term Debt"):
                if label in bs.index:
                    row = bs.loc[label].dropna()
                    if len(row) >= 2:
                        latest = _finite_or_none(row.iloc[0])
                        prior = _finite_or_none(row.iloc[1])
                        if latest is not None and prior is not None and prior > 0:
                            chg_pct = round(((latest - prior) / prior) * 100.0, 2)
                            return {
                                "latest_debt": latest,
                                "prior_debt": prior,
                                "debt_change_pct": chg_pct,
                            }
        except Exception:
            return None
        return None

    @staticmethod
    def _extract_next_earnings_date(t_obj: Any, info: Dict[str, Any]) -> Optional[str]:
        try:
            cal = getattr(t_obj, "calendar", None)
            if isinstance(cal, dict):
                ed = cal.get("Earnings Date")
                if isinstance(ed, list) and ed:
                    ed = ed[0]
                if ed is not None:
                    if hasattr(ed, "isoformat"):
                        return ed.isoformat()[:10]
                    return str(ed)[:10]
            ts = _finite_or_none(info.get("earningsTimestampStart") or info.get("earningsTimestamp"))
            if ts is not None and ts > 0:
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                return dt.strftime("%Y-%m-%d")
        except Exception:
            return None
        return None

    def parse_info_dict(
        self,
        symbol: str,
        info: Dict[str, Any],
        as_of: Optional[str] = None,
        cached: bool = False,
    ) -> FundamentalsResult:
        as_of = as_of or utc_now_iso()
        clean_name = info.get("longName") or info.get("shortName")
        sector = info.get("sector") or info.get("industry")

        def _snap(val: Optional[float], note: Optional[str] = None) -> FieldSnapshot:
            if val is None:
                return FieldSnapshot(
                    value=None,
                    as_of=None,
                    source="unavailable",
                    status="unavailable",
                    cached=cached,
                    note=note or "Not reported by Yahoo Finance for this symbol.",
                )
            return FieldSnapshot(
                value=val,
                as_of=as_of,
                source=self.provider_name,
                status="ok",
                cached=cached,
                note=note,
            )

        raw_pe = _finite_or_none(info.get("trailingPE"))
        raw_fwd_pe = _finite_or_none(info.get("forwardPE"))
        raw_peg = _finite_or_none(info.get("pegRatio"))
        raw_pb = _finite_or_none(info.get("priceToBook"))
        raw_de = _finite_or_none(info.get("debtToEquity"))
        raw_roe = _finite_or_none(info.get("returnOnEquity"))
        raw_fcf = _finite_or_none(info.get("freeCashflow"))
        raw_mcap = _finite_or_none(info.get("marketCap"))
        raw_div = _finite_or_none(info.get("trailingAnnualDividendYield"))
        debt_trend = info.get("_debt_trend") if isinstance(info.get("_debt_trend"), dict) else None
        debt_chg = _finite_or_none(debt_trend.get("debt_change_pct")) if debt_trend else None
        next_earnings = info.get("_next_earnings_date")
        if not next_earnings:
            ts = _finite_or_none(info.get("earningsTimestampStart") or info.get("earningsTimestamp"))
            if ts is not None and ts > 0:
                next_earnings = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")

        fields: Dict[str, FieldSnapshot] = {
            "pe_ratio": _snap(round(raw_pe, 2) if raw_pe is not None else None),
            "forward_pe": _snap(round(raw_fwd_pe, 2) if raw_fwd_pe is not None else None),
            "peg_ratio": _snap(round(raw_peg, 2) if raw_peg is not None else None),
            "pb_ratio": _snap(round(raw_pb, 2) if raw_pb is not None else None),
            "debt_to_equity": _snap(
                round(raw_de / 100.0, 2) if raw_de is not None else None
            ),
            "debt_change_pct": _snap(
                debt_chg,
                note="YoY Total Debt % change from Yahoo Finance balance sheet."
                if debt_chg is not None
                else "Multi-period balance sheet Total Debt unavailable.",
            ),
            "next_earnings_date": FieldSnapshot(
                value=next_earnings,
                as_of=as_of if next_earnings else None,
                source=self.provider_name if next_earnings else "unavailable",
                status="ok" if next_earnings else "unavailable",
                cached=cached,
                note="Next earnings date from Yahoo Finance calendar."
                if next_earnings
                else "Upcoming earnings date unavailable.",
            ),
            "roe_pct": _snap(round(raw_roe * 100.0, 1) if raw_roe is not None else None),
            "roce_pct": FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unavailable",
                cached=False,
                note="ROCE is not reliably exposed by Yahoo Finance; provided by DalalOS when DALALOS_API_KEY is set.",
            ),
            "free_cash_flow": _snap(raw_fcf),
            "market_cap": _snap(raw_mcap),
            "dividend_yield_pct": _snap(
                round(raw_div * 100.0, 2) if raw_div is not None else None
            ),
            "promoter_holding_pct": FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unconfigured",
                cached=False,
                note="Yahoo heldPercentInsiders is inaccurate for NSE promoter groups; provided by DalalOS when DALALOS_API_KEY is set.",
            ),
            "promoter_pledge_pct": FieldSnapshot(
                value=None,
                as_of=None,
                source="unavailable",
                status="unconfigured",
                cached=False,
                note="Promoter pledge % is not exposed by Yahoo Finance; provided by DalalOS when DALALOS_API_KEY is set.",
            ),
        }

        return FundamentalsResult(
            company_name=clean_name,
            sector=sector,
            fields=fields,
            source_notes=[f"Core financials from Yahoo Finance ({symbol})."],
        )


class YFinanceIndiaVixProvider(DerivativesProvider):
    """Fetches real India VIX (^INDIAVIX) index level via Yahoo Finance."""

    provider_name = "yfinance (^INDIAVIX)"

    def __init__(
        self,
        cache: Optional[CacheBackend] = None,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        ttl_seconds: int = 300,
        ticker_factory: Callable[[str], Any] = yf.Ticker,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ):
        self.cache = cache or TTLCache()
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter(rate_per_second=2.0, capacity=5)
        self.ttl_seconds = ttl_seconds
        self.ticker_factory = ticker_factory
        self._sleep_fn = sleep_fn

    def fetch_derivatives_and_flows(self, symbol: str) -> DerivativesResult:
        cache_key = "yf:indiavix"
        cached_hit = self.cache.get(cache_key)
        if cached_hit is not None:
            payload, _ = cached_hit
            return DerivativesResult(
                fields={
                    "india_vix": FieldSnapshot(
                        value=payload["value"],
                        as_of=payload["as_of"],
                        source=self.provider_name,
                        status="ok",
                        cached=True,
                        note="NSE India VIX index close/latest via Yahoo Finance ^INDIAVIX.",
                    )
                },
                source_notes=["India VIX served from cache (^INDIAVIX)."],
            )

        def _query() -> Dict[str, Any]:
            if not self.rate_limiter.acquire(max_wait=5.0):
                raise RateLimitExceeded("Yahoo Finance India VIX rate limit reached.")
            vix_obj = self.ticker_factory("^INDIAVIX")
            df = vix_obj.history(period="5d", interval="1d")
            if df is None or df.empty or "Close" not in df:
                raise ValueError("Empty ^INDIAVIX series returned.")
            closes = df["Close"].dropna()
            if closes.empty:
                raise ValueError("No finite ^INDIAVIX close values.")
            val = round(float(closes.iloc[-1]), 2)
            as_of = _df_latest_iso(df)
            return {"value": val, "as_of": as_of}

        retry_kwargs: Dict[str, Any] = {
            "max_retries": 2,
            "initial_delay": 0.5,
            "non_retry_exceptions": (RateLimitExceeded,),
        }
        if self._sleep_fn is not None:
            retry_kwargs["sleep_fn"] = self._sleep_fn

        try:
            res = retry_with_backoff(_query, **retry_kwargs)
            self.cache.set(cache_key, res, self.ttl_seconds)
            return DerivativesResult(
                fields={
                    "india_vix": FieldSnapshot(
                        value=res["value"],
                        as_of=res["as_of"],
                        source=self.provider_name,
                        status="ok",
                        cached=False,
                        note="NSE India VIX index close/latest via Yahoo Finance ^INDIAVIX.",
                    )
                },
                source_notes=["India VIX fetched live from Yahoo Finance (^INDIAVIX)."],
            )
        except Exception as exc:
            logger.warning("India VIX fetch failed: %s", exc)
            return DerivativesResult(
                fields={
                    "india_vix": FieldSnapshot(
                        value=None,
                        as_of=None,
                        source=self.provider_name,
                        status="error",
                        cached=False,
                        note=f"India VIX unavailable ({exc}).",
                    )
                },
                source_notes=[f"India VIX fetch failed: {exc}"],
            )
