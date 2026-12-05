import React, { useState } from 'react';
import { Download, Filter } from 'lucide-react';
import { runScreener } from '../api/client.js';
import { downloadCsv } from '../utils/exportReport.js';
import { formatINR, formatMetric } from '../utils/formatters.js';
import { EmptyPanel, ErrorPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function ScreenerPanel({ onSelectTicker }) {
  const [tickersInput, setTickersInput] = useState('RELIANCE, TCS, HDFCBANK, INFY, ICICIBANK, ITC, HAL, BEL, SUNPHARMA');
  const [minScore, setMinScore] = useState('');
  const [maxPe, setMaxPe] = useState('');
  const [maxDe, setMaxDe] = useState('');
  const [sector, setSector] = useState('all');
  const [excludeHighRisk, setExcludeHighRisk] = useState(false);

  const [results, setResults] = useState([]);
  const [sectors, setSectors] = useState([]);
  const [totalScanned, setTotalScanned] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const handleRun = async (e) => {
    e?.preventDefault();
    const tickers = tickersInput
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);

    setLoading(true);
    setError(null);
    try {
      const res = await runScreener({
        tickers: tickers.length ? tickers : null,
        min_score: minScore !== '' ? Number(minScore) : null,
        sector: sector !== 'all' ? sector : null,
        max_pe: maxPe !== '' ? Number(maxPe) : null,
        max_debt_to_equity: maxDe !== '' ? Number(maxDe) : null,
        exclude_high_risk: excludeHighRisk,
      });
      setResults(res.results || []);
      setSectors(res.available_sectors || []);
      setTotalScanned(res.total_scanned || 0);
    } catch (err) {
      setError(err?.message || 'Screener failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleExportCsv = () => {
    if (!results.length) return;
    downloadCsv(
      'screener_results.csv',
      ['Ticker', 'Company', 'Sector', 'CMP', 'Setup Score', 'Label', 'Confidence %', 'P/E', 'ROE %', 'D/E', 'Ref R:R'],
      results.map((r) => [
        r.ticker,
        r.company_name,
        r.sector,
        r.cmp,
        r.setup_score ?? 'Data unavailable',
        r.setup_label,
        r.confidence_pct,
        r.pe_ratio ?? 'Data unavailable',
        r.roe_pct ?? 'Data unavailable',
        r.debt_to_equity ?? 'Data unavailable',
        r.risk_reward || 'Data unavailable',
      ])
    );
  };

  return (
    <div className="space-y-4">
      <form onSubmit={handleRun} className="glass-card p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <input
            type="text"
            aria-label="Screener tickers"
            value={tickersInput}
            onChange={(e) => setTickersInput(e.target.value)}
            className="flex-1 min-w-[220px] rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
          />
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-amber-400 to-emerald-400 px-4 py-2 text-xs font-extrabold text-slate-950 cursor-pointer"
          >
            <Filter className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{loading ? 'Scanning...' : 'Run Screener'}</span>
          </button>
          {results.length > 0 && (
            <button
              type="button"
              onClick={handleExportCsv}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-[#101018] px-3 py-2 text-xs font-semibold text-slate-200 hover:border-emerald-400 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Export CSV</span>
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <label className="flex items-center gap-1.5 text-slate-300">
            <span>Min Score:</span>
            <input
              type="number"
              min="0"
              max="100"
              value={minScore}
              onChange={(e) => setMinScore(e.target.value)}
              placeholder="Any"
              className="w-16 rounded border border-white/15 bg-[#0b0b12] px-2 py-1 font-mono text-white"
            />
          </label>
          <label className="flex items-center gap-1.5 text-slate-300">
            <span>Max P/E:</span>
            <input
              type="number"
              min="1"
              value={maxPe}
              onChange={(e) => setMaxPe(e.target.value)}
              placeholder="Any"
              className="w-16 rounded border border-white/15 bg-[#0b0b12] px-2 py-1 font-mono text-white"
            />
          </label>
          <label className="flex items-center gap-1.5 text-slate-300">
            <span>Max D/E:</span>
            <input
              type="number"
              min="0"
              step="0.1"
              value={maxDe}
              onChange={(e) => setMaxDe(e.target.value)}
              placeholder="Any"
              className="w-16 rounded border border-white/15 bg-[#0b0b12] px-2 py-1 font-mono text-white"
            />
          </label>
          <label className="flex items-center gap-1.5 text-slate-300">
            <span>Sector:</span>
            <select
              value={sector}
              onChange={(e) => setSector(e.target.value)}
              className="rounded border border-white/15 bg-[#0b0b12] px-2 py-1 text-white"
            >
              <option value="all">All Sectors</option>
              {sectors.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={excludeHighRisk}
              onChange={(e) => setExcludeHighRisk(e.target.checked)}
              className="accent-emerald-400"
            />
            <span>Exclude High Risk Flags</span>
          </label>
        </div>
      </form>

      {error && <ErrorPanel message={error} onRetry={handleRun} />}

      {loading ? (
        <LoadingPanel message="Screening tickers through backend scoring engine..." />
      ) : results.length === 0 ? (
        <EmptyPanel
          title={totalScanned > 0 ? 'No stocks matched your filters' : 'Screener ready'}
          description={
            totalScanned > 0
              ? `Scanned ${totalScanned} stocks. Relax one or more filter thresholds and re-run.`
              : 'Click Run Screener to evaluate and filter NSE stocks using backend scores.'
          }
        />
      ) : (
        <div className="glass-card p-4 overflow-x-auto">
          <div className="text-[11px] text-slate-400 mb-2">
            Showing {results.length} of {totalScanned} scanned tickers
          </div>
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-white/10 text-[11px] uppercase text-slate-400">
                <th className="py-2 pr-4">Ticker</th>
                <th className="py-2 pr-4">CMP</th>
                <th className="py-2 pr-4">Setup Score</th>
                <th className="py-2 pr-4">Confidence</th>
                <th className="py-2 pr-4">P/E</th>
                <th className="py-2 pr-4">ROE %</th>
                <th className="py-2 pr-4">D/E</th>
                <th className="py-2">Risk Flags</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {results.map((r) => (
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
                    {r.setup_score ?? <UnavailableValue />}
                    <span className="block text-[10px] font-normal text-slate-400">{r.setup_label}</span>
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-slate-300">{r.confidence_pct ?? 0}%</td>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">{formatMetric(r.pe_ratio, 'x')}</td>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">{formatMetric(r.roe_pct, '%')}</td>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">{formatMetric(r.debt_to_equity, 'x')}</td>
                  <td className="py-2.5 font-mono">
                    {r.has_high_risk_flag ? (
                      <span className="rounded-full border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[10px] font-bold text-rose-300">
                        HIGH ({r.active_risk_flags})
                      </span>
                    ) : (
                      <span className="text-slate-400">{r.active_risk_flags} active</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
