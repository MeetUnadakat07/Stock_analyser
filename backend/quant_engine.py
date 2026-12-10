"""
Quantitative & Technical Analysis Engine for Indian Equities.

All weights, lookback windows, and thresholds are imported from backend.scoring_config.
Unavailable metrics remain None and are excluded from scoring, lowering the visible
confidence indicator rather than substituting defaults or proxies.
"""
import math
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd

from backend.scoring_config import (
    CONFIDENCE_THRESHOLDS,
    FACTOR_THRESHOLDS,
    FUNDAMENTAL_FACTOR_WEIGHTS,
    INDICATOR_PARAMS,
    PILLAR_WEIGHTS,
    REFERENCE_LEVEL_PARAMS,
    RISK_REWARD_FACTOR_WEIGHTS,
    SENTIMENT_FACTOR_WEIGHTS,
    SETUP_CLASSIFICATION_THRESHOLDS,
    SIGNAL_PARAMS,
    TECHNICAL_FACTOR_WEIGHTS,
)


def _is_valid_number(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def calculate_ema(series: pd.Series, period: int) -> pd.Series:
    """Calculate Exponential Moving Average (EMA)."""
    return series.ewm(span=period, adjust=False).mean()


def calculate_rsi(series: pd.Series, period: int = int(INDICATOR_PARAMS["rsi_period"])) -> pd.Series:
    """
    Calculate Wilder's Relative Strength Index (RSI) with exact textbook warm-up.

    Indices 0..period-1 are NaN. The first valid avg_gain / avg_loss at index `period`
    is the simple arithmetic mean of the first `period` price changes (delta[1..period]),
    avoiding the artificial zero at delta[0]. Subsequent bars use Wilder's smoothing:
    avg_t = (avg_{t-1} * (period - 1) + val_t) / period.
    """
    values = pd.Series(series, dtype=float)
    n = len(values)
    rsi_out = pd.Series(np.nan, index=values.index, dtype=float)
    if n <= period:
        return rsi_out

    delta = values.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)

    avg_gain = np.full(n, np.nan, dtype=float)
    avg_loss = np.full(n, np.nan, dtype=float)

    avg_gain[period] = float(gain.iloc[1 : period + 1].mean())
    avg_loss[period] = float(loss.iloc[1 : period + 1].mean())

    gain_arr = gain.to_numpy(dtype=float)
    loss_arr = loss.to_numpy(dtype=float)

    for i in range(period + 1, n):
        avg_gain[i] = (avg_gain[i - 1] * (period - 1) + gain_arr[i]) / period
        avg_loss[i] = (avg_loss[i - 1] * (period - 1) + loss_arr[i]) / period

    for i in range(period, n):
        ag = avg_gain[i]
        al = avg_loss[i]
        if al == 0.0 and ag > 0.0:
            rsi_out.iloc[i] = 100.0
        elif al == 0.0 and ag == 0.0:
            rsi_out.iloc[i] = 50.0
        else:
            rs = ag / al
            rsi_out.iloc[i] = 100.0 - (100.0 / (1.0 + rs))

    return rsi_out


