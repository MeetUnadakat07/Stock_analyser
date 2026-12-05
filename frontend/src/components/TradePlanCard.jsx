import React from 'react';
import { ClipboardCopy } from 'lucide-react';
import { formatINR } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function TradePlanCard({ data, loading, onCopy, children }) {
  if (loading && !data) {
    return <LoadingPanel message="Computing educational reference levels..." />;
  }
  if (!data) {
    return (
      <EmptyPanel
        title="Reference levels unavailable"
        description="Analyze a symbol above to calculate price-structure reference levels and Risk:Reward."
      />
    );
  }

  const ref = data.reference_levels || {};

  return (
    <div className="glass-panel p-6 flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 flex-wrap">
          <h2 className="text-sm font-extrabold uppercase tracking-wide text-white">
            Educational Reference Levels (INR)
          </h2>
          <span className="rounded-full border border-sky-500/30 bg-sky-500/15 px-2.5 py-0.5 text-[10px] font-bold text-sky-300">
            PRICE STRUCTURE
          </span>
        </div>

        <button
          type="button"
          onClick={onCopy}
          className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 bg-[#181826] px-3 py-1.5 text-xs font-semibold text-slate-200 hover:border-emerald-400/60 hover:text-white focus:outline-none focus:ring-2 focus:ring-emerald-400 transition cursor-pointer"
        >
          <ClipboardCopy className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Copy Levels</span>
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
        <div className="glass-card border-t-2 border-t-sky-400 p-3.5 text-center">
          <div className="text-[11px] font-bold uppercase text-slate-400 mb-1">
            Reference Support Zone
          </div>
          <div className="font-mono text-base font-extrabold text-white">
            {ref.entry_range || <UnavailableValue />}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">
            {ref.support_basis || 'Insufficient structure'}
          </div>
        </div>

        <div className="glass-card border-t-2 border-t-rose-500 p-3.5 text-center">
          <div className="text-[11px] font-bold uppercase text-slate-400 mb-1">
            Reference Invalidation
          </div>
          <div className="font-mono text-base font-extrabold text-rose-400">
            {ref.stop_loss_display || <UnavailableValue />}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">
            {ref.stop_basis || 'Insufficient structure'}
          </div>
        </div>

        <div className="glass-card border-t-2 border-t-amber-400 p-3.5 text-center">
          <div className="text-[11px] font-bold uppercase text-slate-400 mb-1">
            Reference Target 1
          </div>
          <div className="font-mono text-base font-extrabold text-amber-300">
            {ref.target_1_display || <UnavailableValue />}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">
            {ref.target_1_basis
              ? `${ref.target_1_basis}${ref.target_1_rr ? ` (R:R ${ref.target_1_rr}:1)` : ''}`
              : 'No overhead level'}
          </div>
        </div>

        <div className="glass-card border-t-2 border-t-emerald-400 p-3.5 text-center">
          <div className="text-[11px] font-bold uppercase text-slate-400 mb-1">
            Reference Target 2
          </div>
          <div className="font-mono text-base font-extrabold text-emerald-400">
            {ref.target_2_display || <UnavailableValue />}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">
            {ref.target_2_basis
              ? `${ref.target_2_basis}${ref.target_2_rr ? ` (R:R ${ref.target_2_rr}:1)` : ''}`
              : 'No secondary level'}
          </div>
        </div>
      </div>

      <p className="text-xs text-slate-400 leading-relaxed">
        {ref.note ||
          'Reference levels are computed strictly from observed historical support/resistance and ATR(14). Not buy or sell instructions.'}
      </p>

      {/* Optional embedded Volatility Dispersion Cards */}
      {children}
    </div>
  );
}
