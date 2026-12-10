"""
Deterministic Risk Flags Engine:
Checks High Promoter Pledge, Rising / Elevated Debt, Low Liquidity, and Upcoming Earnings.
"""
from datetime import date, datetime, timezone
import math
from typing import Any, Dict, List, Optional
import pandas as pd

from backend.scoring_config import RISK_FLAG_THRESHOLDS


def evaluate_risk_flags(
    df: Optional[pd.DataFrame],
    promoter_pledge_pct: Optional[float],
    debt_to_equity: Optional[float],
    debt_change_pct: Optional[float],
    next_earnings_date: Optional[str],
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Evaluate the four required risk checks from real observed metrics.
    Unavailable inputs produce status='UNAVAILABLE' rather than false 'CLEAR'.
    """
    t = RISK_FLAG_THRESHOLDS
    flags: List[Dict[str, Any]] = []

    # 1. High Promoter Pledge
    if promoter_pledge_pct is None:
        flags.append(
            {
                "id": "high_pledge",
                "title": "High Promoter Pledge",
                "status": "UNAVAILABLE",
                "triggered": False,
                "value": None,
                "detail": "Promoter pledge % unavailable (set DALALOS_API_KEY or supply OFFICIAL_FEED_DIR/shareholding.json).",
            }
        )
    elif promoter_pledge_pct > t["high_pledge_high_pct"]:
        flags.append(
            {
                "id": "high_pledge",
                "title": "High Promoter Pledge",
                "status": "HIGH",
                "triggered": True,
                "value": round(promoter_pledge_pct, 2),
                "detail": f"Promoter pledge is {promoter_pledge_pct:.1f}% (> {t['high_pledge_high_pct']:.0f}% threshold).",
            }
        )
    elif promoter_pledge_pct > t["high_pledge_med_pct"]:
        flags.append(
            {
                "id": "high_pledge",
                "title": "High Promoter Pledge",
                "status": "MEDIUM",
                "triggered": True,
                "value": round(promoter_pledge_pct, 2),
                "detail": f"Elevated promoter pledge at {promoter_pledge_pct:.1f}% (> {t['high_pledge_med_pct']:.0f}%).",
            }
        )
    else:
        flags.append(
            {
                "id": "high_pledge",
                "title": "High Promoter Pledge",
                "status": "CLEAR",
                "triggered": False,
                "value": round(promoter_pledge_pct, 2),
                "detail": f"Promoter pledge is {promoter_pledge_pct:.1f}% (within threshold).",
            }
        )

    # 2. Rising / Elevated Debt
    if debt_change_pct is None and debt_to_equity is None:
        flags.append(
            {
                "id": "rising_debt",
                "title": "Rising / Elevated Debt",
                "status": "UNAVAILABLE",
                "triggered": False,
                "value": None,
                "detail": "Debt/Equity and multi-period debt trend unavailable.",
            }
        )
    else:
        yoy_rising = debt_change_pct is not None and debt_change_pct > t["rising_debt_yoy_pct"]
        high_de = debt_to_equity is not None and debt_to_equity > t["high_de_ratio"]
        med_de = debt_to_equity is not None and debt_to_equity > t["med_de_ratio"]

        if high_de and yoy_rising:
            status = "HIGH"
            triggered = True
        elif high_de or yoy_rising:
            status = "MEDIUM" if not high_de else "HIGH"
            triggered = True
        elif med_de:
            status = "MEDIUM"
            triggered = True
        else:
            status = "CLEAR"
            triggered = False

        parts = []
        if debt_change_pct is not None:
            parts.append(f"Total Debt YoY {debt_change_pct:+.1f}%")
        if debt_to_equity is not None:
            parts.append(f"D/E {debt_to_equity:.2f}x")
        flags.append(
            {
                "id": "rising_debt",
                "title": "Rising / Elevated Debt",
                "status": status,
                "triggered": triggered,
                "value": {"debt_change_pct": debt_change_pct, "debt_to_equity": debt_to_equity},
                "detail": " · ".join(parts),
            }
        )

    # 3. Low Liquidity (20-day average daily turnover in INR & volume)
    lookback = int(t["liquidity_lookback_days"])
    avg_turnover_inr: Optional[float] = None
    avg_vol: Optional[float] = None
    if df is not None and "Volume" in df and "Close" in df and len(df) >= 5:
        tail = df.tail(lookback)
        valid = tail[["Close", "Volume"]].dropna()
        if not valid.empty and float(valid["Volume"].sum()) > 0:
            avg_vol = round(float(valid["Volume"].mean()), 0)
            avg_turnover_inr = round(float((valid["Close"] * valid["Volume"]).mean()), 2)

    if avg_turnover_inr is None or avg_vol is None:
        flags.append(
            {
                "id": "low_liquidity",
                "title": "Low Liquidity",
                "status": "UNAVAILABLE",
                "triggered": False,
                "value": None,
                "detail": "Trading volume unavailable to assess daily turnover.",
            }
        )
    elif avg_turnover_inr < t["low_liq_high_turnover_inr"] or avg_vol < t["low_liq_min_shares"]:
        cr = avg_turnover_inr / 10_000_000.0
        flags.append(
            {
                "id": "low_liquidity",
                "title": "Low Liquidity",
                "status": "HIGH",
                "triggered": True,
                "value": {"avg_daily_turnover_inr": avg_turnover_inr, "avg_daily_volume": avg_vol},
                "detail": f"Thin liquidity: ~₹{cr:.2f} Cr/day avg turnover ({int(avg_vol):,} shares/day).",
            }
        )
    elif avg_turnover_inr < t["low_liq_med_turnover_inr"]:
        cr = avg_turnover_inr / 10_000_000.0
        flags.append(
            {
                "id": "low_liquidity",
                "title": "Low Liquidity",
                "status": "MEDIUM",
                "triggered": True,
                "value": {"avg_daily_turnover_inr": avg_turnover_inr, "avg_daily_volume": avg_vol},
                "detail": f"Moderate liquidity: ~₹{cr:.2f} Cr/day avg turnover.",
            }
        )
    else:
        cr = avg_turnover_inr / 10_000_000.0
        flags.append(
            {
                "id": "low_liquidity",
                "title": "Low Liquidity",
                "status": "CLEAR",
                "triggered": False,
                "value": {"avg_daily_turnover_inr": avg_turnover_inr, "avg_daily_volume": avg_vol},
                "detail": f"Adequate liquidity: ~₹{cr:.2f} Cr/day avg turnover.",
            }
        )

    # 4. Upcoming Earnings
    if not next_earnings_date:
        flags.append(
            {
                "id": "upcoming_earnings",
                "title": "Upcoming Earnings",
                "status": "UNAVAILABLE",
                "triggered": False,
                "value": None,
                "detail": "Next earnings date unavailable from feed.",
            }
        )
    else:
        today = reference_date or datetime.now(timezone.utc).date()
        try:
            ed = date.fromisoformat(str(next_earnings_date)[:10])
            days_until = (ed - today).days
            if 0 <= days_until <= int(t["earnings_imminent_days"]):
                flags.append(
                    {
                        "id": "upcoming_earnings",
                        "title": "Upcoming Earnings",
                        "status": "MEDIUM",
                        "triggered": True,
                        "value": {"date": ed.isoformat(), "days_until": days_until},
                        "detail": f"Earnings scheduled on {ed.isoformat()} ({days_until} days away — event volatility risk).",
                    }
                )
            else:
                flags.append(
                    {
                        "id": "upcoming_earnings",
                        "title": "Upcoming Earnings",
                        "status": "CLEAR",
                        "triggered": False,
                        "value": {"date": ed.isoformat(), "days_until": days_until},
                        "detail": f"Next earnings date {ed.isoformat()} ({days_until} days).",
                    }
                )
        except ValueError:
            flags.append(
                {
                    "id": "upcoming_earnings",
                    "title": "Upcoming Earnings",
                    "status": "UNAVAILABLE",
                    "triggered": False,
                    "value": None,
                    "detail": "Unparseable earnings date.",
                }
            )

    active_count = sum(1 for f in flags if f["triggered"])
    verified_count = sum(1 for f in flags if f["status"] != "UNAVAILABLE")
    return {
        "flags": flags,
        "active_count": active_count,
        "verified_count": verified_count,
        "total_checks": len(flags),
    }
