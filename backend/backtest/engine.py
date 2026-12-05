"""
Causal, Look-Ahead-Free Nifty 500 Portfolio Backtester.

Evaluates the causal Technical Setup Score at bar `t` close and executes orders
at bar `t + 1` open with explicit brokerage/STT transaction costs and slippage.
Benchmarks daily mark-to-market equity against Nifty 50 (^NSEI) buy-and-hold.
"""
from dataclasses import dataclass
import logging
import math
from typing import Any, Callable, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
import yfinance as yf

from backend.backtest.universe import load_nifty500_yf_symbols
from backend.infra.cache import CacheBackend, TTLCache, utc_now_iso
from backend.quant_engine import (
    calculate_atr_series,
    calculate_ema,
    calculate_macd,
    calculate_rsi,
)
from backend.scoring_config import (
    BACKTEST_DEFAULTS,
    FACTOR_THRESHOLDS,
    INDICATOR_PARAMS,
    TECHNICAL_FACTOR_WEIGHTS,
)

logger = logging.getLogger(__name__)

BACKTEST_LIMITATIONS: List[str] = [
    "Survivorship bias: simulation uses the current Nifty 500 constituent list; stocks delisted or removed during the 3-5 year window are absent.",
    "Causal technical signals only: Yahoo Finance does not provide historical point-in-time fundamentals, promoter pledge, PCR, or delivery %, so those factors are excluded from historical backtesting to prevent look-ahead bias.",
    "Execution assumptions: orders generated at day t close execute at day t+1 open with modeled flat slippage and transaction costs; intraday liquidity impact and circuit limits are not modeled.",
    "Educational research only: historical simulated hit rate, Sharpe ratio, and drawdown do not predict or guarantee future performance.",
]


@dataclass
class OpenPosition:
    symbol: str
    shares: int
    entry_date: str
    entry_price: float
    entry_cost_total: float
    stop_price: float
    bars_held: int = 0


def compute_causal_technical_score_series(df: pd.DataFrame) -> Tuple[pd.Series, pd.Series]:
    """
    Compute causal per-bar technical score (0..100) and ATR(14) series.
    Value at index `t` depends strictly on bars <= `t`. First 200 bars are NaN
    so EMA(200) is fully warmed up before any trade signal can fire.
    """
    closes = df["Close"].astype(float)
    n = len(df)
    ema_short = int(INDICATOR_PARAMS["ema_short"])
    ema_long = int(INDICATOR_PARAMS["ema_long"])
    rsi_period = int(INDICATOR_PARAMS["rsi_period"])
    macd_slow = int(INDICATOR_PARAMS["macd_slow"])
    macd_signal = int(INDICATOR_PARAMS["macd_signal"])

    ema50 = calculate_ema(closes, ema_short)
    ema200 = calculate_ema(closes, ema_long)
    rsi = calculate_rsi(closes, rsi_period)
    _, _, macd_hist = calculate_macd(
        closes,
        fast=int(INDICATOR_PARAMS["macd_fast"]),
        slow=macd_slow,
        signal=macd_signal,
    )
    atr_series = calculate_atr_series(df, int(INDICATOR_PARAMS["atr_period"]))

    t_e200 = FACTOR_THRESHOLDS["ema200"]
    t_e50 = FACTOR_THRESHOLDS["ema50"]
    t_rsi = FACTOR_THRESHOLDS["rsi"]
    t_macd = FACTOR_THRESHOLDS["macd"]

    w_e200 = TECHNICAL_FACTOR_WEIGHTS["ema200"]
    w_e50 = TECHNICAL_FACTOR_WEIGHTS["ema50"]
    w_rsi = TECHNICAL_FACTOR_WEIGHTS["rsi"]
    w_macd = TECHNICAL_FACTOR_WEIGHTS["macd"]
    total_w = w_e200 + w_e50 + w_rsi + w_macd

    c_arr = closes.to_numpy(dtype=float)
    e50_arr = ema50.to_numpy(dtype=float)
    e200_arr = ema200.to_numpy(dtype=float)
    rsi_arr = rsi.to_numpy(dtype=float)
    hist_arr = macd_hist.to_numpy(dtype=float)

    scores = np.full(n, np.nan, dtype=float)
    warmup = max(ema_long - 1, macd_slow + macd_signal - 1, rsi_period)

    for i in range(warmup, n):
        c = c_arr[i]
        r = rsi_arr[i]
        h = hist_arr[i]
        if not (math.isfinite(c) and math.isfinite(e200_arr[i]) and math.isfinite(e50_arr[i]) and math.isfinite(r) and math.isfinite(h)):
            continue

        s_e200 = t_e200["above"] if c >= e200_arr[i] else t_e200["below"]
        s_e50 = t_e50["above"] if c >= e50_arr[i] else t_e50["below"]
        if r < t_rsi["oversold_cutoff"]:
            s_rsi = t_rsi["oversold_score"]
        elif r <= t_rsi["neutral_high_cutoff"]:
            s_rsi = t_rsi["neutral_score"]
        elif r <= t_rsi["elevated_cutoff"]:
            s_rsi = t_rsi["elevated_score"]
        else:
            s_rsi = t_rsi["overbought_score"]
        s_macd = t_macd["bullish"] if h > 0 else t_macd["bearish"]

        scores[i] = (s_e200 * w_e200 + s_e50 * w_e50 + s_rsi * w_rsi + s_macd * w_macd) / total_w

    return pd.Series(scores, index=df.index, dtype=float), atr_series


