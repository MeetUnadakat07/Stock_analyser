import React from 'react';

const STATUS_MAP = {
  loading: {
    dot: 'bg-amber-400 animate-pulse',
    wrap: 'text-amber-300 bg-amber-500/10 border-amber-500/30',
    label: 'FETCHING BACKEND...',
  },
  live: {
    dot: 'bg-emerald-400 animate-pulse',
    wrap: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/25',
    label: 'FASTAPI BACKEND (LIVE)',
  },
  error: {
    dot: 'bg-rose-500',
    wrap: 'text-rose-300 bg-rose-500/15 border-rose-500/35',
    label: 'BACKEND / DATA ERROR',
  },
  idle: {
    dot: 'bg-slate-400',
    wrap: 'text-slate-300 bg-slate-800/70 border-white/10',
    label: 'AWAITING SYMBOL',
  },
};

export default function DataStatusBadge({ status = 'idle' }) {
  const cfg = STATUS_MAP[status] || STATUS_MAP.idle;

  return (
    <div
      role="status"
      aria-label={`Backend connection status: ${cfg.label}`}
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[11px] font-bold tracking-wide ${cfg.wrap}`}
    >
      <span className={`h-2 w-2 rounded-full ${cfg.dot}`} aria-hidden="true" />
      <span>{cfg.label}</span>
    </div>
  );
}
