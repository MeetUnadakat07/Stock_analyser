import React from 'react';
import { ClipboardCopy, Download, LogIn, LogOut, Printer } from 'lucide-react';
import { formatAsOf, formatINR } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function StockHeader({
  data,
  loading,
  onCopy,
  onExportCsv,
  currentUser,
  onOpenAuth,
  onLogout,
}) {
  if (loading && !data) {
    return <LoadingPanel message="Loading stock header and latest market price..." />;
  }
  if (!data) {
    return (
      <EmptyPanel
        title="No active stock loaded"
        description="Search for an NSE or BSE ticker above to view live quote and setup details."
      />
    );
  }

  const snap = data.snapshot || {};
  const priceMeta = data.data_as_of?.price_ohlcv;
  const hasChange =
    data.price_change !== null && data.price_change !== undefined && data.pct_change !== null;

  return (
    <header className="glass-panel p-5 sm:p-6 flex flex-col xl:flex-row xl:items-center justify-between gap-5">
      <div className="flex items-center gap-4">
        <div
          aria-hidden="true"
          className="h-12 w-12 rounded-xl bg-linear-to-br from-amber-400 to-emerald-400 flex items-center justify-center font-black text-xl text-slate-950 shadow-lg shadow-amber-500/25 shrink-0"
        >
          ₹α
        </div>
        <div>
          <h1 className="text-lg sm:text-xl font-extrabold tracking-tight text-white">
            STOCK INTELLIGENCE · INDIA
          </h1>
          <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
            {snap.persisted
              ? `SNAPSHOT #${snap.snapshot_id} SAVED (${String(snap.backend || 'db').toUpperCase()})`
              : 'BACKEND-COMPUTED TECHNICAL & FUNDAMENTAL SETUP ENGINE'}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between xl:justify-end gap-5">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <span className="font-mono text-2xl font-extrabold text-white">{data.ticker}</span>
            <span className="rounded-md border border-white/10 bg-white/5 px-2 py-0.5 font-mono text-xs text-slate-300">
              {data.symbol} · NSE / BSE
            </span>
            {data.resolution_note && (
              <span className="rounded-full border border-amber-500/30 bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold text-amber-300">
                {data.resolution_note}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            {data.company_name || data.ticker}
            {data.sector ? ` · ${data.sector}` : ''}
          </p>
        </div>

        <div className="text-left sm:text-right">
          <div className="font-mono text-2xl font-extrabold text-white">
            {formatINR(data.cmp)}
          </div>
          <div className="font-mono text-xs font-semibold mt-0.5">
            {hasChange ? (
              <span className={data.is_positive ? 'text-emerald-400' : 'text-rose-400'}>
                {data.is_positive ? '▲' : '▼'} {formatINR(Math.abs(data.price_change))} (
                {data.is_positive ? '+' : ''}
                {data.pct_change}%)
              </span>
            ) : (
              <UnavailableValue />
            )}
          </div>
          <div className="text-[11px] text-slate-400 mt-0.5">
            As of: {formatAsOf(priceMeta)} · {priceMeta?.source || 'unavailable'}
          </div>
        </div>

        <div className="no-print flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onCopy}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-[#181826] px-3 py-2 text-xs font-semibold text-slate-200 hover:border-emerald-400/60 hover:text-white focus:outline-none focus:ring-2 focus:ring-emerald-400 transition cursor-pointer"
          >
            <ClipboardCopy className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Copy</span>
          </button>
          <button
            type="button"
            onClick={onExportCsv}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-[#181826] px-3 py-2 text-xs font-semibold text-slate-200 hover:border-emerald-400/60 hover:text-white focus:outline-none focus:ring-2 focus:ring-emerald-400 transition cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            <span>CSV</span>
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-[#181826] px-3 py-2 text-xs font-semibold text-slate-200 hover:border-sky-400/60 hover:text-white focus:outline-none focus:ring-2 focus:ring-sky-400 transition cursor-pointer"
          >
            <Printer className="w-3.5 h-3.5" aria-hidden="true" />
            <span>PDF</span>
          </button>

          {currentUser ? (
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/20 cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{currentUser.name || currentUser.email}</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onOpenAuth?.('login')}
              className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/40 bg-amber-500/10 px-3 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/20 cursor-pointer"
            >
              <LogIn className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Sign In</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