def _compute_curve_metrics(equity_series: List[float], trading_days_per_year: int = 252) -> Dict[str, Optional[float]]:
    if len(equity_series) < 2 or equity_series[0] <= 0:
        return {
            "total_return_pct": None,
            "cagr_pct": None,
            "max_drawdown_pct": None,
            "sharpe_ratio": None,
        }

    arr = np.array(equity_series, dtype=float)
    total_return_pct = round(((arr[-1] / arr[0]) - 1.0) * 100.0, 2)

    years = max(1e-6, len(arr) / float(trading_days_per_year))
    cagr_pct = round((((arr[-1] / arr[0]) ** (1.0 / years)) - 1.0) * 100.0, 2)

    running_max = np.maximum.accumulate(arr)
    drawdowns = (arr - running_max) / running_max
    max_drawdown_pct = round(abs(float(np.min(drawdowns))) * 100.0, 2)

    daily_ret = np.diff(arr) / arr[:-1]
    sharpe_ratio: Optional[float] = None
    if len(daily_ret) > 1:
        std_ret = float(np.std(daily_ret, ddof=1))
        if std_ret > 1e-12:
            sharpe_ratio = round(
                (float(np.mean(daily_ret)) / std_ret) * math.sqrt(trading_days_per_year), 2
            )

    return {
        "total_return_pct": total_return_pct,
        "cagr_pct": cagr_pct,
        "max_drawdown_pct": max_drawdown_pct,
        "sharpe_ratio": sharpe_ratio,
    }


