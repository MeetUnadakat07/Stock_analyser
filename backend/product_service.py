"""
Phase 4 Product Services:
- Stock Comparison (side-by-side)
- Filterable Screener
- NivMantra-Compatible Portfolio Holdings Scoring & Weak-Holding Flagging
- Score-Change & Stop-Breach Alert Evaluation
"""
import logging
from typing import Any, Dict, List, Optional

from backend.data_fetcher import StockIntelligenceService

logger = logging.getLogger(__name__)

DEFAULT_SCREENER_UNIVERSE: List[str] = [
    "RELIANCE",
    "TCS",
    "HDFCBANK",
    "INFY",
    "ICICIBANK",
    "ITC",
    "LT",
    "SBIN",
    "HAL",
    "BEL",
    "TATAMOTORS",
    "SUNPHARMA",
]


def _extract_summary_row(analysis: Dict[str, Any]) -> Dict[str, Any]:
    scores = analysis.get("quant_scores") or {}
    conf = scores.get("confidence") or {}
    fund = analysis.get("fundamentals") or {}
    ref = analysis.get("reference_levels") or {}
    rf = analysis.get("risk_flags") or {}

    return {
        "ticker": analysis.get("ticker"),
        "symbol": analysis.get("symbol"),
        "company_name": analysis.get("company_name"),
        "sector": analysis.get("sector"),
        "cmp": analysis.get("cmp"),
        "pct_change": analysis.get("pct_change"),
        "setup_score": scores.get("overall"),
        "setup_label": scores.get("setup_label"),
        "technical": scores.get("technical"),
        "fundamental": scores.get("fundamental"),
        "sentiment": scores.get("sentiment"),
        "risk_reward_score": scores.get("risk_reward"),
        "confidence_pct": conf.get("score_pct"),
        "confidence_label": conf.get("label"),
        "pe_ratio": fund.get("pe_ratio"),
        "pb_ratio": fund.get("pb_ratio"),
        "roe_pct": fund.get("roe_pct"),
        "debt_to_equity": fund.get("debt_to_equity"),
        "risk_reward": ref.get("risk_reward"),
        "stop_loss": ref.get("stop_loss"),
        "active_risk_flags": rf.get("active_count", 0),
        "has_high_risk_flag": any(f.get("status") == "HIGH" for f in (rf.get("flags") or [])),
        "as_of": (analysis.get("data_as_of") or {}).get("price_ohlcv", {}).get("as_of"),
    }


def compare_stocks(
    service: StockIntelligenceService,
    tickers: List[str],
) -> Dict[str, Any]:
    """Analyze 1-4 tickers side by side without peer fan-out for low latency."""
    cleaned: List[str] = []
    for t in tickers:
        sym = t.strip().upper().replace(".NS", "").replace(".BO", "")
        if sym and sym not in cleaned:
            cleaned.append(sym)
    cleaned = cleaned[:4]

    items: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    for sym in cleaned:
        try:
            analysis = service.analyze_stock(sym, persist=False, include_peers=False)
            items.append(_extract_summary_row(analysis))
        except Exception as exc:
            logger.warning("Comparison fetch failed for %s: %s", sym, exc)
            errors.append({"ticker": sym, "error": str(exc)})

    return {"items": items, "errors": errors, "count": len(items)}


