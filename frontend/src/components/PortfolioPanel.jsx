import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Download, PlusCircle, Trash2 } from 'lucide-react';
import {
  deletePortfolioHolding,
  fetchScoredPortfolio,
  upsertPortfolioHolding,
} from '../api/client.js';
import { downloadCsv } from '../utils/exportReport.js';
import { formatINR } from '../utils/formatters.js';
import { EmptyPanel, ErrorPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function PortfolioPanel({ onSelectTicker, authKey }) {
  const [portfolio, setPortfolio] = useState(null);
  const [ticker, setTicker] = useState('');
  const [quantity, setQuantity] = useState('');
  const [avgPrice, setAvgPrice] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchScoredPortfolio({ signal });
      setPortfolio(res.data);
    } catch (err) {
      if (!err?.isAborted) setError(err?.message || 'Unable to score portfolio holdings.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load, authKey]);

  const handleAddHolding = async (e) => {
    e.preventDefault();
    const sym = ticker.trim().toUpperCase();
    const qty = Number(quantity);
    const avg = Number(avgPrice);
    if (!sym || !(qty > 0) || !(avg > 0)) return;
    try {
      await upsertPortfolioHolding({ ticker: sym, quantity: qty, avg_buy_price: avg });
      setTicker('');
      setQuantity('');
      setAvgPrice('');
      await load();
    } catch (err) {
      setError(err?.message || 'Failed to save holding.');
    }
  };

  const handleDelete = async (id) => {
    try {
      await deletePortfolioHolding(id);
      await load();
    } catch (err) {
      setError(err?.message || 'Failed to delete holding.');
    }
  };

  const handleExportCsv = () => {
    const rows = portfolio?.holdings || [];
    if (!rows.length) return;
    downloadCsv(
      'portfolio_scored_holdings.csv',
      ['Ticker', 'Qty', 'Avg Buy', 'CMP', 'Market Value', 'Unrealized P&L', 'Weight %', 'Setup Score', 'Weak Flag', 'Weak Reasons'],
      rows.map((h) => [
        h.ticker,
        h.quantity,
        h.avg_buy_price,
        h.cmp ?? 'Data unavailable',
        h.market_value ?? 'Data unavailable',
        h.unrealized_pnl ?? 'Data unavailable',
        h.weight_pct ?? 0,
        h.setup_score ?? 'Data unavailable',
        h.is_weak ? 'WEAK' : 'OK',
        (h.weak_reasons || []).join('; '),
      ])
    );
  };

  const holdings = portfolio?.holdings || [];

  return (
    <div className="space-y-4">
      <form onSubmit={handleAddHolding} className="glass-card p-4 flex flex-wrap items-center gap-2.5">
        <input
          type="text"
          aria-label="Holding ticker"
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
          placeholder="Ticker (e.g. RELIANCE)"
          required
          className="rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
        />
        <input
          type="number"
          step="any"
          min="0.01"
          aria-label="Quantity"
          value={quantity}
          onChange={(e) => setQuantity(e.target.value)}
          placeholder="Quantity"
          required
          className="w-28 rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
        />
        <input
          type="number"
          step="any"
          min="0.01"
          aria-label="Average buy price in INR"
          value={avgPrice}
          onChange={(e) => setAvgPrice(e.target.value)}
          placeholder="Avg Buy (₹)"
          required
          className="w-32 rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
        />
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-400 px-4 py-2 text-xs font-extrabold text-slate-950 hover:brightness-105 cursor-pointer"
        >
          <PlusCircle className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Save Holding</span>
        </button>
        {holdings.length > 0 && (
          <button
            type="button"
            onClick={handleExportCsv}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-[#101018] px-3 py-2 text-xs font-semibold text-slate-200 hover:border-emerald-400 cursor-pointer ml-auto"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Export CSV</span>
          </button>
        )}
      </form>

      {error && <ErrorPanel message={error} onRetry={() => load()} />}

      {loading ? (
        <LoadingPanel message="Scoring NivMantra portfolio holdings and checking weak flags..." />
      ) : holdings.length === 0 ? (
        <EmptyPanel
          title="No portfolio holdings saved"
          description="Add your equity holdings above to compute live setup scores, weights, and weak-holding alerts."
        />
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="glass-card p-3.5">
              <div className="text-[11px] text-slate-400">Market Value</div>
              <div className="font-mono text-base font-extrabold text-white">
                {formatINR(portfolio.total_market_value)}
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[11px] text-slate-400">Unrealized P&amp;L</div>
              <div
                className={`font-mono text-base font-extrabold ${
                  (portfolio.total_unrealized_pnl || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {formatINR(portfolio.total_unrealized_pnl)} (
                {portfolio.total_unrealized_pnl_pct ?? 0}%)
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[11px] text-slate-400">Value-Weighted Setup Score</div>
              <div className="font-mono text-base font-extrabold text-sky-300">
                {portfolio.weighted_setup_score ?? 'N/A'} / 100
              </div>
            </div>
            <div className="glass-card p-3.5">
              <div className="text-[11px] text-slate-400">Weak Holdings Flagged</div>
              <div className="font-mono text-base font-extrabold text-rose-400">
                {portfolio.weak_count} / {holdings.length}
              </div>
            </div>
          </div>

          <div className="glass-card p-4 overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-white/10 text-[11px] uppercase text-slate-400">
                  <th className="py-2 pr-4">Ticker</th>
                  <th className="py-2 pr-4">Qty · Avg Buy</th>
                  <th className="py-2 pr-4">CMP</th>
                  <th className="py-2 pr-4">P&amp;L</th>
                  <th className="py-2 pr-4">Weight</th>
                  <th className="py-2 pr-4">Setup Score</th>
                  <th className="py-2 pr-4">Status / Weak Flags</th>
                  <th className="py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {holdings.map((h) => (
                  <tr key={h.id} className="hover:bg-white/[0.02]">
                    <td className="py-2.5 pr-4">
                      <button
                        type="button"
                        onClick={() => onSelectTicker?.(h.ticker)}
                        className="font-mono font-bold text-emerald-400 hover:underline cursor-pointer"
                      >
                        {h.ticker}
                      </button>
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-slate-300">
                      {h.quantity} @ {formatINR(h.avg_buy_price)}
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-white">
                      {h.cmp !== null ? formatINR(h.cmp) : <UnavailableValue />}
                    </td>
                    <td
                      className={`py-2.5 pr-4 font-mono font-semibold ${
                        (h.unrealized_pnl || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {h.unrealized_pnl !== null ? `${formatINR(h.unrealized_pnl)} (${h.unrealized_pnl_pct}%)` : <UnavailableValue />}
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-slate-300">{h.weight_pct}%</td>
                    <td className="py-2.5 pr-4 font-mono font-bold text-white">
                      {h.setup_score ?? <UnavailableValue />}
                    </td>
                    <td className="py-2.5 pr-4">
                      {h.is_weak ? (
                        <div className="space-y-1">
                          <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[10px] font-bold text-rose-300">
                            <AlertTriangle className="w-3 h-3" aria-hidden="true" />
                            WEAK HOLDING
                          </span>
                          <div className="text-[11px] text-rose-200">
                            {(h.weak_reasons || []).join(' · ')}
                          </div>
                        </div>
                      ) : (
                        <span className="rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-emerald-300">
                          HEALTHY
                        </span>
                      )}
                    </td>
                    <td className="py-2.5">
                      <button
                        type="button"
                        onClick={() => handleDelete(h.id)}
                        aria-label={`Delete holding ${h.ticker}`}
                        className="rounded border border-white/15 p-1 text-rose-400 hover:border-rose-400 cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