def calculate_macd(
    series: pd.Series,
    fast: int = int(INDICATOR_PARAMS["macd_fast"]),
    slow: int = int(INDICATOR_PARAMS["macd_slow"]),
    signal: int = int(INDICATOR_PARAMS["macd_signal"]),
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """Calculate MACD Line, Signal Line, and Histogram."""
    ema_fast = calculate_ema(series, fast)
    ema_slow = calculate_ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = calculate_ema(macd_line, signal)
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def calculate_bollinger_bands(
    series: pd.Series,
    period: int = int(INDICATOR_PARAMS["bb_period"]),
    std_dev: float = float(INDICATOR_PARAMS["bb_std"]),
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """Calculate Bollinger Bands (Upper, Middle, Lower)."""
    sma = series.rolling(window=period, min_periods=period).mean()
    std = series.rolling(window=period, min_periods=period).std()
    upper = sma + (std * std_dev)
    lower = sma - (std * std_dev)
    return upper, sma, lower


def calculate_atr_series(
    df: pd.DataFrame, period: int = int(INDICATOR_PARAMS["atr_period"])
) -> pd.Series:
    """Calculate Wilder Average True Range (ATR) series."""
    if df is None or len(df) < period + 1:
        return pd.Series(np.nan, index=df.index if df is not None else None, dtype=float)
    high = df["High"]
    low = df["Low"]
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def calculate_atr(
    df: pd.DataFrame, period: int = int(INDICATOR_PARAMS["atr_period"])
) -> Optional[float]:
    """Calculate latest Wilder Average True Range (ATR) if sufficient bars exist."""
    if df is None or len(df) < period + 1:
        return None
    atr_series = calculate_atr_series(df, period)
    latest = atr_series.iloc[-1]
    return round(float(latest), 2) if pd.notna(latest) and math.isfinite(float(latest)) else None


def detect_order_blocks(df: pd.DataFrame) -> Dict[str, Optional[Dict[str, float]]]:
    """
    Detect most recent Smart Money Concept (SMC) Order Blocks from historical candles.
    Returns None for a side if no qualifying candle pattern is found.
    """
    bullish_ob: Optional[Dict[str, float]] = None
    bearish_ob: Optional[Dict[str, float]] = None

    min_bars = int(SIGNAL_PARAMS["ob_min_bars"])
    disp_mult = float(SIGNAL_PARAMS["ob_displacement_mult"])

    if df is None or len(df) < min_bars:
        return {"bullish": None, "bearish": None}

    for i in range(len(df) - 3, 5, -1):
        c_open = float(df["Open"].iloc[i])
        c_close = float(df["Close"].iloc[i])
        c_high = float(df["High"].iloc[i])
        c_low = float(df["Low"].iloc[i])
        next_close = float(df["Close"].iloc[i + 1])

        if c_close < c_open and bullish_ob is None:
            if next_close > c_high and (next_close - c_close) > (c_high - c_low) * disp_mult:
                bullish_ob = {"low": round(c_low, 2), "high": round(c_high, 2)}

        if c_close > c_open and bearish_ob is None:
            if next_close < c_low and (c_close - next_close) > (c_high - c_low) * disp_mult:
                bearish_ob = {"low": round(c_low, 2), "high": round(c_high, 2)}

        if bullish_ob and bearish_ob:
            break

    return {"bullish": bullish_ob, "bearish": bearish_ob}


def detect_fair_value_gaps(df: pd.DataFrame) -> Dict[str, Optional[Dict[str, float]]]:
    """Detect most recent 3-Candle Fair Value Gaps (FVG). Returns None when absent."""
    bullish_fvg: Optional[Dict[str, float]] = None
    bearish_fvg: Optional[Dict[str, float]] = None

    if df is None or len(df) < int(SIGNAL_PARAMS["fvg_min_bars"]):
        return {"bullish": None, "bearish": None}

    for i in range(len(df) - 1, 2, -1):
        c1_high = float(df["High"].iloc[i - 2])
        c1_low = float(df["Low"].iloc[i - 2])
        c3_low = float(df["Low"].iloc[i])
        c3_high = float(df["High"].iloc[i])

        if c3_low > c1_high and bullish_fvg is None:
            bullish_fvg = {
                "low": round(c1_high, 2),
                "high": round(c3_low, 2),
                "mid": round((c1_high + c3_low) / 2.0, 2),
            }

        if c3_high < c1_low and bearish_fvg is None:
            bearish_fvg = {
                "low": round(c3_high, 2),
                "high": round(c1_low, 2),
                "mid": round((c3_high + c1_low) / 2.0, 2),
            }

        if bullish_fvg and bearish_fvg:
            break

    return {"bullish": bullish_fvg, "bearish": bearish_fvg}


def detect_ema_crosses(
    ema50_series: Optional[pd.Series],
    ema200_series: Optional[pd.Series],
    lookback_bars: int = int(SIGNAL_PARAMS["cross_lookback_bars"]),
) -> Optional[Dict[str, Any]]:
    """
    Detect 50/200 EMA alignment and recent Golden Cross / Death Cross events.
    Requires at least 200 bars; returns None otherwise.
    """
    min_long = int(INDICATOR_PARAMS["ema_long"])
    if ema50_series is None or ema200_series is None or len(ema200_series) < min_long:
        return None

    curr_50 = float(ema50_series.iloc[-1])
    curr_200 = float(ema200_series.iloc[-1])
    if not (math.isfinite(curr_50) and math.isfinite(curr_200)):
        return None

    regime = "golden_cross_regime" if curr_50 >= curr_200 else "death_cross_regime"
    recent_cross: Optional[str] = None
    bars_ago: Optional[int] = None

    start_idx = max(1, len(ema200_series) - lookback_bars)
    for i in range(len(ema200_series) - 1, start_idx - 1, -1):
        prev_diff = float(ema50_series.iloc[i - 1]) - float(ema200_series.iloc[i - 1])
        curr_diff = float(ema50_series.iloc[i]) - float(ema200_series.iloc[i])
        if prev_diff <= 0.0 and curr_diff > 0.0:
            recent_cross = "golden_cross"
            bars_ago = (len(ema200_series) - 1) - i
            break
        if prev_diff >= 0.0 and curr_diff < 0.0:
            recent_cross = "death_cross"
            bars_ago = (len(ema200_series) - 1) - i
            break

    return {
        "regime": regime,
        "recent_cross": recent_cross,
        "bars_ago": bars_ago,
    }


def _find_confirmed_swings(
    df: pd.DataFrame, swing_window: int
) -> Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]:
    """
    Return confirmed swing highs and swing lows (index, price).
    Pivot at index i is confirmed strictly using bars [i - swing_window .. i + swing_window].
    """
    highs_arr = df["High"].to_numpy(dtype=float)
    lows_arr = df["Low"].to_numpy(dtype=float)
    n = len(df)
    swing_highs: List[Tuple[int, float]] = []
    swing_lows: List[Tuple[int, float]] = []

    for i in range(swing_window, n - swing_window):
        win_h = highs_arr[i - swing_window : i + swing_window + 1]
        win_l = lows_arr[i - swing_window : i + swing_window + 1]
        if highs_arr[i] == np.max(win_h) and np.sum(win_h == highs_arr[i]) == 1:
            swing_highs.append((i, float(highs_arr[i])))
        if lows_arr[i] == np.min(win_l) and np.sum(win_l == lows_arr[i]) == 1:
            swing_lows.append((i, float(lows_arr[i])))

    return swing_highs, swing_lows


def detect_rsi_divergence(
    df: Optional[pd.DataFrame],
    rsi_series: Optional[pd.Series],
    lookback: int = int(SIGNAL_PARAMS["divergence_lookback"]),
    swing_window: int = int(SIGNAL_PARAMS["swing_window"]),
) -> Dict[str, Optional[Dict[str, Any]]]:
    """
    Detect Bullish (lower price low + higher RSI low) and Bearish (higher price high + lower RSI high)
    divergences across confirmed swing pivots within lookback. Returns None when absent.
    """
    if df is None or rsi_series is None or len(df) < (2 * swing_window + 5):
        return {"bullish": None, "bearish": None}

    sub_df = df.tail(lookback)
    sub_rsi = rsi_series.tail(lookback)
    swing_highs, swing_lows = _find_confirmed_swings(sub_df, swing_window)

    bullish_div: Optional[Dict[str, Any]] = None
    if len(swing_lows) >= 2:
        (i1, p1), (i2, p2) = swing_lows[-2], swing_lows[-1]
        r1 = float(sub_rsi.iloc[i1])
        r2 = float(sub_rsi.iloc[i2])
        if math.isfinite(r1) and math.isfinite(r2) and p2 < p1 and r2 > r1:
            bullish_div = {
                "prior_low": round(p1, 2),
                "recent_low": round(p2, 2),
                "prior_rsi": round(r1, 1),
                "recent_rsi": round(r2, 1),
            }

    bearish_div: Optional[Dict[str, Any]] = None
    if len(swing_highs) >= 2:
        (i1, p1), (i2, p2) = swing_highs[-2], swing_highs[-1]
        r1 = float(sub_rsi.iloc[i1])
        r2 = float(sub_rsi.iloc[i2])
        if math.isfinite(r1) and math.isfinite(r2) and p2 > p1 and r2 < r1:
            bearish_div = {
                "prior_high": round(p1, 2),
                "recent_high": round(p2, 2),
                "prior_rsi": round(r1, 1),
                "recent_rsi": round(r2, 1),
            }

    return {"bullish": bullish_div, "bearish": bearish_div}


def detect_liquidity_sweeps(
    df: Optional[pd.DataFrame],
    lookback: int = int(SIGNAL_PARAMS["sweep_lookback"]),
    swing_window: int = int(SIGNAL_PARAMS["swing_window"]),
    recent_bars: int = int(SIGNAL_PARAMS["sweep_recent_bars"]),
) -> Dict[str, Optional[Dict[str, Any]]]:
    """
    Detect recent Liquidity Sweeps (stop-runs):
    - Bullish sweep: recent candle wicks below a confirmed prior swing low and closes back above it.
    - Bearish sweep: recent candle wicks above a confirmed prior swing high and closes back below it.
    """
    if df is None or len(df) < (2 * swing_window + recent_bars + 2):
        return {"bullish": None, "bearish": None}

    sub_df = df.tail(lookback)
    n = len(sub_df)
    split = n - recent_bars
    if split <= 2 * swing_window:
        return {"bullish": None, "bearish": None}

    prior_df = sub_df.iloc[:split]
    recent_df = sub_df.iloc[split:]
    swing_highs, swing_lows = _find_confirmed_swings(prior_df, swing_window)

    bullish_sweep: Optional[Dict[str, Any]] = None
    if swing_lows:
        _, level = swing_lows[-1]
        for idx in range(len(recent_df) - 1, -1, -1):
            low_p = float(recent_df["Low"].iloc[idx])
            close_p = float(recent_df["Close"].iloc[idx])
            if low_p < level and close_p > level:
                bullish_sweep = {
                    "swept_level": round(level, 2),
                    "wick_low": round(low_p, 2),
                    "close": round(close_p, 2),
                }
                break

    bearish_sweep: Optional[Dict[str, Any]] = None
    if swing_highs:
        _, level = swing_highs[-1]
        for idx in range(len(recent_df) - 1, -1, -1):
            high_p = float(recent_df["High"].iloc[idx])
            close_p = float(recent_df["Close"].iloc[idx])
            if high_p > level and close_p < level:
                bearish_sweep = {
                    "swept_level": round(level, 2),
                    "wick_high": round(high_p, 2),
                    "close": round(close_p, 2),
                }
                break

    return {"bullish": bullish_sweep, "bearish": bearish_sweep}


def compute_volatility_ranges(
    cmp: Optional[float],
    closes: Optional[pd.Series],
    atr_14: Optional[float],
    horizon_days: int = int(REFERENCE_LEVEL_PARAMS["volatility_horizon_days"]),
) -> Optional[Dict[str, Any]]:
    """
    Compute objective, probability-free statistical dispersion ranges from realized
    historical log-return volatility and ATR(14).
    """
    if not _is_valid_number(cmp) or float(cmp) <= 0 or closes is None:
        return None

    clean_closes = closes.dropna()
    min_ret = int(INDICATOR_PARAMS["vol_min_returns"])
    if len(clean_closes) < min_ret + 1:
        return None

    log_ret = np.log(clean_closes / clean_closes.shift(1)).dropna()
    if len(log_ret) < min_ret:
        return None

    daily_vol = float(log_ret.std(ddof=1))
    if not math.isfinite(daily_vol) or daily_vol <= 0:
        return None

    cmp_f = float(cmp)
    trading_days = int(INDICATOR_PARAMS["trading_days_per_year"])
    annualized_vol_pct = round(daily_vol * math.sqrt(trading_days) * 100.0, 2)
    expected_1sigma = cmp_f * daily_vol * math.sqrt(horizon_days)
    atr_horizon = float(atr_14) * math.sqrt(horizon_days) if _is_valid_number(atr_14) else None

    return {
        "horizon_days": horizon_days,
        "daily_volatility_pct": round(daily_vol * 100.0, 2),
        "annualized_volatility_pct": annualized_vol_pct,
        "expected_1sigma_move_inr": round(expected_1sigma, 2),
        "atr_horizon_move_inr": round(atr_horizon, 2) if atr_horizon is not None else None,
        "bands": [
            {
                "label": "+0.5σ to +1.0σ Upper Volatility Band",
                "type": "upper",
                "low": round(cmp_f + 0.5 * expected_1sigma, 2),
                "high": round(cmp_f + 1.0 * expected_1sigma, 2),
            },
            {
                "label": "±0.5σ Central Volatility Band",
                "type": "neutral",
                "low": round(max(0.01, cmp_f - 0.5 * expected_1sigma), 2),
                "high": round(cmp_f + 0.5 * expected_1sigma, 2),
            },
            {
                "label": "-1.0σ to -0.5σ Lower Volatility Band",
                "type": "lower",
                "low": round(max(0.01, cmp_f - 1.0 * expected_1sigma), 2),
                "high": round(max(0.01, cmp_f - 0.5 * expected_1sigma), 2),
            },
        ],
        "note": (
            f"Symmetric {horizon_days}-trading-day statistical dispersion bands derived from "
            "realized log-return volatility (no directional probability implied)."
        ),
    }


def compute_reference_levels(
    cmp: float,
    df: Optional[pd.DataFrame],
    order_blocks: Dict[str, Optional[Dict[str, float]]],
    fair_value_gaps: Dict[str, Optional[Dict[str, float]]],
    bb_upper: Optional[float],
    bb_lower: Optional[float],
    high_52w: Optional[float],
    atr_14: Optional[float],
) -> Dict[str, Any]:
    """
    Compute educational reference support, invalidation, and upper resistance levels
    and derive the actual Risk:Reward ratio from those levels.
    """
    if not _is_valid_number(cmp) or cmp <= 0:
        return {
            "entry_low": None,
            "entry_high": None,
            "entry_range": None,
            "support_basis": None,
            "stop_loss": None,
            "stop_basis": None,
            "target_1": None,
            "target_1_basis": None,
            "target_1_rr": None,
            "target_2": None,
            "target_2_basis": None,
            "target_2_rr": None,
            "risk_per_share": None,
            "risk_reward_ratio": None,
            "risk_reward": None,
        }

    cmp = round(float(cmp), 2)
    bull_ob = (order_blocks or {}).get("bullish")
    bear_ob = (order_blocks or {}).get("bearish")
    bear_fvg = (fair_value_gaps or {}).get("bearish")

    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    support_basis: Optional[str] = None

    if bull_ob and _is_valid_number(bull_ob.get("low")) and bull_ob["low"] < cmp:
        entry_low = round(float(bull_ob["low"]), 2)
        ob_high = float(bull_ob.get("high", cmp))
        entry_high = round(min(cmp, ob_high) if ob_high >= entry_low else cmp, 2)
        support_basis = "Observed Bullish Order Block"
    elif _is_valid_number(bb_lower) and float(bb_lower) < cmp:
        entry_low = round(float(bb_lower), 2)
        entry_high = cmp
        support_basis = "20-Day Lower Bollinger Band"
    elif df is not None and len(df) >= 20:
        low_20d = float(df["Low"].tail(20).min())
        if math.isfinite(low_20d) and low_20d < cmp:
            entry_low = round(low_20d, 2)
            entry_high = cmp
            support_basis = "20-Day Swing Low"
        elif atr_14 is not None and atr_14 > 0:
            entry_low = round(max(0.01, cmp - atr_14), 2)
            entry_high = cmp
            support_basis = "1× ATR(14) Pullback Band"
    elif atr_14 is not None and atr_14 > 0:
        entry_low = round(max(0.01, cmp - atr_14), 2)
        entry_high = cmp
        support_basis = "1× ATR(14) Pullback Band"

    stop_atr_mult = float(REFERENCE_LEVEL_PARAMS["stop_atr_mult"])
    fallback_stop = float(REFERENCE_LEVEL_PARAMS["fallback_stop_factor"])
    stop_loss: Optional[float] = None
    stop_basis: Optional[str] = None
    if entry_low is not None:
        if atr_14 is not None and atr_14 > 0:
            stop_loss = round(max(0.01, entry_low - (stop_atr_mult * atr_14)), 2)
            stop_basis = f"{stop_atr_mult}× ATR(14) below reference support"
        else:
            stop_loss = round(max(0.01, entry_low * fallback_stop), 2)
            stop_basis = "2.0% buffer below reference support"

    min_gap = float(REFERENCE_LEVEL_PARAMS["min_overhead_gap_pct"])
    dedup_gap = float(REFERENCE_LEVEL_PARAMS["dedup_gap_pct"])
    candidates: List[Tuple[float, str]] = []
    if _is_valid_number(bb_upper) and float(bb_upper) > cmp * min_gap:
        candidates.append((round(float(bb_upper), 2), "20-Day Upper Bollinger Band"))
    if bear_ob and _is_valid_number(bear_ob.get("low")) and float(bear_ob["low"]) > cmp * min_gap:
        candidates.append((round(float(bear_ob["low"]), 2), "Observed Bearish Order Block"))
    if bear_fvg and _is_valid_number(bear_fvg.get("low")) and float(bear_fvg["low"]) > cmp * min_gap:
        candidates.append((round(float(bear_fvg["low"]), 2), "Observed Bearish FVG"))
    if _is_valid_number(high_52w) and float(high_52w) > cmp * min_gap:
        candidates.append((round(float(high_52w), 2), "52-Week High Resistance"))

    candidates.sort(key=lambda item: item[0])

    deduped: List[Tuple[float, str]] = []
    for price, basis in candidates:
        if not deduped or (price - deduped[-1][0]) / deduped[-1][0] >= dedup_gap:
            deduped.append((price, basis))

    if len(deduped) < 2 and atr_14 is not None and atr_14 > 0:
        for mult in REFERENCE_LEVEL_PARAMS["atr_target_mults"]:  # type: ignore[attr-defined]
            proj = round(cmp + float(mult) * atr_14, 2)
            if not deduped or (proj > deduped[-1][0] * min_gap):
                deduped.append((proj, f"{float(mult):.1f}× ATR(14) Volatility Projection"))
            if len(deduped) >= 2:
                break

    target_1, target_1_basis = deduped[0] if len(deduped) >= 1 else (None, None)
    target_2, target_2_basis = deduped[1] if len(deduped) >= 2 else (None, None)

    risk_per_share: Optional[float] = None
    target_1_rr: Optional[float] = None
    target_2_rr: Optional[float] = None
    risk_reward_ratio: Optional[float] = None
    risk_reward: Optional[str] = None

    if stop_loss is not None and stop_loss < cmp:
        risk_per_share = round(cmp - stop_loss, 2)
        if risk_per_share > 0:
            if target_1 is not None and target_1 > cmp:
                target_1_rr = round((target_1 - cmp) / risk_per_share, 2)
            if target_2 is not None and target_2 > cmp:
                target_2_rr = round((target_2 - cmp) / risk_per_share, 2)

            primary_rr = target_2_rr if target_2_rr is not None else target_1_rr
            if primary_rr is not None:
                risk_reward_ratio = primary_rr
                risk_reward = f"1 : {primary_rr:.2f}"

    return {
        "entry_low": entry_low,
        "entry_high": entry_high,
        "entry_range": None,
        "support_basis": support_basis,
        "stop_loss": stop_loss,
        "stop_basis": stop_basis,
        "target_1": target_1,
        "target_1_basis": target_1_basis,
        "target_1_rr": target_1_rr,
        "target_2": target_2,
        "target_2_basis": target_2_basis,
        "target_2_rr": target_2_rr,
        "risk_per_share": risk_per_share,
        "risk_reward_ratio": risk_reward_ratio,
        "risk_reward": risk_reward,
    }


def _weighted_pillar_score(
    factor_scores: Dict[str, Optional[float]],
    factor_weights: Dict[str, float],
) -> Tuple[Optional[float], float]:
    total_w = sum(factor_weights.values())
    avail_w = 0.0
    weighted_sum = 0.0

    for name, weight in factor_weights.items():
        val = factor_scores.get(name)
        if val is not None:
            avail_w += weight
            weighted_sum += val * weight

    if avail_w <= 0:
        return None, 0.0

    score = round(weighted_sum / avail_w, 1)
    coverage = avail_w / total_w if total_w > 0 else 0.0
    return score, coverage


def compute_quant_scores(
    cmp: Optional[float],
    ema50: Optional[float],
    ema200: Optional[float],
    rsi: Optional[float],
    macd_hist: Optional[float] = None,
    pe: Optional[float] = None,
    roe: Optional[float] = None,
    roce: Optional[float] = None,
    debt_to_equity: Optional[float] = None,
    promoter_pledge: Optional[float] = None,
    pcr: Optional[float] = None,
    delivery_pct: Optional[float] = None,
    risk_reward_ratio: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Compute setup score and confidence indicator from backend config thresholds.
    """
    missing_factors: List[str] = []

    # 1. Technical Factors
    tech_factors: Dict[str, Optional[float]] = {
        "ema200": None,
        "ema50": None,
        "rsi": None,
        "macd": None,
    }
    if _is_valid_number(cmp) and _is_valid_number(ema200):
        t = FACTOR_THRESHOLDS["ema200"]
        tech_factors["ema200"] = t["above"] if float(cmp) >= float(ema200) else t["below"]
    else:
        missing_factors.append("ema200")

    if _is_valid_number(cmp) and _is_valid_number(ema50):
        t = FACTOR_THRESHOLDS["ema50"]
        tech_factors["ema50"] = t["above"] if float(cmp) >= float(ema50) else t["below"]
    else:
        missing_factors.append("ema50")

    if _is_valid_number(rsi):
        r = float(rsi)
        t = FACTOR_THRESHOLDS["rsi"]
        if r < t["oversold_cutoff"]:
            tech_factors["rsi"] = t["oversold_score"]
        elif r <= t["neutral_high_cutoff"]:
            tech_factors["rsi"] = t["neutral_score"]
        elif r <= t["elevated_cutoff"]:
            tech_factors["rsi"] = t["elevated_score"]
        else:
            tech_factors["rsi"] = t["overbought_score"]
    else:
        missing_factors.append("rsi")

    if _is_valid_number(macd_hist):
        t = FACTOR_THRESHOLDS["macd"]
        tech_factors["macd"] = t["bullish"] if float(macd_hist) > 0 else t["bearish"]
    else:
        missing_factors.append("macd")

    tech_score, tech_cov = _weighted_pillar_score(tech_factors, TECHNICAL_FACTOR_WEIGHTS)

    # 2. Fundamental Factors
    fund_factors: Dict[str, Optional[float]] = {
        "roe": None,
        "roce_pct": None,
        "debt_to_equity": None,
        "pe": None,
        "promoter_pledge": None,
    }
    if _is_valid_number(roe):
        roe_v = float(roe)
        t = FACTOR_THRESHOLDS["roe"]
        if roe_v >= t["high_cutoff"]:
            fund_factors["roe"] = t["high_score"]
        elif roe_v >= t["mid_cutoff"]:
            fund_factors["roe"] = t["mid_score"]
        elif roe_v >= t["low_cutoff"]:
            fund_factors["roe"] = t["low_score"]
        else:
            fund_factors["roe"] = t["weak_score"]
    else:
        missing_factors.append("roe")

    if _is_valid_number(roce):
        roce_v = float(roce)
        t = FACTOR_THRESHOLDS["roce_pct"]
        if roce_v >= t["high_cutoff"]:
            fund_factors["roce_pct"] = t["high_score"]
        elif roce_v >= t["mid_cutoff"]:
            fund_factors["roce_pct"] = t["mid_score"]
        elif roce_v >= t["low_cutoff"]:
            fund_factors["roce_pct"] = t["low_score"]
        else:
            fund_factors["roce_pct"] = t["weak_score"]
    else:
        missing_factors.append("roce_pct")

    if _is_valid_number(debt_to_equity):
        de_v = float(debt_to_equity)
        t = FACTOR_THRESHOLDS["debt_to_equity"]
        if de_v < t["low_cutoff"]:
            fund_factors["debt_to_equity"] = t["low_score"]
        elif de_v <= t["mid_cutoff"]:
            fund_factors["debt_to_equity"] = t["mid_score"]
        elif de_v <= t["high_cutoff"]:
            fund_factors["debt_to_equity"] = t["high_score"]
        else:
            fund_factors["debt_to_equity"] = t["excessive_score"]
    else:
        missing_factors.append("debt_to_equity")

    if _is_valid_number(pe):
        pe_v = float(pe)
        t = FACTOR_THRESHOLDS["pe"]
        if 0 < pe_v <= t["reasonable_cutoff"]:
            fund_factors["pe"] = t["reasonable_score"]
        elif t["reasonable_cutoff"] < pe_v <= t["moderate_cutoff"]:
            fund_factors["pe"] = t["moderate_score"]
        elif t["moderate_cutoff"] < pe_v <= t["rich_cutoff"]:
            fund_factors["pe"] = t["rich_score"]
        else:
            fund_factors["pe"] = t["extreme_score"]
    else:
        missing_factors.append("pe_ratio")

    if _is_valid_number(promoter_pledge):
        pledge_v = float(promoter_pledge)
        t = FACTOR_THRESHOLDS["promoter_pledge"]
        if pledge_v == 0.0:
            fund_factors["promoter_pledge"] = t["clean_score"]
        elif pledge_v <= t["low_cutoff"]:
            fund_factors["promoter_pledge"] = t["low_score"]
        elif pledge_v <= t["mid_cutoff"]:
            fund_factors["promoter_pledge"] = t["mid_score"]
        else:
            fund_factors["promoter_pledge"] = t["high_score"]
    else:
        missing_factors.append("promoter_pledge")

    fund_score, fund_cov = _weighted_pillar_score(fund_factors, FUNDAMENTAL_FACTOR_WEIGHTS)

    # 3. Sentiment & Flows
    sent_factors: Dict[str, Optional[float]] = {
        "pcr": None,
        "delivery_pct": None,
    }
    if _is_valid_number(pcr):
        pcr_v = float(pcr)
        t = FACTOR_THRESHOLDS["pcr"]
        if t["balanced_low"] <= pcr_v <= t["balanced_high"]:
            sent_factors["pcr"] = t["balanced_score"]
        elif pcr_v < t["contrarian_cutoff"]:
            sent_factors["pcr"] = t["contrarian_score"]
        else:
            sent_factors["pcr"] = t["default_score"]
    else:
        missing_factors.append("pcr")

    if _is_valid_number(delivery_pct):
        del_v = float(delivery_pct)
        t = FACTOR_THRESHOLDS["delivery_pct"]
        if del_v >= t["high_cutoff"]:
            sent_factors["delivery_pct"] = t["high_score"]
        elif del_v >= t["mid_cutoff"]:
            sent_factors["delivery_pct"] = t["mid_score"]
        else:
            sent_factors["delivery_pct"] = t["low_score"]
    else:
        missing_factors.append("delivery_pct")

    sent_score, sent_cov = _weighted_pillar_score(sent_factors, SENTIMENT_FACTOR_WEIGHTS)

    # 4. Risk / Reward Asymmetry
    rr_factors: Dict[str, Optional[float]] = {"risk_reward_ratio": None}
    if _is_valid_number(risk_reward_ratio) and float(risk_reward_ratio) > 0:
        rr_v = float(risk_reward_ratio)
        t = FACTOR_THRESHOLDS["risk_reward"]
        if rr_v >= t["tier1_cutoff"]:
            rr_factors["risk_reward_ratio"] = t["tier1_score"]
        elif rr_v >= t["tier2_cutoff"]:
            rr_factors["risk_reward_ratio"] = t["tier2_score"]
        elif rr_v >= t["tier3_cutoff"]:
            rr_factors["risk_reward_ratio"] = t["tier3_score"]
        elif rr_v >= t["tier4_cutoff"]:
            rr_factors["risk_reward_ratio"] = t["tier4_score"]
        else:
            rr_factors["risk_reward_ratio"] = t["poor_score"]
    else:
        missing_factors.append("risk_reward_ratio")

    risk_score, risk_cov = _weighted_pillar_score(rr_factors, RISK_REWARD_FACTOR_WEIGHTS)

    pillar_scores = {
        "technical": tech_score,
        "fundamental": fund_score,
        "sentiment": sent_score,
        "risk_reward": risk_score,
    }
    pillar_coverages = {
        "technical": tech_cov,
        "fundamental": fund_cov,
        "sentiment": sent_cov,
        "risk_reward": risk_cov,
    }

    avail_weight = sum(
        PILLAR_WEIGHTS[p] for p, score in pillar_scores.items() if score is not None
    )

    if avail_weight > 0:
        overall: Optional[int] = round(
            sum(
                score * PILLAR_WEIGHTS[p]
                for p, score in pillar_scores.items()
                if score is not None
            )
            / avail_weight
        )
        effective_weights = {
            p: round(PILLAR_WEIGHTS[p] / avail_weight, 4) if pillar_scores[p] is not None else 0.0
            for p in PILLAR_WEIGHTS
        }
    else:
        overall = None
        effective_weights = {p: 0.0 for p in PILLAR_WEIGHTS}

    confidence_pct = round(
        sum(PILLAR_WEIGHTS[p] * pillar_coverages[p] for p in PILLAR_WEIGHTS) * 100
    )
    if confidence_pct >= CONFIDENCE_THRESHOLDS["high"]:
        confidence_label = "HIGH"
    elif confidence_pct >= CONFIDENCE_THRESHOLDS["moderate"]:
        confidence_label = "MODERATE"
    else:
        confidence_label = "LOW"

    all_factor_values = (
        list(tech_factors.values())
        + list(fund_factors.values())
        + list(sent_factors.values())
        + list(rr_factors.values())
    )
    factors_total = len(all_factor_values)
    factors_available = sum(1 for v in all_factor_values if v is not None)

    cls_t = SETUP_CLASSIFICATION_THRESHOLDS
    if overall is None:
        setup_label = "DATA UNAVAILABLE"
    elif overall >= cls_t["favorable"]:
        setup_label = "FAVORABLE ALIGNMENT"
    elif overall >= cls_t["constructive"]:
        setup_label = "MODERATELY CONSTRUCTIVE"
    elif overall >= cls_t["neutral"]:
        setup_label = "NEUTRAL / MIXED"
    elif overall >= cls_t["cautious"]:
        setup_label = "CAUTIOUS / WEAK"
    else:
        setup_label = "UNFAVORABLE ALIGNMENT"

    # Factor-level explainability: exact contribution relative to neutral 50.0
    factor_defs = [
        ("ema200", "200-Day EMA Trend", "technical", ema200, tech_factors["ema200"], TECHNICAL_FACTOR_WEIGHTS["ema200"]),
        ("ema50", "50-Day EMA Trend", "technical", ema50, tech_factors["ema50"], TECHNICAL_FACTOR_WEIGHTS["ema50"]),
        ("rsi", "RSI (14-Period)", "technical", rsi, tech_factors["rsi"], TECHNICAL_FACTOR_WEIGHTS["rsi"]),
        ("macd", "MACD Histogram", "technical", macd_hist, tech_factors["macd"], TECHNICAL_FACTOR_WEIGHTS["macd"]),
        ("roe", "Return on Equity (ROE %)", "fundamental", roe, fund_factors["roe"], FUNDAMENTAL_FACTOR_WEIGHTS["roe"]),
        ("roce_pct", "Return on Capital Employed (ROCE %)", "fundamental", roce, fund_factors["roce_pct"], FUNDAMENTAL_FACTOR_WEIGHTS["roce_pct"]),
        ("debt_to_equity", "Debt / Equity", "fundamental", debt_to_equity, fund_factors["debt_to_equity"], FUNDAMENTAL_FACTOR_WEIGHTS["debt_to_equity"]),
        ("pe_ratio", "Trailing P/E Ratio", "fundamental", pe, fund_factors["pe"], FUNDAMENTAL_FACTOR_WEIGHTS["pe"]),
        ("promoter_pledge", "Promoter Pledge %", "fundamental", promoter_pledge, fund_factors["promoter_pledge"], FUNDAMENTAL_FACTOR_WEIGHTS["promoter_pledge"]),
        ("pcr", "Put-Call Ratio (PCR)", "sentiment", pcr, sent_factors["pcr"], SENTIMENT_FACTOR_WEIGHTS["pcr"]),
        ("delivery_pct", "NSE Delivery %", "sentiment", delivery_pct, sent_factors["delivery_pct"], SENTIMENT_FACTOR_WEIGHTS["delivery_pct"]),
        ("risk_reward_ratio", "Reference Risk:Reward", "risk_reward", risk_reward_ratio, rr_factors["risk_reward_ratio"], RISK_REWARD_FACTOR_WEIGHTS["risk_reward_ratio"]),
    ]

    pillar_avail_factor_weights = {
        "technical": sum(TECHNICAL_FACTOR_WEIGHTS[k] for k, v in tech_factors.items() if v is not None),
        "fundamental": sum(FUNDAMENTAL_FACTOR_WEIGHTS[k] for k, v in fund_factors.items() if v is not None),
        "sentiment": sum(SENTIMENT_FACTOR_WEIGHTS[k] for k, v in sent_factors.items() if v is not None),
        "risk_reward": sum(RISK_REWARD_FACTOR_WEIGHTS[k] for k, v in rr_factors.items() if v is not None),
    }

    factor_breakdown: List[Dict[str, Any]] = []
    for key, label, pillar, raw_val, f_score, f_wt in factor_defs:
        p_eff_wt = effective_weights.get(pillar, 0.0)
        p_avail_sum = pillar_avail_factor_weights.get(pillar, 0.0)
        if f_score is not None and p_eff_wt > 0 and p_avail_sum > 0:
            eff_comp_wt = round(p_eff_wt * (f_wt / p_avail_sum), 4)
            delta = round((f_score - 50.0) * eff_comp_wt, 2)
            impact = "raised" if f_score > 50.0 else ("lowered" if f_score < 50.0 else "neutral")
        else:
            eff_comp_wt = 0.0
            delta = 0.0
            impact = "excluded"

        factor_breakdown.append(
            {
                "key": key,
                "label": label,
                "pillar": pillar,
                "raw_value": round(float(raw_val), 2) if _is_valid_number(raw_val) else None,
                "factor_score": f_score,
                "effective_weight": eff_comp_wt,
                "weighted_delta": delta,
                "impact": impact,
            }
        )

    raised_by = sorted(
        [f for f in factor_breakdown if f["impact"] == "raised"],
        key=lambda x: -x["weighted_delta"],
    )
    lowered_by = sorted(
        [f for f in factor_breakdown if f["impact"] == "lowered"],
        key=lambda x: x["weighted_delta"],
    )

    return {
        "technical": tech_score,
        "fundamental": fund_score,
        "sentiment": sent_score,
        "risk_reward": risk_score,
        "overall": overall,
        "setup_label": setup_label,
        "nominal_weights": PILLAR_WEIGHTS,
        "effective_weights": effective_weights,
        "factor_breakdown": factor_breakdown,
        "explainability": {
            "baseline_neutral": 50.0,
            "raised_by": raised_by,
            "lowered_by": lowered_by,
            "excluded": [f["key"] for f in factor_breakdown if f["impact"] == "excluded"],
        },
        "confidence": {
            "score_pct": confidence_pct,
            "label": confidence_label,
            "factors_available": factors_available,
            "factors_total": factors_total,
            "missing_factors": missing_factors,
        },
    }
