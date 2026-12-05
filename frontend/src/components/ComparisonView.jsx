import React, { useCallback, useEffect, useState } from 'react';
import { GitCompareArrows } from 'lucide-react';
import { compareTickers } from '../api/client.js';
import { formatINR, formatMetric } from '../utils/formatters.js';
import { EmptyPanel, ErrorPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function ComparisonView({ initialTickers = ['RELIANCE', 'TCS', 'INFY'], onSelectTicker }) {
  const [tickersInput, setTickersInput] = useState(initialTickers.join(', '));
  const [items, setItems] = useState([]);
  const [errors, setErrors] = useState([]);
  const [loading, setLoading] = useState(false);
  const [reqError, setReqError] = useState(null);

  const runComparison = useCallback(async (rawStr, signal) => {
    const syms = String(rawStr || '')
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean)
      .slice(0, 4);
    if (!syms.length) return;

    setLoading(true);
    setReqError(null);
    try {
      const res = await compareTickers(syms, { signal });
      setItems(res.items || []);
      setErrors(res.errors || []);
    } catch (err) {
      if (!err?.isAborted) setReqError(err?.message || 'Comparison failed.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setTickersInput(initialTickers.join(', '));
    const controller = new AbortController();
    runComparison(initialTickers.join(', '), controller.signal);
    return () => controller.abort();
  }, [initialTickers, runComparison]);

  return (
    <div className="space-y-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          runComparison(tickersInput);
        }}
        className="flex flex-wrap items-center gap-2.5"
      >
        <input
          type="text"
          aria-label="Compare up to 4 tickers"
          value={tickersInput}
          onChange={(e) => setTickersInput(e.target.value)}
          placeholder="RELIANCE, TCS, INFY, HDFCBANK"
          className="w-full sm:w-80 rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
        />
        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-amber-400 to-emerald-400 px-4 py-2 text-xs font-extrabold text-slate-950 cursor-pointer"
        >
          <GitCompareArrows className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{loading ? 'Comparing...' : 'Compare Stocks'}</span>
        </button>
      </form>

      {reqError && <ErrorPanel message={reqError} onRetry={() => runComparison(tickersInput)} />}
      {errors.length > 0 && (
        <div className="text-xs text-amber-300">
          Skipped symbols: {errors.map((e) => `${e.ticker} (${e.error})`).join(', ')}
        </div>
      )}

      {loading ? (
        <LoadingPanel message="Evaluating side-by-side metrics..." />
      ) : items.length === 0 ? (
        <EmptyPanel title="No comparison data" description="Enter 2–4 NSE tickers above to compare setup scores and fundamentals." />
      ) : (
        <div className="glass-card p-4 overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-white/10 text-[11px] uppercase text-slate-400">
                <th className="py-2 pr-4">Ticker</th>
                <th className="py-2 pr-4">CMP</th>
                <th className="py-2 pr-4">Setup Score</th>
                <th className="py-2 pr-4">Tech / Fund / R:R</th>
                <th className="py-2 pr-4">Confidence</th>
                <th className="py-2 pr-4">P/E</th>
                <th className="py-2 pr-4">ROE %</th>
                <th className="py-2 pr-4">D/E</th>
                <th className="py-2">Ref R:R</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {items.map((r) => (
                <tr key={r.ticker} className="hover:bg-white/[0.02]">
                  <td className="py-2.5 pr-4">
                    <button
                      type="button"
                      onClick={() => onSelectTicker?.(r.ticker)}
                      className="font-mono font-bold text-emerald-400 hover:underline cursor-pointer"
                    >
                      {r.ticker}
                    </button>
                    <div className="text-[11px] text-slate-400">{r.sector || 'N/A'}</div>
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-white">{formatINR(r.cmp)}</td>
                  <td className="py-2.5 pr-4 font-mono font-bold text-white">
                    {r.setup_score ?? <UnavailableValue />}{' '}
                    <span className="block text-[10px] font-normal text-slate-400">{r.setup_label}</span>
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-slate-300">
                    {r.technical ?? 'N/A'} / {r.fundamental ?? 'N/A'} / {r.risk_reward_score ?? 'N/A'}
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-slate-300">
                    {r.confidence_pct ?? 0}% ({r.confidence_label})
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">{formatMetric(r.pe_ratio, 'x')}</td>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">{formatMetric(r.roe_pct, '%')}</td>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">{formatMetric(r.debt_to_equity, 'x')}</td>
                  <td className="py-2.5 font-mono text-emerald-300">{r.risk_reward || <UnavailableValue />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
