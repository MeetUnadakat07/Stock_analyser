"""
Centralized Quantitative Scoring, Indicator, Reference-Level & Backtest Configuration.

All weights, lookback windows, factor thresholds, and backtest defaults live here
as the single source of truth.
"""
from typing import Dict, Tuple

PILLAR_WEIGHTS: Dict[str, float] = {
    "technical": 0.35,
    "fundamental": 0.30,
    "sentiment": 0.20,
    "risk_reward": 0.15,
}

TECHNICAL_FACTOR_WEIGHTS: Dict[str, float] = {
    "ema200": 0.35,
    "ema50": 0.25,
    "rsi": 0.25,
    "macd": 0.15,
}

FUNDAMENTAL_FACTOR_WEIGHTS: Dict[str, float] = {
    "roe": 0.20,
    "roce_pct": 0.20,
    "debt_to_equity": 0.25,
    "pe": 0.20,
    "promoter_pledge": 0.15,
}

SENTIMENT_FACTOR_WEIGHTS: Dict[str, float] = {
    "pcr": 0.50,
    "delivery_pct": 0.50,
}

RISK_REWARD_FACTOR_WEIGHTS: Dict[str, float] = {
    "risk_reward_ratio": 1.00,
}

INDICATOR_PARAMS: Dict[str, float] = {
    "ema_short": 50,
    "ema_long": 200,
    "rsi_period": 14,
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "bb_period": 20,
    "bb_std": 2.0,
    "atr_period": 14,
    "vol_min_returns": 20,
    "trading_days_per_year": 252,
}

SIGNAL_PARAMS: Dict[str, float] = {
    "ob_min_bars": 15,
    "ob_displacement_mult": 1.5,
    "fvg_min_bars": 5,
    "cross_lookback_bars": 20,
    "divergence_lookback": 60,
    "sweep_lookback": 40,
    "sweep_recent_bars": 5,
    "swing_window": 5,
}

FACTOR_THRESHOLDS: Dict[str, Dict[str, float]] = {
    "ema200": {"above": 85.0, "below": 25.0},
    "ema50": {"above": 80.0, "below": 35.0},
    "rsi": {
        "oversold_cutoff": 35.0,
        "oversold_score": 80.0,
        "neutral_high_cutoff": 60.0,
        "neutral_score": 70.0,
        "elevated_cutoff": 75.0,
        "elevated_score": 55.0,
        "overbought_score": 30.0,
    },
    "macd": {"bullish": 75.0, "bearish": 35.0},
    "roe": {
        "high_cutoff": 20.0,
        "high_score": 85.0,
        "mid_cutoff": 12.0,
        "mid_score": 70.0,
        "low_cutoff": 5.0,
        "low_score": 50.0,
        "weak_score": 25.0,
    },
    "roce_pct": {
        "high_cutoff": 20.0,
        "high_score": 85.0,
        "mid_cutoff": 14.0,
        "mid_score": 70.0,
        "low_cutoff": 8.0,
        "low_score": 50.0,
        "weak_score": 25.0,
    },
    "debt_to_equity": {
        "low_cutoff": 0.4,
        "low_score": 85.0,
        "mid_cutoff": 1.0,
        "mid_score": 65.0,
        "high_cutoff": 1.5,
        "high_score": 45.0,
        "excessive_score": 20.0,
    },
    "pe": {
        "reasonable_cutoff": 25.0,
        "reasonable_score": 80.0,
        "moderate_cutoff": 45.0,
        "moderate_score": 60.0,
        "rich_cutoff": 75.0,
        "rich_score": 40.0,
        "extreme_score": 25.0,
    },
    "promoter_pledge": {
        "clean_score": 85.0,
        "low_cutoff": 10.0,
        "low_score": 60.0,
        "mid_cutoff": 20.0,
        "mid_score": 40.0,
        "high_score": 15.0,
    },
    "pcr": {
        "balanced_low": 0.8,
        "balanced_high": 1.3,
        "balanced_score": 80.0,
        "contrarian_cutoff": 0.7,
        "contrarian_score": 65.0,
        "default_score": 50.0,
    },
    "delivery_pct": {
        "high_cutoff": 50.0,
        "high_score": 85.0,
        "mid_cutoff": 40.0,
        "mid_score": 68.0,
        "low_score": 45.0,
    },
    "risk_reward": {
        "tier1_cutoff": 3.0,
        "tier1_score": 90.0,
        "tier2_cutoff": 2.0,
        "tier2_score": 75.0,
        "tier3_cutoff": 1.5,
        "tier3_score": 60.0,
        "tier4_cutoff": 1.0,
        "tier4_score": 45.0,
        "poor_score": 25.0,
    },
}

