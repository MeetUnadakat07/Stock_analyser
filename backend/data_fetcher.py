"""
Stock Intelligence Orchestrator: Pluggable Providers, Per-Field 'As Of' Metadata & Persistence.
"""
import math
from typing import Any, Dict, List, Optional
import pandas as pd

from backend.db.repository import SnapshotRepository
from backend.infra.cache import CacheBackend, create_cache_backend
from backend.infra.resilience import TokenBucketRateLimiter
from backend.insights.groq_explainer import GroundedGroqExplainer
from backend.insights.peer_comparison import compute_peer_comparison
from backend.insights.risk_flags import evaluate_risk_flags
from backend.providers.base import (
    DerivativesProvider,
    DerivativesResult,
    FieldSnapshot,
    FundamentalsProvider,
    FundamentalsResult,
    PriceProvider,
    PriceSeriesResult,
)
from backend.providers.dalalos_provider import (
    DalalOSClient,
    DalalOSDerivativesProvider,
    DalalOSFundamentalsProvider,
)
from backend.providers.indian_feeds import (
    CompositeDerivativesProvider,
    CompositeFundamentalsProvider,
    OfficialNseFileProvider,
    UpstoxDerivativesProvider,
)
from backend.providers.yfinance_provider import (
    YFinanceFundamentalsProvider,
    YFinanceIndiaVixProvider,
    YFinancePriceProvider,
)
from backend.quant_engine import (
    calculate_atr,
    calculate_bollinger_bands,
    calculate_ema,
    calculate_macd,
    calculate_rsi,
    compute_quant_scores,
    compute_reference_levels,
    compute_volatility_ranges,
    detect_ema_crosses,
    detect_fair_value_gaps,
    detect_liquidity_sweeps,
    detect_order_blocks,
    detect_rsi_divergence,
)
from backend.scoring_config import ALIAS_CACHE_TTL_SECONDS, INDICATOR_PARAMS, SYMBOL_ALIASES

DISCLAIMER_TEXT = (
    "For educational and informational purposes only. Not SEBI-registered investment "
    "advice. Setup scores and reference levels are derived purely from historical price "
    "action and publicly available financial ratios; no probabilities or guarantees are implied."
)


