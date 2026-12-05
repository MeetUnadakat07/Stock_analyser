import React, { useEffect, useState } from 'react';
import { Search, Zap } from 'lucide-react';
import DataStatusBadge from './DataStatusBadge.jsx';

export const QUICK_TICKERS = [
  'RELIANCE',
  'HDFCBANK',
  'TCS',
  'INFY',
  'TATAMOTORS',
  'HAL',
  'DIXON',
  'ITC',
  'SBIN',
  'BEL',
];

export default function SearchBar({
  activeTicker,
  onSearch,
  loading = false,
  status = 'idle',
  quickTickers = QUICK_TICKERS,
}) {
  const [input, setInput] = useState(activeTicker || 'RELIANCE');

  useEffect(() => {
    if (activeTicker) {
      setInput(activeTicker);
    }
  }, [activeTicker]);

  const handleSubmit = (e) => {
    e.preventDefault();
    const cleaned = input.trim().toUpperCase();
    if (cleaned && onSearch) {
      onSearch(cleaned);
    }
  };

  return (
    <section
      aria-label="Stock Symbol Search"
      className="glass-panel p-4 sm:p-5 flex flex-col gap-3.5"
    >
      <form onSubmit={handleSubmit} className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
        <div className="relative flex-1">
          <label htmlFor="ticker-search-input" className="sr-only">
            Indian Stock Symbol (NSE or BSE)
          </label>
          <Search
            className="w-4 h-4 text-amber-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            id="ticker-search-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Type an Indian Stock Symbol (e.g. RELIANCE, TCS, INFY, HDFCBANK, HAL)..."
            autoComplete="off"
            className="w-full rounded-xl border border-white/15 bg-[#09090f] pl-10 pr-4 py-3 font-mono text-sm font-semibold text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/25 transition"
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-amber-400 to-emerald-400 px-6 py-3 text-sm font-extrabold text-slate-950 shadow-lg shadow-amber-500/20 hover:brightness-105 disabled:opacity-60 focus:outline-none focus:ring-2 focus:ring-emerald-300 transition cursor-pointer whitespace-nowrap"
        >
          <Zap className="w-4 h-4" aria-hidden="true" />
          <span>{loading ? 'Analyzing...' : 'Analyze Stock'}</span>
        </button>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Quick bellwether tickers">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
            Quick Tickers:
          </span>
          {quickTickers.map((sym) => {
            const isActive = String(activeTicker || '').toUpperCase() === sym;
            return (
              <button
                key={sym}
                type="button"
                aria-pressed={isActive}
                onClick={() => {
                  setInput(sym);
                  onSearch?.(sym);
                }}
                className={`rounded-full border px-3 py-1 font-mono text-xs font-bold transition focus:outline-none focus:ring-2 focus:ring-emerald-400 cursor-pointer ${
                  isActive
                    ? 'border-emerald-400 bg-emerald-500/15 text-white'
                    : 'border-white/10 bg-[#181826] text-slate-400 hover:border-emerald-400/60 hover:text-white'
                }`}
              >
                {sym}
              </button>
            );
          })}
        </div>

        <DataStatusBadge status={status} />
      </div>
    </section>
  );
}