CONFIDENCE_THRESHOLDS: Dict[str, int] = {
    "high": 85,
    "moderate": 60,
}

SETUP_CLASSIFICATION_THRESHOLDS: Dict[str, int] = {
    "favorable": 75,
    "constructive": 55,
    "neutral": 45,
    "cautious": 30,
}

REFERENCE_LEVEL_PARAMS: Dict[str, object] = {
    "stop_atr_mult": 0.5,
    "fallback_stop_factor": 0.98,
    "min_overhead_gap_pct": 1.005,
    "dedup_gap_pct": 0.005,
    "atr_target_mults": (2.0, 3.5),
    "volatility_horizon_days": 20,
}

BACKTEST_DEFAULTS: Dict[str, object] = {
    "years": 5,
    "initial_capital": 1_000_000.0,
    "max_positions": 10,
    "entry_score_threshold": 70.0,
    "exit_score_threshold": 45.0,
    "max_holding_days": 25,
    "stop_atr_mult": 2.0,
    "cost_bps": 15.0,       # 0.15% per side (NSE STT + brokerage + exchange/stamp/GST)
    "slippage_bps": 10.0,   # 0.10% per side execution slippage
    "benchmark_symbol": "^NSEI",
}

RISK_FLAG_THRESHOLDS: Dict[str, float] = {
    "high_pledge_high_pct": 20.0,
    "high_pledge_med_pct": 10.0,
    "rising_debt_yoy_pct": 15.0,
    "high_de_ratio": 1.5,
    "med_de_ratio": 1.0,
    "low_liq_high_turnover_inr": 10_000_000.0,   # ₹1 Cr / day
    "low_liq_med_turnover_inr": 50_000_000.0,    # ₹5 Cr / day
    "low_liq_min_shares": 10_000.0,
    "earnings_imminent_days": 14.0,
    "liquidity_lookback_days": 20,
}

PEER_COMPARISON_CONFIG: Dict[str, int] = {
    "max_peers": 5,
}

# Verified renamed / demerged NSE ticker fallbacks (verified via DalalOS /reports/{symbol})
SYMBOL_ALIASES: Dict[str, str] = {
    "ZOMATO": "ETERNAL",
    "TATAMOTORS": "TMPV",
}
ALIAS_CACHE_TTL_SECONDS: int = 30 * 24 * 3600  # 30 days


def get_scoring_config_snapshot() -> Dict[str, object]:
    """Serializable view of scoring config for /api/methodology."""
    return {
        "pillar_weights": PILLAR_WEIGHTS,
        "factor_weights": {
            "technical": TECHNICAL_FACTOR_WEIGHTS,
            "fundamental": FUNDAMENTAL_FACTOR_WEIGHTS,
            "sentiment": SENTIMENT_FACTOR_WEIGHTS,
            "risk_reward": RISK_REWARD_FACTOR_WEIGHTS,
        },
        "indicator_params": INDICATOR_PARAMS,
        "signal_params": SIGNAL_PARAMS,
        "factor_thresholds": FACTOR_THRESHOLDS,
        "confidence_thresholds": CONFIDENCE_THRESHOLDS,
        "setup_classification_thresholds": SETUP_CLASSIFICATION_THRESHOLDS,
        "backtest_defaults": BACKTEST_DEFAULTS,
        "risk_flag_thresholds": RISK_FLAG_THRESHOLDS,
        "symbol_aliases": SYMBOL_ALIASES,
    }
