import React, { useState } from 'react';
import { Play } from 'lucide-react';
import { ErrorPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function BacktestPanel({ backtest, statusLabel, loading, error, onRun }) {
  const [years, setYears] = useState(5);
  const [maxSymbols, setMaxSymbols] = useState('');

  const handleRun = () => {
    onRun?.({
      years: Number(years),
      maxSymbols: maxSymbols ? Number(maxSymbols) : null,
    });
  };

  const m = backtest?.metrics || {};
  const b = backtest?.benchmark || {};
  const p = backtest?.parameters || {};

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
      <div className="glass-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-white">
            Nifty 500 Causal Strategy Backtest (vs Nifty 50)
          </h3>
          <span className="rounded-full border border-sky-500/30 bg-sky-500/15 px-2.5 py-0.5 text-[10px] font-bold text-sky-300">
            {statusLabel}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <label htmlFor="bt-years" className="sr-only">Backtest Horizon</label>
          <select
            id="bt-years"
            value={years}
            onChange={(e) => setYears(Number(e.target.value))}
            className="rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-400"
          >
            <option value={5}>5 Years</option>
            <option value={4}>4 Years</option>
            <option value={3}>3 Years</option>
          </select>

          <label htmlFor="bt-universe" className="sr-only">Universe Size</label>
          <select
            id="bt-universe"
            value={maxSymbols}
            onChange={(e) => setMaxSymbols(e.target.value)}
            className="rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-400"
          >
            <option value="">Full Nifty 500</option>
            <option value="100">Top 100 Nifty 500</option>
            <option value="50">Top 50 Nifty 500</option>
          </select>

          <button
            type="button"
            disabled={loading}
            onClick={handleRun}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-amber-400 to-emerald-400 px-4 py-2 text-xs font-extrabold text-slate-950 hover:brightness-105 disabled:opacity-60 focus:outline-none focus:ring-2 focus:ring-emerald-300 transition cursor-pointer"
          >
            <Play className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{loading ? 'Running Backtest...' : 'Run Backtest'}</span>
          </button>
        </div>

        {error && <ErrorPanel message={error} onRetry={handleRun} />}

        {loading && !backtest ? (
          <LoadingPanel message="Running look-ahead-free Nifty 500 simulation..." />
        ) : backtest ? (
          <ul className="space-y-2 text-xs text-slate-300">
            <li>
              <strong className="text-white">Universe &amp; Window:</strong> {backtest.universe} ({backtest.symbols_evaluated} symbols) · {backtest.start_date} → {backtest.end_date} ({backtest.period_years}y)
            </li>
            <li>
              <strong className="text-white">Number of Closed Trades:</strong> {m.number_of_trades ?? 0}
            </li>
            <li>
              <strong className="text-white">Hit Rate (Realized Backtest):</strong>{' '}
              {m.hit_rate_pct !== null && m.hit_rate_pct !== undefined ? `${m.hit_rate_pct}%` : <UnavailableValue />}
            </li>
            <li>
              <strong className="text-white">Average Net Trade Return:</strong>{' '}
              {m.avg_return_pct !== null && m.avg_return_pct !== undefined ? `${m.avg_return_pct}%` : <UnavailableValue />}
            </li>
            <li>
              <strong className="text-white">Total Return / CAGR:</strong>{' '}
              {m.total_return_pct ?? 'N/A'}% total ({m.cagr_pct ?? 'N/A'}% CAGR)
            </li>
            <li>
              <strong className="text-white">Max Drawdown:</strong> {m.max_drawdown_pct ?? 'N/A'}%
            </li>
            <li>
              <strong className="text-white">Annualized Sharpe Ratio:</strong>{' '}
              {m.sharpe_ratio ?? <UnavailableValue />}
            </li>
            <li>
              <strong className="text-white">Costs &amp; Slippage Modeled:</strong>{' '}
              {p.cost_bps_per_side} bps cost + {p.slippage_bps_per_side} bps slippage per side
            </li>
          </ul>
        ) : (
          <p className="text-xs text-slate-400">
            Click <strong>Run Backtest</strong> to simulate the causal strategy against Nifty 50 buy-and-hold.
          </p>
        )}
      </div>

      <div className="glass-card p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-white">Benchmark Comparison &amp; Limitations</h3>
          <span className="rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-[10px] font-bold text-amber-300">
            ^NSEI BUY &amp; HOLD
          </span>
        </div>

        {backtest ? (
          <ul className="space-y-2 text-xs text-slate-300">
            <li>
              <strong className="text-white">Benchmark ({b.symbol || '^NSEI'}):</strong> {b.name || 'Nifty 50 Buy & Hold'}
            </li>
            <li>
              <strong className="text-white">Benchmark Total Return / CAGR:</strong> {b.total_return_pct ?? 'N/A'}% total ({b.cagr_pct ?? 'N/A'}% CAGR)
            </li>
            <li>
              <strong className="text-white">Benchmark Max Drawdown:</strong> {b.max_drawdown_pct ?? 'N/A'}%
            </li>
            <li>
              <strong className="text-white">Benchmark Sharpe Ratio:</strong> {b.sharpe_ratio ?? <UnavailableValue />}
            </li>
            <li>
              <strong className="text-white">Excess Return (Strategy − Nifty 50):</strong>{' '}
              {b.excess_return_pct !== null && b.excess_return_pct !== undefined ? `${b.excess_return_pct}%` : 'N/A'}
            </li>
          </ul>
        ) : (
          <UnavailableValue label="No benchmark run loaded yet." />
        )}

        <div>
          <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400 mb-2">
            Methodological Limitations
          </div>
          <ul className="space-y-1.5 text-xs text-slate-400 list-disc pl-4">
            {(backtest?.limitations || [
              'Survivorship bias: current Nifty 500 constituents omit delisted/removed stocks.',
              'Causal technical signals only: historical point-in-time fundamentals are excluded to avoid look-ahead bias.',
              'Flat slippage & cost model without intraday liquidity impact.',
            ]).map((lim, idx) => (
              <li key={idx}>{lim}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