def _finite_or_none(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def format_inr(value: Optional[float]) -> Optional[str]:
    """Format a finite numeric value into Indian Rupee representation, or None."""
    num = _finite_or_none(value)
    if num is None:
        return None
    sign = "-" if num < 0 else ""
    return f"{sign}₹{abs(num):,.2f}"


def format_crores(value: Optional[float]) -> Optional[str]:
    """Format a large INR figure into Indian Crores (₹ Cr), or None if unavailable."""
    num = _finite_or_none(value)
    if num is None:
        return None
    cr_val = num / 10_000_000.0
    sign = "-" if cr_val < 0 else ""
    return f"{sign}₹{abs(cr_val):,.1f} Cr"


def _snap_val(fields: Dict[str, FieldSnapshot], key: str) -> Any:
    snap = fields.get(key)
    return snap.value if snap is not None else None


def _snap_meta(fields: Dict[str, FieldSnapshot], key: str) -> Dict[str, Any]:
    snap = fields.get(key)
    if snap is None:
        return FieldSnapshot(value=None).to_metadata_dict()
    return snap.to_metadata_dict()


def build_analysis_payload(
    clean_ticker: str,
    price_res: PriceSeriesResult,
    fund_res: FundamentalsResult,
    deriv_res: DerivativesResult,
    peer_comparison: Optional[Dict[str, Any]] = None,
    explainer: Optional[GroundedGroqExplainer] = None,
    extra_notes: Optional[List[str]] = None,
    resolution_note: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Assemble complete analysis payload from provider results without substituting
    fake defaults for missing fields.
    """
    df = price_res.df
    if df is None or df.empty:
        raise ValueError(f"No market data available for ticker '{clean_ticker}'.")

    closes = df["Close"].dropna()
    if closes.empty:
        raise ValueError(f"No valid closing prices available for ticker '{clean_ticker}'.")

    cmp = float(closes.iloc[-1])
    prev_close = float(closes.iloc[-2]) if len(closes) > 1 else None
    if prev_close is not None and prev_close > 0:
        price_change = round(cmp - prev_close, 2)
        pct_change = round(((cmp - prev_close) / prev_close) * 100.0, 2)
        is_positive = price_change >= 0
    else:
        price_change = None
        pct_change = None
        is_positive = None

    high_52w = round(float(df["High"].max()), 2) if "High" in df else None
    low_52w = round(float(df["Low"].min()), 2) if "Low" in df else None

    # Technical indicators — strictly require minimum lookback window
    bar_count = len(df)
    ema_short_p = int(INDICATOR_PARAMS["ema_short"])
    ema_long_p = int(INDICATOR_PARAMS["ema_long"])
    rsi_p = int(INDICATOR_PARAMS["rsi_period"])
    macd_slow_p = int(INDICATOR_PARAMS["macd_slow"])
    macd_sig_p = int(INDICATOR_PARAMS["macd_signal"])
    bb_p = int(INDICATOR_PARAMS["bb_period"])

    ema50_series = calculate_ema(closes, ema_short_p)
    ema200_series = calculate_ema(closes, ema_long_p)
    rsi_series = calculate_rsi(closes, rsi_p)

    curr_ema50: Optional[float] = None
    if bar_count >= ema_short_p:
        val = _finite_or_none(ema50_series.iloc[-1])
        curr_ema50 = round(val, 2) if val is not None else None

    curr_ema200: Optional[float] = None
    if bar_count >= ema_long_p:
        val = _finite_or_none(ema200_series.iloc[-1])
        curr_ema200 = round(val, 2) if val is not None else None

    curr_rsi: Optional[float] = None
    if bar_count >= rsi_p + 1:
        val = _finite_or_none(rsi_series.iloc[-1])
        curr_rsi = round(val, 1) if val is not None else None

    curr_macd: Optional[float] = None
    curr_signal: Optional[float] = None
    curr_hist: Optional[float] = None
    if bar_count >= macd_slow_p + macd_sig_p:
        macd_line, sig_line, macd_hist = calculate_macd(closes)
        m_v = _finite_or_none(macd_line.iloc[-1])
        s_v = _finite_or_none(sig_line.iloc[-1])
        h_v = _finite_or_none(macd_hist.iloc[-1])
        curr_macd = round(m_v, 2) if m_v is not None else None
        curr_signal = round(s_v, 2) if s_v is not None else None
        curr_hist = round(h_v, 2) if h_v is not None else None

    curr_bb_upper: Optional[float] = None
    curr_bb_lower: Optional[float] = None
    if bar_count >= bb_p:
        bb_upper, _, bb_lower = calculate_bollinger_bands(closes)
        u_v = _finite_or_none(bb_upper.iloc[-1])
        l_v = _finite_or_none(bb_lower.iloc[-1])
        curr_bb_upper = round(u_v, 2) if u_v is not None else None
        curr_bb_lower = round(l_v, 2) if l_v is not None else None

    atr_14 = calculate_atr(df)
    order_blocks = detect_order_blocks(df)
    fvgs = detect_fair_value_gaps(df)
    ema_crosses = detect_ema_crosses(ema50_series, ema200_series) if bar_count >= ema_long_p else None
    rsi_divergence = detect_rsi_divergence(df, rsi_series)
    liquidity_sweeps = detect_liquidity_sweeps(df)
    volatility_ranges = compute_volatility_ranges(cmp=cmp, closes=closes, atr_14=atr_14)

    # Extract fundamentals & derivatives snapshots
    f_fields = fund_res.fields
    d_fields = deriv_res.fields

    pe = _snap_val(f_fields, "pe_ratio")
    fwd_pe = _snap_val(f_fields, "forward_pe")
    peg = _snap_val(f_fields, "peg_ratio")
    pb = _snap_val(f_fields, "pb_ratio")
    debt_equity = _snap_val(f_fields, "debt_to_equity")
    roe_pct = _snap_val(f_fields, "roe_pct")
    roce_pct = _snap_val(f_fields, "roce_pct")
    fcf = _snap_val(f_fields, "free_cash_flow")
    market_cap = _snap_val(f_fields, "market_cap")
    dividend_yield_pct = _snap_val(f_fields, "dividend_yield_pct")
    promoter_holding_pct = _snap_val(f_fields, "promoter_holding_pct")
    promoter_pledge_pct = _snap_val(f_fields, "promoter_pledge_pct")
    debt_change_pct = _snap_val(f_fields, "debt_change_pct")
    next_earnings_date = _snap_val(f_fields, "next_earnings_date")

    pcr = _snap_val(d_fields, "pcr")
    delivery_pct = _snap_val(d_fields, "delivery_pct")
    india_vix = _snap_val(d_fields, "india_vix")

    # Reference levels & dynamic Risk:Reward
    ref_levels = compute_reference_levels(
        cmp=cmp,
        df=df,
        order_blocks=order_blocks,
        fair_value_gaps=fvgs,
        bb_upper=curr_bb_upper,
        bb_lower=curr_bb_lower,
        high_52w=high_52w,
        atr_14=atr_14,
    )
    if ref_levels["entry_low"] is not None and ref_levels["entry_high"] is not None:
        ref_levels["entry_range"] = (
            f"{format_inr(ref_levels['entry_low'])} – {format_inr(ref_levels['entry_high'])}"
        )
    ref_levels["stop_loss_display"] = format_inr(ref_levels["stop_loss"])
    ref_levels["target_1_display"] = format_inr(ref_levels["target_1"])
    ref_levels["target_2_display"] = format_inr(ref_levels["target_2"])
    ref_levels["note"] = (
        "Educational reference levels derived from observed OHLCV structure and ATR(14). "
        "Not investment advice."
    )

    quant_result = compute_quant_scores(
        cmp=cmp,
        ema50=curr_ema50,
        ema200=curr_ema200,
        rsi=curr_rsi,
        macd_hist=curr_hist,
        pe=pe,
        roe=roe_pct,
        roce=roce_pct,
        debt_to_equity=debt_equity,
        promoter_pledge=promoter_pledge_pct,
        pcr=pcr,
        delivery_pct=delivery_pct,
        risk_reward_ratio=ref_levels["risk_reward_ratio"],
    )

    overall_score = quant_result["overall"]
    conf = quant_result["confidence"]
    if overall_score is not None:
        summary_text = (
            f"{clean_ticker} shows a {quant_result['setup_label'].lower()} profile "
            f"with a setup score of {overall_score}/100 "
            f"(data confidence: {conf['score_pct']}% — {conf['factors_available']}/{conf['factors_total']} factors available)."
        )
    else:
        summary_text = (
            f"Insufficient quantitative factors are available to compute a setup score for {clean_ticker}."
        )

    # Per-field "data as of" metadata
    def _tech_meta(val: Any, min_bars: int) -> Dict[str, Any]:
        if val is None:
            return {
                "as_of": None,
                "source": "unavailable",
                "status": "unavailable",
                "cached": price_res.cached,
                "note": f"Requires at least {min_bars} daily candles (received {bar_count}).",
            }
        return {
            "as_of": price_res.as_of,
            "source": price_res.source,
            "status": price_res.status,
            "cached": price_res.cached,
            "note": None,
        }

    data_as_of: Dict[str, Dict[str, Any]] = {
        "price_ohlcv": {
            "as_of": price_res.as_of,
            "source": price_res.source,
            "status": price_res.status,
            "cached": price_res.cached,
            "note": None,
        },
        "ema50": _tech_meta(curr_ema50, 50),
        "ema200": _tech_meta(curr_ema200, 200),
        "rsi": _tech_meta(curr_rsi, 15),
        "macd": _tech_meta(curr_hist, 35),
        "bollinger_bands": _tech_meta(curr_bb_upper, 20),
        "atr_14": _tech_meta(atr_14, 15),
    }

    for k in (
        "pe_ratio",
        "forward_pe",
        "peg_ratio",
        "pb_ratio",
        "debt_to_equity",
        "debt_change_pct",
        "next_earnings_date",
        "roe_pct",
        "roce_pct",
        "free_cash_flow",
        "market_cap",
        "dividend_yield_pct",
        "promoter_holding_pct",
        "promoter_pledge_pct",
    ):
        data_as_of[k] = _snap_meta(f_fields, k)

    for k in ("pcr", "delivery_pct", "india_vix"):
        data_as_of[k] = _snap_meta(d_fields, k)

    deriv_statuses = {k: data_as_of[k]["status"] for k in ("pcr", "delivery_pct", "india_vix")}

    risk_flags = evaluate_risk_flags(
        df=df,
        promoter_pledge_pct=promoter_pledge_pct,
        debt_to_equity=debt_equity,
        debt_change_pct=debt_change_pct,
        next_earnings_date=next_earnings_date,
    )

    fundamentals_dict = {
        "pe_ratio": pe,
        "forward_pe": fwd_pe,
        "peg_ratio": peg,
        "pb_ratio": pb,
        "debt_to_equity": debt_equity,
        "debt_change_pct": debt_change_pct,
        "next_earnings_date": next_earnings_date,
        "roe_pct": roe_pct,
        "roce_pct": roce_pct,
        "free_cash_flow": fcf,
        "free_cash_flow_display": format_crores(fcf),
        "market_cap": market_cap,
        "market_cap_display": format_crores(market_cap),
        "dividend_yield_pct": dividend_yield_pct,
        "promoter_holding_pct": promoter_holding_pct,
        "promoter_pledge_pct": promoter_pledge_pct,
    }

    payload: Dict[str, Any] = {
        "ticker": clean_ticker,
        "symbol": price_res.symbol,
        "company_name": fund_res.company_name or clean_ticker,
        "sector": fund_res.sector,
        "cmp": round(cmp, 2),
        "price_change": price_change,
        "pct_change": pct_change,
        "is_positive": is_positive,
        "52w_high": high_52w,
        "52w_low": low_52w,
        "candle_count": bar_count,
        "chart_series": _build_chart_series(df, ema50_series, ema200_series, bar_count, ema_short_p, ema_long_p),
        "quant_scores": quant_result,
        "technicals": {
            "ema50": curr_ema50,
            "ema200": curr_ema200,
            "ema_crosses": ema_crosses,
            "rsi": curr_rsi,
            "rsi_divergence": rsi_divergence,
            "macd": curr_macd,
            "macd_signal": curr_signal,
            "macd_hist": curr_hist,
            "bb_upper": curr_bb_upper,
            "bb_lower": curr_bb_lower,
            "atr_14": atr_14,
            "order_blocks": order_blocks,
            "fair_value_gaps": fvgs,
            "liquidity_sweeps": liquidity_sweeps,
        },
        "volatility_ranges": volatility_ranges,
        "fundamentals": fundamentals_dict,
        "derivatives_and_flows": {
            "pcr": pcr,
            "delivery_pct": delivery_pct,
            "india_vix": india_vix,
            "statuses": deriv_statuses,
            "notes": list(extra_notes or []) + deriv_res.source_notes + fund_res.source_notes,
        },
        "notes": list(extra_notes or []) + deriv_res.source_notes + fund_res.source_notes,
        "resolution_note": resolution_note,
        "peer_comparison": peer_comparison or {
            "industry": fund_res.sector,
            "status": "unavailable",
            "peers": [],
            "medians": {"pe_ratio": None, "pb_ratio": None, "roe_pct": None, "roce_pct": None},
            "relative": {"pe_vs_peer_pct": None, "pb_vs_peer_pct": None, "roe_vs_peer_diff_pts": None, "roce_vs_peer_diff_pts": None},
        },
        "risk_flags": risk_flags,
        "data_as_of": data_as_of,
        "reference_levels": ref_levels,
        "assessment": {
            "label": quant_result["setup_label"],
            "summary": summary_text,
        },
        "disclaimer": DISCLAIMER_TEXT,
    }

    active_explainer = explainer or GroundedGroqExplainer(api_key="")
    payload["ai_explanation"] = active_explainer.explain(payload)
    return payload


def _build_chart_series(
    df: pd.DataFrame,
    ema50_series: pd.Series,
    ema200_series: pd.Series,
    bar_count: int,
    ema_short_p: int,
    ema_long_p: int,
) -> Dict[str, Any]:
    """Build Lightweight Charts compatible OHLCV + EMA50/EMA200 time series."""
    candles = []
    ema50_pts = []
    ema200_pts = []

    for i in range(len(df)):
        row = df.iloc[i]
        idx_val = df.index[i]
        time_str = idx_val.strftime("%Y-%m-%d") if hasattr(idx_val, "strftime") else str(idx_val)[:10]
        o = _finite_or_none(row.get("Open"))
        h = _finite_or_none(row.get("High"))
        l = _finite_or_none(row.get("Low"))
        c = _finite_or_none(row.get("Close"))
        v = _finite_or_none(row.get("Volume"))
        if o is None or h is None or l is None or c is None:
            continue
        candles.append(
            {
                "time": time_str,
                "open": round(o, 2),
                "high": round(h, 2),
                "low": round(l, 2),
                "close": round(c, 2),
                "volume": round(v, 0) if v is not None else 0,
            }
        )
        if i + 1 >= ema_short_p:
            e50 = _finite_or_none(ema50_series.iloc[i])
            if e50 is not None:
                ema50_pts.append({"time": time_str, "value": round(e50, 2)})
        if i + 1 >= ema_long_p:
            e200 = _finite_or_none(ema200_series.iloc[i])
            if e200 is not None:
                ema200_pts.append({"time": time_str, "value": round(e200, 2)})

    return {
        "candles": candles,
        "ema50": ema50_pts if bar_count >= ema_short_p else [],
        "ema200": ema200_pts if bar_count >= ema_long_p else [],
    }


def analyze_stock_from_data(
    clean_ticker: str,
    symbol: str,
    df: pd.DataFrame,
    info: Optional[Dict[str, Any]] = None,
    pcr: Optional[float] = None,
    delivery_pct: Optional[float] = None,
    india_vix: Optional[float] = None,
) -> Dict[str, Any]:
    """Convenience helper for deterministic offline unit tests."""
    as_of = "2026-12-05T10:00:00Z"
    price_res = PriceSeriesResult(
        df=df, symbol=symbol, as_of=as_of, source="test_ohlcv", cached=False, status="ok"
    )
    fund_parser = YFinanceFundamentalsProvider()
    fund_res = fund_parser.parse_info_dict(symbol=symbol, info=info or {}, as_of=as_of)

    def _d_snap(val: Optional[float]) -> FieldSnapshot:
        return FieldSnapshot(
            value=val,
            as_of=as_of if val is not None else None,
            source="test_derivatives" if val is not None else "unavailable",
            status="ok" if val is not None else "unavailable",
        )

    deriv_res = DerivativesResult(
        fields={
            "pcr": _d_snap(pcr),
            "delivery_pct": _d_snap(delivery_pct),
            "india_vix": _d_snap(india_vix),
        },
        source_notes=["Deterministic test derivatives feed."],
    )
    return build_analysis_payload(clean_ticker, price_res, fund_res, deriv_res)


class StockIntelligenceService:
    """Coordinates pluggable data providers, caching, rate limiting, and DB snapshot persistence."""

    def __init__(
        self,
        price_provider: Optional[PriceProvider] = None,
        fundamentals_provider: Optional[FundamentalsProvider] = None,
        derivatives_provider: Optional[DerivativesProvider] = None,
        repository: Optional[SnapshotRepository] = None,
        cache: Optional[CacheBackend] = None,
        dalalos_client: Optional[DalalOSClient] = None,
    ):
        self.cache = cache or create_cache_backend()
        yf_limiter = TokenBucketRateLimiter(rate_per_second=2.0, capacity=6)
        self.dalalos_client = dalalos_client or DalalOSClient(cache=self.cache)

        self.price_provider = price_provider or YFinancePriceProvider(
            cache=self.cache, rate_limiter=yf_limiter, ttl_seconds=300
        )
        self.fundamentals_provider = fundamentals_provider or CompositeFundamentalsProvider(
            primary=YFinanceFundamentalsProvider(
                cache=self.cache, rate_limiter=yf_limiter, ttl_seconds=3600
            ),
            shareholding_provider=OfficialNseFileProvider(),
            dalalos_provider=DalalOSFundamentalsProvider(client=self.dalalos_client),
        )
        self.derivatives_provider = derivatives_provider or CompositeDerivativesProvider(
            vix_provider=YFinanceIndiaVixProvider(
                cache=self.cache, rate_limiter=yf_limiter, ttl_seconds=300
            ),
            pcr_provider=UpstoxDerivativesProvider(cache=self.cache, ttl_seconds=300),
            delivery_provider=OfficialNseFileProvider(),
            dalalos_provider=DalalOSDerivativesProvider(client=self.dalalos_client),
        )
        self.repository = repository or SnapshotRepository()
        self.explainer = GroundedGroqExplainer()

    def _resolve_empty_price_ticker(self, clean_ticker: str) -> Optional[str]:
        """
        Resolve a renamed / demerged ticker when Yahoo price fetch returns empty.
        Checks 30-day cached resolution, then ONE DalalOS GET /search?q=<symbol>,
        then static SYMBOL_ALIASES fallback. Never trusts alias map blindly over DalalOS.
        """
        if clean_ticker.endswith(".NS") or clean_ticker.endswith(".BO"):
            base_in, suffix = clean_ticker.rsplit(".", 1)
            suffix = f".{suffix}"
        else:
            base_in, suffix = clean_ticker, ""

        alias_cache_key = f"symbol_resolution:v1:{base_in}"
        cached_res = self.cache.get(alias_cache_key)
        if cached_res is not None:
            resolved_base = (cached_res[0] or {}).get("resolved_symbol")
            if resolved_base and resolved_base != base_in:
                return f"{resolved_base}{suffix}"

        resolved_base: Optional[str] = None
        if self.dalalos_client is not None and self.dalalos_client.is_configured:
            found = self.dalalos_client.resolve_symbol(base_in)
            if found and found.get("resolved_symbol") and found["resolved_symbol"] != base_in:
                resolved_base = found["resolved_symbol"]

        if not resolved_base:
            alias_target = SYMBOL_ALIASES.get(base_in)
            if alias_target and alias_target != base_in:
                resolved_base = alias_target

        if resolved_base:
            self.cache.set(
                alias_cache_key,
                {"resolved_symbol": resolved_base},
                ttl_seconds=ALIAS_CACHE_TTL_SECONDS,
            )
            return f"{resolved_base}{suffix}"
        return None

    def analyze_stock(
        self,
        ticker_input: str,
        persist: bool = True,
        include_peers: bool = True,
    ) -> Dict[str, Any]:
        clean_ticker = ticker_input.strip().upper()
        if not clean_ticker:
            raise ValueError("Ticker symbol cannot be empty.")

        extra_notes: List[str] = []
        resolution_note: Optional[str] = None
        analysis_ticker = clean_ticker

        try:
            price_res = self.price_provider.fetch_ohlcv(clean_ticker, period="1y", interval="1d")
        except ValueError:
            retry_ticker = self._resolve_empty_price_ticker(clean_ticker)
            if not retry_ticker:
                raise
            price_res = self.price_provider.fetch_ohlcv(retry_ticker, period="1y", interval="1d")
            orig_base = clean_ticker.rsplit(".", 1)[0] if clean_ticker.endswith((".NS", ".BO")) else clean_ticker
            new_base = retry_ticker.rsplit(".", 1)[0] if retry_ticker.endswith((".NS", ".BO")) else retry_ticker
            analysis_ticker = new_base
            resolution_note = f"Resolved {orig_base} -> {new_base}"
            extra_notes.append(resolution_note)

        fund_res = self.fundamentals_provider.fetch_fundamentals(price_res.symbol)
        deriv_res = self.derivatives_provider.fetch_derivatives_and_flows(price_res.symbol)

        peer_comp: Optional[Dict[str, Any]] = None
        if include_peers:
            stock_fund_vals = {
                k: fund_res.fields[k].value if k in fund_res.fields else None
                for k in ("pe_ratio", "pb_ratio", "roe_pct", "roce_pct")
            }
            peer_comp = compute_peer_comparison(
                ticker=analysis_ticker,
                stock_fundamentals=stock_fund_vals,
                fundamentals_provider=self.fundamentals_provider,
                fallback_sector=fund_res.sector,
                dalalos_client=self.dalalos_client,
            )

        payload = build_analysis_payload(
            clean_ticker,
            price_res,
            fund_res,
            deriv_res,
            peer_comparison=peer_comp,
            explainer=self.explainer,
            extra_notes=extra_notes,
            resolution_note=resolution_note,
        )

        # Never persist/poison saved snapshots when a transient DalalOS rate-limit skip occurred
        rate_limited_skip = any(
            str((meta or {}).get("note") or "").startswith(("rate_limited_local", "rate_limited_remote"))
            for meta in (payload.get("data_as_of") or {}).values()
        )

        if persist and self.repository is not None and not rate_limited_skip:
            inputs_record = {
                "cmp": payload["cmp"],
                "technicals": payload["technicals"],
                "fundamentals": payload["fundamentals"],
                "derivatives_and_flows": payload["derivatives_and_flows"],
                "data_as_of": payload["data_as_of"],
            }
            scores_record = {
                "quant_scores": payload["quant_scores"],
                "reference_levels": payload["reference_levels"],
            }
            snap_meta = self.repository.save_snapshot(
                ticker=payload["ticker"],
                symbol=payload["symbol"],
                inputs=inputs_record,
                scores=scores_record,
                overall_score=payload["quant_scores"]["overall"],
                confidence_pct=payload["quant_scores"]["confidence"]["score_pct"],
            )
            payload["snapshot"] = snap_meta
        else:
            payload["snapshot"] = {"persisted": False, "snapshot_id": None}

        return payload


_default_service: Optional[StockIntelligenceService] = None


def get_default_service() -> StockIntelligenceService:
    global _default_service
    if _default_service is None:
        _default_service = StockIntelligenceService()
    return _default_service


def fetch_live_stock_analysis(ticker_input: str) -> Dict[str, Any]:
    return get_default_service().analyze_stock(ticker_input)