def screen_stocks(
    service: StockIntelligenceService,
    tickers: Optional[List[str]] = None,
    min_score: Optional[int] = None,
    sector: Optional[str] = None,
    max_pe: Optional[float] = None,
    max_debt_to_equity: Optional[float] = None,
    exclude_high_risk: bool = False,
) -> Dict[str, Any]:
    """Evaluate universe and apply deterministic backend filters."""
    raw_list = tickers if tickers else DEFAULT_SCREENER_UNIVERSE
    cleaned: List[str] = []
    for t in raw_list:
        sym = t.strip().upper().replace(".NS", "").replace(".BO", "")
        if sym and sym not in cleaned:
            cleaned.append(sym)

    all_rows: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []

    for sym in cleaned[:25]:
        try:
            analysis = service.analyze_stock(sym, persist=False, include_peers=False)
            all_rows.append(_extract_summary_row(analysis))
        except Exception as exc:
            errors.append({"ticker": sym, "error": str(exc)})

    filtered: List[Dict[str, Any]] = []
    for row in all_rows:
        score = row.get("setup_score")
        if min_score is not None and (score is None or score < min_score):
            continue
        if sector and sector.lower() != "all":
            if (row.get("sector") or "").lower() != sector.lower():
                continue
        if max_pe is not None:
            pe = row.get("pe_ratio")
            if pe is None or pe > max_pe:
                continue
        if max_debt_to_equity is not None:
            de = row.get("debt_to_equity")
            if de is None or de > max_debt_to_equity:
                continue
        if exclude_high_risk and row.get("has_high_risk_flag"):
            continue
        filtered.append(row)

    filtered.sort(key=lambda r: (r["setup_score"] if r["setup_score"] is not None else -1), reverse=True)
    sectors = sorted({r["sector"] for r in all_rows if r.get("sector")})

    return {
        "total_scanned": len(all_rows),
        "matched_count": len(filtered),
        "available_sectors": sectors,
        "results": filtered,
        "errors": errors,
    }


def score_portfolio_holdings(
    service: StockIntelligenceService,
    user_id: str,
) -> Dict[str, Any]:
    """
    Score each holding from the user's portfolio and flag weak positions
    (setup score < 55, active HIGH risk flag, or CMP <= reference invalidation stop).
    """
    holdings = service.repository.list_holdings(user_id)
    if not holdings:
        return {
            "user_id": user_id,
            "total_invested": 0.0,
            "total_market_value": 0.0,
            "total_unrealized_pnl": 0.0,
            "total_unrealized_pnl_pct": None,
            "weighted_setup_score": None,
            "weak_count": 0,
            "holdings": [],
        }

    scored_rows: List[Dict[str, Any]] = []
    total_invested = 0.0
    total_market = 0.0

    for h in holdings:
        qty = float(h["quantity"])
        avg_buy = float(h["avg_buy_price"])
        invested = round(qty * avg_buy, 2)
        total_invested += invested

        try:
            analysis = service.analyze_stock(h["ticker"], persist=False, include_peers=False)
            cmp_val = float(analysis["cmp"])
            scores = analysis.get("quant_scores") or {}
            setup_score = scores.get("overall")
            conf = scores.get("confidence") or {}
            ref = analysis.get("reference_levels") or {}
            stop_loss = ref.get("stop_loss")
            rf = analysis.get("risk_flags") or {}
            high_flags = [f["title"] for f in (rf.get("flags") or []) if f.get("status") == "HIGH"]

            market_val = round(qty * cmp_val, 2)
            pnl = round(market_val - invested, 2)
            pnl_pct = round((pnl / invested) * 100.0, 2) if invested > 0 else None
            total_market += market_val

            weak_reasons: List[str] = []
            if setup_score is not None and setup_score < 55:
                weak_reasons.append(f"Weak setup score ({setup_score}/100 < 55)")
            if high_flags:
                weak_reasons.append(f"High risk flag: {', '.join(high_flags)}")
            if stop_loss is not None and cmp_val <= float(stop_loss):
                weak_reasons.append(f"CMP (₹{cmp_val}) breached reference stop (₹{stop_loss})")

            scored_rows.append(
                {
                    "id": h["id"],
                    "ticker": h["ticker"],
                    "company_name": analysis.get("company_name"),
                    "sector": analysis.get("sector"),
                    "quantity": qty,
                    "avg_buy_price": avg_buy,
                    "cmp": cmp_val,
                    "invested_value": invested,
                    "market_value": market_val,
                    "unrealized_pnl": pnl,
                    "unrealized_pnl_pct": pnl_pct,
                    "setup_score": setup_score,
                    "setup_label": scores.get("setup_label"),
                    "confidence_pct": conf.get("score_pct"),
                    "reference_stop": stop_loss,
                    "is_weak": len(weak_reasons) > 0,
                    "weak_reasons": weak_reasons,
                    "notes": h.get("notes"),
                }
            )
        except Exception as exc:
            total_market += invested
            scored_rows.append(
                {
                    "id": h["id"],
                    "ticker": h["ticker"],
                    "company_name": h["ticker"],
                    "sector": None,
                    "quantity": qty,
                    "avg_buy_price": avg_buy,
                    "cmp": None,
                    "invested_value": invested,
                    "market_value": None,
                    "unrealized_pnl": None,
                    "unrealized_pnl_pct": None,
                    "setup_score": None,
                    "setup_label": "DATA UNAVAILABLE",
                    "confidence_pct": 0,
                    "reference_stop": None,
                    "is_weak": False,
                    "weak_reasons": [f"Analysis unavailable: {exc}"],
                    "notes": h.get("notes"),
                }
            )

    # Weight % and value-weighted setup score
    weighted_score_num = 0.0
    weighted_score_den = 0.0
    for row in scored_rows:
        mv = row["market_value"] if row["market_value"] is not None else row["invested_value"]
        row["weight_pct"] = round((mv / total_market) * 100.0, 2) if total_market > 0 else 0.0
        if row["setup_score"] is not None and mv > 0:
            weighted_score_num += float(row["setup_score"]) * mv
            weighted_score_den += mv

    total_pnl = round(total_market - total_invested, 2)
    total_pnl_pct = round((total_pnl / total_invested) * 100.0, 2) if total_invested > 0 else None
    weighted_setup_score = (
        round(weighted_score_num / weighted_score_den, 1) if weighted_score_den > 0 else None
    )

    return {
        "user_id": user_id,
        "total_invested": round(total_invested, 2),
        "total_market_value": round(total_market, 2),
        "total_unrealized_pnl": total_pnl,
        "total_unrealized_pnl_pct": total_pnl_pct,
        "weighted_setup_score": weighted_setup_score,
        "weak_count": sum(1 for r in scored_rows if r["is_weak"]),
        "holdings": scored_rows,
    }