def _normalize_index_dates(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    idx = pd.to_datetime(out.index, utc=True, errors="coerce")
    out = out[idx.notna()].copy()
    out.index = pd.Index([ts.strftime("%Y-%m-%d") for ts in idx[idx.notna()]])
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out


class Nifty500Backtester:
    """Walk-forward daily portfolio backtester across Nifty 500 vs Nifty 50 benchmark."""

    def __init__(
        self,
        cache: Optional[CacheBackend] = None,
        downloader: Callable[..., pd.DataFrame] = yf.download,
    ):
        self.cache = cache or TTLCache()
        self.downloader = downloader

    def fetch_market_history(
        self, symbols: List[str], years: int = 5
    ) -> Tuple[Dict[str, pd.DataFrame], pd.DataFrame]:
        """Batch-download daily OHLCV for universe symbols and Nifty 50 (^NSEI) benchmark."""
        period = f"{years}y"
        universe_data: Dict[str, pd.DataFrame] = {}

        # Download in chunks of 80 symbols for reliability
        chunk_size = 80
        for start in range(0, len(symbols), chunk_size):
            batch = symbols[start : start + chunk_size]
            cache_key = f"bt:batch:{period}:{hash(tuple(batch))}"
            cached = self.cache.get(cache_key)
            if cached is not None:
                batch_dict, _ = cached
                for sym, split_dict in batch_dict.items():
                    universe_data[sym] = pd.DataFrame(**split_dict)
                continue

            raw = self.downloader(
                tickers=batch,
                period=period,
                interval="1d",
                group_by="ticker",
                threads=True,
                progress=False,
                auto_adjust=True,
            )
            serializable: Dict[str, Any] = {}
            if raw is not None and not raw.empty:
                if len(batch) == 1 and not isinstance(raw.columns, pd.MultiIndex):
                    sym = batch[0]
                    sub = raw[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "Close"])
                    if len(sub) >= 220:
                        norm = _normalize_index_dates(sub)
                        universe_data[sym] = norm
                        serializable[sym] = norm.to_dict(orient="split")
                elif isinstance(raw.columns, pd.MultiIndex):
                    top_levels = set(raw.columns.get_level_values(0))
                    for sym in batch:
                        if sym not in top_levels:
                            continue
                        sub = raw[sym][["Open", "High", "Low", "Close", "Volume"]].dropna(
                            subset=["Open", "Close"]
                        )
                        if len(sub) >= 220:
                            norm = _normalize_index_dates(sub)
                            universe_data[sym] = norm
                            serializable[sym] = norm.to_dict(orient="split")
            if serializable:
                self.cache.set(cache_key, serializable, ttl_seconds=3600)

        bench_sym = str(BACKTEST_DEFAULTS["benchmark_symbol"])
        bench_raw = self.downloader(
            tickers=bench_sym,
            period=period,
            interval="1d",
            progress=False,
            auto_adjust=True,
        )
        if bench_raw is None or bench_raw.empty:
            raise ValueError(f"Benchmark data unavailable for {bench_sym}.")
        if isinstance(bench_raw.columns, pd.MultiIndex):
            bench_raw = bench_raw.xs(bench_sym, axis=1, level=1, drop_level=True) if bench_sym in bench_raw.columns.get_level_values(1) else bench_raw.droplevel(0, axis=1)
        bench_df = _normalize_index_dates(bench_raw[["Close"]].dropna())
        return universe_data, bench_df

    def run_backtest(
        self,
        years: int = int(BACKTEST_DEFAULTS["years"]),
        max_symbols: Optional[int] = None,
        initial_capital: float = float(BACKTEST_DEFAULTS["initial_capital"]),
        max_positions: int = int(BACKTEST_DEFAULTS["max_positions"]),
        entry_score_threshold: float = float(BACKTEST_DEFAULTS["entry_score_threshold"]),
        exit_score_threshold: float = float(BACKTEST_DEFAULTS["exit_score_threshold"]),
        max_holding_days: int = int(BACKTEST_DEFAULTS["max_holding_days"]),
        stop_atr_mult: float = float(BACKTEST_DEFAULTS["stop_atr_mult"]),
        cost_bps: float = float(BACKTEST_DEFAULTS["cost_bps"]),
        slippage_bps: float = float(BACKTEST_DEFAULTS["slippage_bps"]),
        universe_data: Optional[Dict[str, pd.DataFrame]] = None,
        benchmark_df: Optional[pd.DataFrame] = None,
    ) -> Dict[str, Any]:
        """
        Execute look-ahead-free portfolio backtest and return performance metrics + benchmark.
        """
        if not (3 <= years <= 5):
            raise ValueError("Backtest window 'years' must be between 3 and 5.")

        if universe_data is None or benchmark_df is None:
            symbols = load_nifty500_yf_symbols(max_symbols=max_symbols)
            universe_data, benchmark_df = self.fetch_market_history(symbols, years=years)
        else:
            universe_data = {k: _normalize_index_dates(v) for k, v in universe_data.items()}
            benchmark_df = _normalize_index_dates(benchmark_df)

        if not universe_data:
            raise ValueError("No eligible stock histories available for backtesting.")

        # Precompute strictly causal score & ATR series per symbol
        signals_by_sym: Dict[str, Dict[str, Tuple[float, float, float, float, float]]] = {}
        first_valid_dates: List[str] = []

        for sym, df in universe_data.items():
            if len(df) < 210:
                continue
            score_s, atr_s = compute_causal_technical_score_series(df)
            valid_idx = score_s.dropna().index
            if len(valid_idx) == 0:
                continue
            first_valid_dates.append(str(valid_idx[0]))

            sym_map: Dict[str, Tuple[float, float, float, float, float]] = {}
            opens = df["Open"].to_numpy(dtype=float)
            closes = df["Close"].to_numpy(dtype=float)
            scores = score_s.to_numpy(dtype=float)
            atrs = atr_s.to_numpy(dtype=float)
            dates = df.index.tolist()

            for i, d_str in enumerate(dates):
                sc = scores[i] if math.isfinite(scores[i]) else float("nan")
                at = atrs[i] if math.isfinite(atrs[i]) else float("nan")
                sym_map[str(d_str)] = (opens[i], closes[i], sc, at, float(i))
            signals_by_sym[sym] = sym_map

        if not signals_by_sym or not first_valid_dates:
            raise ValueError("Insufficient warmed-up history (>= 210 bars) across universe symbols.")

        active_start = min(first_valid_dates)
        calendar = [str(d) for d in benchmark_df.index if str(d) >= active_start]
        if len(calendar) < 30:
            raise ValueError("Insufficient aligned trading days after indicator warm-up.")

        cost_rate = cost_bps / 10_000.0
        slip_rate = slippage_bps / 10_000.0

        cash = float(initial_capital)
        open_positions: Dict[str, OpenPosition] = {}
        pending_entries: List[Tuple[str, float]] = []  # (symbol, signal_atr)
        pending_exits: List[str] = []
        closed_trades: List[Dict[str, Any]] = []
        equity_dates: List[str] = []
        strategy_curve: List[float] = []

        for day_idx, date_str in enumerate(calendar):
            # 1. Execute queued exits from t-1 at today's Open (minus slippage & costs)
            for sym in pending_exits:
                pos = open_positions.get(sym)
                bar = signals_by_sym.get(sym, {}).get(date_str)
                if pos is None or bar is None:
                    continue
                open_p = bar[0]
                if not math.isfinite(open_p) or open_p <= 0:
                    continue
                fill_price = open_p * (1.0 - slip_rate)
                gross = pos.shares * fill_price
                exit_fee = gross * cost_rate
                net_proceeds = gross - exit_fee
                cash += net_proceeds
                trade_ret_pct = ((net_proceeds - pos.entry_cost_total) / pos.entry_cost_total) * 100.0
                closed_trades.append(
                    {
                        "symbol": sym,
                        "entry_date": pos.entry_date,
                        "exit_date": date_str,
                        "shares": pos.shares,
                        "entry_price": round(pos.entry_price, 2),
                        "exit_price": round(fill_price, 2),
                        "net_return_pct": round(trade_ret_pct, 2),
                    }
                )
                del open_positions[sym]
            pending_exits = []

            # Compute equity prior to new entries using latest known close/entry
            approx_equity = cash + sum(
                pos.shares
                * (
                    signals_by_sym[sym][date_str][1]
                    if date_str in signals_by_sym[sym]
                    else pos.entry_price
                )
                for sym, pos in open_positions.items()
            )

            # 2. Execute queued entries from t-1 at today's Open (plus slippage & costs)
            for sym, sig_atr in pending_entries:
                if len(open_positions) >= max_positions:
                    break
                if sym in open_positions:
                    continue
                bar = signals_by_sym.get(sym, {}).get(date_str)
                if bar is None:
                    continue
                open_p = bar[0]
                if not math.isfinite(open_p) or open_p <= 0:
                    continue
                fill_price = open_p * (1.0 + slip_rate)
                slot_budget = min(cash, approx_equity / float(max_positions))
                shares = int(slot_budget // (fill_price * (1.0 + cost_rate)))
                if shares <= 0:
                    continue
                gross_cost = shares * fill_price
                entry_fee = gross_cost * cost_rate
                total_outlay = gross_cost + entry_fee
                if total_outlay > cash:
                    continue
                cash -= total_outlay
                stop_price = max(0.01, fill_price - stop_atr_mult * sig_atr) if math.isfinite(sig_atr) else fill_price * 0.95
                open_positions[sym] = OpenPosition(
                    symbol=sym,
                    shares=shares,
                    entry_date=date_str,
                    entry_price=fill_price,
                    entry_cost_total=total_outlay,
                    stop_price=stop_price,
                    bars_held=0,
                )
            pending_entries = []

            # 3. Mark-to-market at Close[t]
            mtm_value = cash
            for sym, pos in open_positions.items():
                bar = signals_by_sym[sym].get(date_str)
                close_p = bar[1] if (bar is not None and math.isfinite(bar[1])) else pos.entry_price
                mtm_value += pos.shares * close_p
                pos.bars_held += 1

            equity_dates.append(date_str)
            strategy_curve.append(round(mtm_value, 2))

            # 4. Evaluate signals on Close[t] for execution at t+1 Open (skip on final day)
            if day_idx == len(calendar) - 1:
                continue

            for sym, pos in open_positions.items():
                bar = signals_by_sym[sym].get(date_str)
                if bar is None:
                    continue
                _, close_p, score_t, _, _ = bar
                if (
                    pos.bars_held >= max_holding_days
                    or close_p <= pos.stop_price
                    or (math.isfinite(score_t) and score_t < exit_score_threshold)
                ):
                    pending_exits.append(sym)

            if len(open_positions) < max_positions:
                candidates: List[Tuple[float, str, float]] = []
                for sym, sym_map in signals_by_sym.items():
                    if sym in open_positions:
                        continue
                    bar = sym_map.get(date_str)
                    if bar is None:
                        continue
                    _, _, score_t, atr_t, _ = bar
                    if math.isfinite(score_t) and score_t >= entry_score_threshold:
                        candidates.append((score_t, sym, atr_t))
                candidates.sort(key=lambda item: (-item[0], item[1]))
                for _, sym, atr_t in candidates[: max_positions * 2]:
                    pending_entries.append((sym, atr_t))

        # Force-close remaining open positions on final calendar close for complete trade accounting
        final_date = calendar[-1]
        for sym, pos in list(open_positions.items()):
            bar = signals_by_sym[sym].get(final_date)
            close_p = bar[1] if (bar is not None and math.isfinite(bar[1])) else pos.entry_price
            fill_price = close_p * (1.0 - slip_rate)
            gross = pos.shares * fill_price
            net_proceeds = gross - gross * cost_rate
            trade_ret_pct = ((net_proceeds - pos.entry_cost_total) / pos.entry_cost_total) * 100.0
            closed_trades.append(
                {
                    "symbol": sym,
                    "entry_date": pos.entry_date,
                    "exit_date": final_date,
                    "shares": pos.shares,
                    "entry_price": round(pos.entry_price, 2),
                    "exit_price": round(fill_price, 2),
                    "net_return_pct": round(trade_ret_pct, 2),
                }
            )

        # Benchmark (^NSEI) buy-and-hold aligned on exact equity_dates
        bench_closes = [float(benchmark_df.loc[d, "Close"]) for d in equity_dates]
        bench_base = bench_closes[0]
        benchmark_curve = [round(initial_capital * (p / bench_base), 2) for p in bench_closes]

        strat_metrics = _compute_curve_metrics(strategy_curve)
        bench_metrics = _compute_curve_metrics(benchmark_curve)

        num_trades = len(closed_trades)
        if num_trades > 0:
            wins = sum(1 for t in closed_trades if t["net_return_pct"] > 0)
            hit_rate_pct = round((wins / num_trades) * 100.0, 2)
            avg_return_pct = round(
                sum(t["net_return_pct"] for t in closed_trades) / num_trades, 2
            )
        else:
            hit_rate_pct = None
            avg_return_pct = None

        excess_return_pct = (
            round(strat_metrics["total_return_pct"] - bench_metrics["total_return_pct"], 2)
            if (strat_metrics["total_return_pct"] is not None and bench_metrics["total_return_pct"] is not None)
            else None
        )

        # Downsample equity curve to at most ~120 points for lightweight API/UI rendering
        step = max(1, len(equity_dates) // 120)
        sampled_indices = list(range(0, len(equity_dates), step))
        if sampled_indices[-1] != len(equity_dates) - 1:
            sampled_indices.append(len(equity_dates) - 1)
        equity_curve = [
            {
                "date": equity_dates[idx],
                "strategy_equity": strategy_curve[idx],
                "benchmark_equity": benchmark_curve[idx],
            }
            for idx in sampled_indices
        ]

        return {
            "universe": "Nifty 500",
            "symbols_evaluated": len(signals_by_sym),
            "period_years": years,
            "start_date": equity_dates[0],
            "end_date": equity_dates[-1],
            "trading_days": len(equity_dates),
            "generated_at": utc_now_iso(),
            "parameters": {
                "initial_capital": initial_capital,
                "max_positions": max_positions,
                "entry_score_threshold": entry_score_threshold,
                "exit_score_threshold": exit_score_threshold,
                "max_holding_days": max_holding_days,
                "stop_atr_mult": stop_atr_mult,
                "cost_bps_per_side": cost_bps,
                "slippage_bps_per_side": slippage_bps,
            },
            "metrics": {
                "number_of_trades": num_trades,
                "hit_rate_pct": hit_rate_pct,
                "avg_return_pct": avg_return_pct,
                "total_return_pct": strat_metrics["total_return_pct"],
                "cagr_pct": strat_metrics["cagr_pct"],
                "max_drawdown_pct": strat_metrics["max_drawdown_pct"],
                "sharpe_ratio": strat_metrics["sharpe_ratio"],
                "final_equity": strategy_curve[-1],
            },
            "benchmark": {
                "symbol": str(BACKTEST_DEFAULTS["benchmark_symbol"]),
                "name": "Nifty 50 Buy & Hold",
                "total_return_pct": bench_metrics["total_return_pct"],
                "cagr_pct": bench_metrics["cagr_pct"],
                "max_drawdown_pct": bench_metrics["max_drawdown_pct"],
                "sharpe_ratio": bench_metrics["sharpe_ratio"],
                "final_equity": benchmark_curve[-1],
                "excess_return_pct": excess_return_pct,
            },
            "equity_curve": equity_curve,
            "sample_trades": closed_trades[:20],
            "limitations": BACKTEST_LIMITATIONS,
        }
