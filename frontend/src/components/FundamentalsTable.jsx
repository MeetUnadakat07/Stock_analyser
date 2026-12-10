import React from 'react';
import { formatAsOf, formatMetric } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function FundamentalsTable({ data, loading }) {
  if (loading && !data) {
    return <LoadingPanel message="Loading fundamental ratios and Nifty 500 peer comparison..." />;
  }
  if (!data) {
    return (
      <EmptyPanel
        title="No fundamental metrics loaded"
        description="Search for a stock above to inspect valuation ratios, freshness timestamps, and peer medians."
      />
    );
  }

  const fund = data.fundamentals || {};
  const asOfMap = data.data_as_of || {};
  const peers = data.peer_comparison || {};
  const med = peers.medians || {};
  const rel = peers.relative || {};

  const rows = [
    ['Trailing P/E Ratio', formatMetric(fund.pe_ratio, 'x'), asOfMap.pe_ratio, fund.pe_ratio !== null ? 'Included (20% of Fundamental)' : 'Excluded'],
    ['Forward P/E', formatMetric(fund.forward_pe, 'x'), asOfMap.forward_pe, 'Informational'],
    ['P/B Ratio', formatMetric(fund.pb_ratio, 'x'), asOfMap.pb_ratio, 'Informational'],
    ['PEG Ratio', formatMetric(fund.peg_ratio), asOfMap.peg_ratio, 'Informational'],
    ['ROE % (Return on Equity)', formatMetric(fund.roe_pct, '%'), asOfMap.roe_pct, fund.roe_pct !== null ? 'Included (20% of Fundamental)' : 'Excluded'],
    ['ROCE %', formatMetric(fund.roce_pct, '%'), asOfMap.roce_pct, fund.roce_pct !== null ? 'Included (20% of Fundamental)' : 'Excluded'],
    ['Debt / Equity Ratio', formatMetric(fund.debt_to_equity, 'x'), asOfMap.debt_to_equity, fund.debt_to_equity !== null ? 'Included (25% of Fundamental)' : 'Excluded'],
    ['Promoter Holding %', formatMetric(fund.promoter_holding_pct, '%'), asOfMap.promoter_holding_pct, 'Informational (BSE/SEBI Reg-31)'],
    ['Promoter Pledge %', formatMetric(fund.promoter_pledge_pct, '%'), asOfMap.promoter_pledge_pct, fund.promoter_pledge_pct !== null ? 'Included (15% of Fundamental)' : 'Excluded'],
    ['Annual Free Cash Flow', fund.free_cash_flow_display || null, asOfMap.free_cash_flow, 'Informational'],
    ['Market Capitalization', fund.market_cap_display || null, asOfMap.market_cap, 'Informational'],
  ];

  const peerRows = peers.peers || [];

  return (
    <div className="space-y-5">
      {/* Reported Metrics Table */}
      <div className="glass-card p-5 overflow-x-auto">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h3 className="text-sm font-bold text-white">
            Reported Financial Metrics &amp; Per-Field Freshness
          </h3>
          <span className="rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2.5 py-0.5 text-[10px] font-bold text-emerald-300">
            NO PROXY VALUES
          </span>
        </div>

        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-white/10 text-[11px] uppercase tracking-wider text-slate-400">
              <th className="py-2.5 pr-4">Metric</th>
              <th className="py-2.5 pr-4">Reported Value</th>
              <th className="py-2.5 pr-4">Data As Of</th>
              <th className="py-2.5">Source / Scoring Role</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {rows.map(([label, val, meta, role]) => {
              const isOk = meta?.status === 'ok';
              const src =
                meta?.source && meta.source !== 'unavailable'
                  ? meta.source
                  : meta?.status === 'unconfigured'
                  ? 'unconfigured'
                  : 'unavailable';
              return (
                <tr key={label} className="hover:bg-white/2">
                  <td className="py-2.5 pr-4 font-semibold text-white">{label}</td>
                  <td className="py-2.5 pr-4 font-mono text-slate-200">
                    {val && val !== 'Data unavailable' ? val : <UnavailableValue />}
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-[11px] text-slate-400">
                    {formatAsOf(meta)}
                  </td>
                  <td className="py-2.5 text-slate-300">
                    <span
                      className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-bold mr-1.5 ${
                        isOk && src !== 'unavailable'
                          ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                          : 'bg-white/5 text-slate-400 border-white/10'
                      }`}
                    >
                      {src}
                    </span>
                    {role}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Peer Comparison Table */}
      <div className="glass-card p-5 overflow-x-auto">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
          <h3 className="text-sm font-bold text-white">
            {peers.source === 'dalalos'
              ? 'Sector / Peer Comparison (DalalOS Peers)'
              : 'Sector / Peer Comparison (Nifty 500 Industry Peers)'}
          </h3>
          <span className="rounded-full border border-sky-500/30 bg-sky-500/15 px-2.5 py-0.5 text-[10px] font-bold text-sky-300">
            {peers.industry || 'UNAVAILABLE'}
          </span>
        </div>

        <p className="text-xs text-slate-400 mb-3">
          {peers.status === 'ok'
            ? `P/E vs Peer Median (${med.pe_ratio ?? 'N/A'}x): ${
                rel.pe_vs_peer_pct !== null && rel.pe_vs_peer_pct !== undefined
                  ? `${rel.pe_vs_peer_pct > 0 ? '+' : ''}${rel.pe_vs_peer_pct}%`
                  : 'Data unavailable'
              } · ROE vs Peer Median (${med.roe_pct ?? 'N/A'}%): ${
                rel.roe_vs_peer_diff_pts !== null && rel.roe_vs_peer_diff_pts !== undefined
                  ? `${rel.roe_vs_peer_diff_pts > 0 ? '+' : ''}${rel.roe_vs_peer_diff_pts} pts`
                  : 'Data unavailable'
              } · ROCE Peer Median: ${
                med.roce_pct !== null && med.roce_pct !== undefined
                  ? `${med.roce_pct}%`
                  : 'Data unavailable'
              }`
            : peers.note || 'No matching industry peer data available.'}
        </p>

        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-white/10 text-[11px] uppercase tracking-wider text-slate-400">
              <th className="py-2 pr-4">Peer</th>
              <th className="py-2 pr-4">P/E Ratio</th>
              <th className="py-2 pr-4">P/B Ratio</th>
              <th className="py-2 pr-4">ROE %</th>
              <th className="py-2">ROCE %</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {peerRows.length ? (
              peerRows.map((p) => (
                <tr key={p.symbol} className="hover:bg-white/2">
                  <td className="py-2 pr-4">
                    <strong className="text-white">{p.symbol}</strong>{' '}
                    <span className="text-[11px] text-slate-400">{p.company_name}</span>
                  </td>
                  <td className="py-2 pr-4 font-mono text-slate-200">
                    {p.pe_ratio !== null ? `${p.pe_ratio}x` : <UnavailableValue />}
                  </td>
                  <td className="py-2 pr-4 font-mono text-slate-200">
                    {p.pb_ratio !== null ? `${p.pb_ratio}x` : <UnavailableValue />}
                  </td>
                  <td className="py-2 pr-4 font-mono text-slate-200">
                    {p.roe_pct !== null ? `${p.roe_pct}%` : <UnavailableValue />}
                  </td>
                  <td className="py-2 font-mono text-slate-200">
                    {p.roce_pct !== null ? `${p.roce_pct}%` : <UnavailableValue />}
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={5} className="py-3">
                  <UnavailableValue label="No peer data available." />
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