def evaluate_user_alerts(
    service: StockIntelligenceService,
    user_id: str,
    prefetched_analysis: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluate active alert rules (score_change, stop_breach) for a user and persist
    any triggered AlertEvent rows.
    """
    rules = [r for r in service.repository.list_alert_rules(user_id) if r.get("is_active")]
    if not rules:
        return []

    cache_by_ticker: Dict[str, Dict[str, Any]] = {}
    if prefetched_analysis and prefetched_analysis.get("ticker"):
        cache_by_ticker[prefetched_analysis["ticker"].upper()] = prefetched_analysis

    triggered_events: List[Dict[str, Any]] = []
    for rule in rules:
        sym = rule["ticker"].upper()
        if prefetched_analysis and sym not in cache_by_ticker:
            continue
        analysis = cache_by_ticker.get(sym)
        if analysis is None:
            try:
                analysis = service.analyze_stock(sym, persist=False, include_peers=False)
                cache_by_ticker[sym] = analysis
            except Exception as exc:
                logger.warning("Alert evaluation skipped for %s: %s", sym, exc)
                continue

        cmp_val = analysis.get("cmp")
        curr_score = (analysis.get("quant_scores") or {}).get("overall")
        ref_stop = (analysis.get("reference_levels") or {}).get("stop_loss")

        if rule["rule_type"] == "stop_breach":
            stop_level = float(rule["threshold"]) if rule["threshold"] > 0 else ref_stop
            if cmp_val is not None and stop_level is not None and float(cmp_val) <= float(stop_level):
                msg = f"{sym} CMP (₹{cmp_val}) breached stop level ₹{stop_level}."
                ev = service.repository.record_alert_event(
                    rule_id=rule["id"],
                    user_id=user_id,
                    ticker=sym,
                    rule_type="stop_breach",
                    message=msg,
                    triggered_price=float(cmp_val),
                    triggered_score=curr_score,
                )
                triggered_events.append(ev)

        elif rule["rule_type"] == "score_change":
            base = rule.get("baseline_score")
            delta_req = float(rule["threshold"])
            if curr_score is not None and base is not None:
                diff = abs(int(curr_score) - int(base))
                if diff >= delta_req:
                    msg = f"{sym} setup score shifted by {int(curr_score) - int(base):+d} pts (from {base} to {curr_score})."
                    ev = service.repository.record_alert_event(
                        rule_id=rule["id"],
                        user_id=user_id,
                        ticker=sym,
                        rule_type="score_change",
                        message=msg,
                        triggered_price=float(cmp_val) if cmp_val is not None else None,
                        triggered_score=int(curr_score),
                    )
                    triggered_events.append(ev)

    return triggered_events
