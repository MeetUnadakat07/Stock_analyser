"""
Sector / Peer Comparison using Official Nifty 500 Industry Mapping.

Computes real peer medians for valuation (P/E, P/B) and capital efficiency (ROE %,
plus ROCE % when exposed by a connected official fundamentals source). Never invents
hardcoded sector benchmarks or ROCE proxies.
"""
import logging
import statistics
from typing import Any, Dict, List, Optional

from backend.backtest.universe import load_nifty500_constituents
from backend.providers.base import FundamentalsProvider
from backend.providers.dalalos_provider import DalalOSClient, _to_float
from backend.providers.indian_feeds import CompositeFundamentalsProvider
from backend.scoring_config import PEER_COMPARISON_CONFIG

logger = logging.getLogger(__name__)


def _median_or_none(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(float(statistics.median(clean)), 2)


def _rel_pct_diff(target: Optional[float], benchmark: Optional[float]) -> Optional[float]:
    if target is None or benchmark is None or benchmark == 0:
        return None
    return round(((target - benchmark) / abs(benchmark)) * 100.0, 2)


def _abs_diff(target: Optional[float], benchmark: Optional[float]) -> Optional[float]:
    if target is None or benchmark is None:
        return None
    return round(target - benchmark, 2)


def find_industry_peers(
    ticker: str,
    fallback_sector: Optional[str] = None,
    max_peers: int = int(PEER_COMPARISON_CONFIG["max_peers"]),
    constituents: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Locate same-industry NSE peers from Nifty 500 constituent list."""
    clean = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    items = constituents if constituents is not None else load_nifty500_constituents()

    target_industry: Optional[str] = None
    for row in items:
        if row["symbol"] == clean:
            target_industry = row.get("industry") or None
            break

    if not target_industry:
        return {
            "industry": fallback_sector,
            "matched_by": "none",
            "peers": [],
        }

    peers = [
        row
        for row in items
        if row["symbol"] != clean and (row.get("industry") or "").lower() == target_industry.lower()
    ][:max_peers]

    return {
        "industry": target_industry,
        "matched_by": "nifty500_industry",
        "peers": peers,
    }


def compute_peer_comparison(
    ticker: str,
    stock_fundamentals: Dict[str, Any],
    fundamentals_provider: FundamentalsProvider,
    fallback_sector: Optional[str] = None,
    max_peers: int = int(PEER_COMPARISON_CONFIG["max_peers"]),
    constituents: Optional[List[Dict[str, str]]] = None,
    dalalos_client: Optional[DalalOSClient] = None,
) -> Dict[str, Any]:
    """
    Fetch real fundamentals for same-industry peers and compute relative
    valuation (P/E, P/B) and profitability (ROE %, ROCE % when available).

    When dalalos_client is configured, uses ONE cached GET /stocks/{q}/peers call
    (never calling DalalOS per peer in a loop). Falls back to Nifty 500 + provider loop
    if DalalOS is unconfigured or returns no peers.
    """
    clean = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    stock_pe = stock_fundamentals.get("pe_ratio")
    stock_pb = stock_fundamentals.get("pb_ratio")
    stock_roe = stock_fundamentals.get("roe_pct")
    stock_roce = stock_fundamentals.get("roce_pct")

    if dalalos_client is not None and dalalos_client.is_configured:
        env = dalalos_client.fetch_peers(clean)
        data = env.get("data")
        if env.get("status") == "success" and isinstance(data, dict):
            raw_peers = data.get("peers") or []
            peer_as_of = env.get("as_of") or env.get("cached_at")
            dal_rows: List[Dict[str, Any]] = []
            for row in raw_peers:
                if not isinstance(row, dict):
                    continue
                sym = (row.get("nse_symbol") or "").strip().upper()
                if row.get("is_query") is True or (sym and sym == clean):
                    continue
                if not sym:
                    continue
                pe_v = _to_float(row.get("pe"))
                pb_v = _to_float(row.get("pb"))
                roe_frac = _to_float(row.get("roe"))
                roce_frac = _to_float(row.get("roce"))
                dal_rows.append(
                    {
                        "symbol": sym,
                        "yf_symbol": f"{sym}.NS",
                        "company_name": row.get("name") or sym,
                        "pe_ratio": round(pe_v, 2) if pe_v is not None else None,
                        "pb_ratio": round(pb_v, 2) if pb_v is not None else None,
                        "roe_pct": round(roe_frac * 100.0, 2) if roe_frac is not None else None,
                        "roce_pct": round(roce_frac * 100.0, 2) if roce_frac is not None else None,
                        "as_of": peer_as_of,
                    }
                )
                if len(dal_rows) >= max_peers:
                    break

            if dal_rows:
                med_pe = _median_or_none([r["pe_ratio"] for r in dal_rows])
                med_pb = _median_or_none([r["pb_ratio"] for r in dal_rows])
                med_roe = _median_or_none([r["roe_pct"] for r in dal_rows])
                med_roce = _median_or_none([r["roce_pct"] for r in dal_rows])
                roce_note = (
                    "ROCE % unavailable for this peer group."
                    if (stock_roce is None and med_roce is None)
                    else None
                )
                return {
                    "industry": data.get("grain_value") or fallback_sector,
                    "source": "dalalos",
                    "status": "ok",
                    "note": roce_note,
                    "peers_count": len(dal_rows),
                    "peers": dal_rows,
                    "medians": {
                        "pe_ratio": med_pe,
                        "pb_ratio": med_pb,
                        "roe_pct": med_roe,
                        "roce_pct": med_roce,
                    },
                    "relative": {
                        "pe_vs_peer_pct": _rel_pct_diff(stock_pe, med_pe),
                        "pb_vs_peer_pct": _rel_pct_diff(stock_pb, med_pb),
                        "roe_vs_peer_diff_pts": _abs_diff(stock_roe, med_roe),
                        "roce_vs_peer_diff_pts": _abs_diff(stock_roce, med_roce),
                    },
                }

    match = find_industry_peers(
        ticker=ticker,
        fallback_sector=fallback_sector,
        max_peers=max_peers,
        constituents=constituents,
    )
    peer_defs = match["peers"]
    industry = match["industry"]

    if not peer_defs:
        return {
            "industry": industry,
            "status": "unavailable",
            "note": "No matching industry peers found in Nifty 500 constituent list.",
            "peers": [],
            "medians": {
                "pe_ratio": None,
                "pb_ratio": None,
                "roe_pct": None,
                "roce_pct": None,
            },
            "relative": {
                "pe_vs_peer_pct": None,
                "pb_vs_peer_pct": None,
                "roe_vs_peer_diff_pts": None,
                "roce_vs_peer_diff_pts": None,
            },
        }

    peer_rows: List[Dict[str, Any]] = []
    for p in peer_defs:
        try:
            # Never call DalalOS per peer in a loop when falling back to Nifty 500
            if isinstance(fundamentals_provider, CompositeFundamentalsProvider):
                f_res = fundamentals_provider.fetch_fundamentals(p["yf_symbol"], include_dalalos=False)
            else:
                f_res = fundamentals_provider.fetch_fundamentals(p["yf_symbol"])
            fields = f_res.fields
            pe = fields["pe_ratio"].value if "pe_ratio" in fields else None
            pb = fields["pb_ratio"].value if "pb_ratio" in fields else None
            roe = fields["roe_pct"].value if "roe_pct" in fields else None
            roce = fields["roce_pct"].value if "roce_pct" in fields else None
            as_of = fields["pe_ratio"].as_of if ("pe_ratio" in fields and fields["pe_ratio"].as_of) else None
            peer_rows.append(
                {
                    "symbol": p["symbol"],
                    "yf_symbol": p["yf_symbol"],
                    "company_name": f_res.company_name or p.get("company_name") or p["symbol"],
                    "pe_ratio": pe,
                    "pb_ratio": pb,
                    "roe_pct": roe,
                    "roce_pct": roce,
                    "as_of": as_of,
                }
            )
        except Exception as exc:
            logger.warning("Peer fundamentals fetch failed for %s: %s", p["yf_symbol"], exc)

    med_pe = _median_or_none([r["pe_ratio"] for r in peer_rows])
    med_pb = _median_or_none([r["pb_ratio"] for r in peer_rows])
    med_roe = _median_or_none([r["roe_pct"] for r in peer_rows])
    med_roce = _median_or_none([r["roce_pct"] for r in peer_rows])

    roce_note = (
        "ROCE % is unavailable for this peer group (set DALALOS_API_KEY to populate Indian peer ROCE)."
        if (stock_roce is None and med_roce is None)
        else None
    )

    return {
        "industry": industry,
        "status": "ok" if peer_rows else "unavailable",
        "note": roce_note,
        "peers_count": len(peer_rows),
        "peers": peer_rows,
        "medians": {
            "pe_ratio": med_pe,
            "pb_ratio": med_pb,
            "roe_pct": med_roe,
            "roce_pct": med_roce,
        },
        "relative": {
            "pe_vs_peer_pct": _rel_pct_diff(stock_pe, med_pe),
            "pb_vs_peer_pct": _rel_pct_diff(stock_pb, med_pb),
            "roe_vs_peer_diff_pts": _abs_diff(stock_roe, med_roe),
            "roce_vs_peer_diff_pts": _abs_diff(stock_roce, med_roce),
        },
    }
