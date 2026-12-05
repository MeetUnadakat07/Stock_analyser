import React from 'react';
import { AlertCircle, Inbox, Loader2 } from 'lucide-react';
import { UNAVAILABLE_TEXT } from '../utils/formatters.js';

export function UnavailableValue({ label = UNAVAILABLE_TEXT }) {
  return <span className="italic text-slate-400">{label}</span>;
}

export function LoadingPanel({ message = 'Loading market intelligence from FastAPI backend...' }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="glass-panel p-6 flex items-center justify-center gap-3 text-slate-300 text-sm"
    >
      <Loader2 className="w-5 h-5 animate-spin text-emerald-400" aria-hidden="true" />
      <span>{message}</span>
    </div>
  );
}

export function EmptyPanel({
  title = 'No symbol selected',
  description = 'Enter an NSE or BSE equity symbol above (e.g. RELIANCE, TCS, INFY) to load setup analysis.',
}) {
  return (
    <div className="glass-panel p-6 flex flex-col items-center justify-center text-center gap-2 text-slate-400">
      <Inbox className="w-7 h-7 text-slate-500" aria-hidden="true" />
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      <p className="text-xs max-w-md">{description}</p>
    </div>
  );
}

export function ErrorPanel({ message, onRetry }) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-rose-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
    >
      <div className="flex items-start gap-2.5 text-sm">
        <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
        <span>{message || 'Unable to load stock analysis.'}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-rose-500/20 hover:bg-rose-500/30 border border-rose-400/40 text-rose-100 transition focus:outline-none focus:ring-2 focus:ring-rose-400 shrink-0"
        >
          Retry
        </button>
      )}
    </div>
  );
}
