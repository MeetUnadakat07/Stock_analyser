import React, { useCallback, useEffect, useState } from 'react';
import { BookmarkPlus, Trash2, ArrowUpRight } from 'lucide-react';
import { addWatchlistTicker, fetchWatchlist, removeWatchlistTicker } from '../api/client.js';
import { EmptyPanel, ErrorPanel, LoadingPanel } from './PanelState.jsx';

export default function WatchlistPanel({ activeTicker, onSelectTicker, onCompareTickers, authKey }) {
  const [items, setItems] = useState([]);
  const [newTicker, setNewTicker] = useState('');
  const [notes, setNotes] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchWatchlist({ signal });
      setItems(res.items || []);
    } catch (err) {
      if (!err?.isAborted) setError(err?.message || 'Unable to load watchlist.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load, authKey]);

  const handleAdd = async (sym, customNotes) => {
    const clean = String(sym || '').trim().toUpperCase();
    if (!clean) return;
    setError(null);
    try {
      await addWatchlistTicker(clean, customNotes || null);
      setNewTicker('');
      setNotes('');
      await load();
    } catch (err) {
      setError(err?.message || 'Failed to add ticker.');
    }
  };

  const handleRemove = async (sym) => {
    try {
      await removeWatchlistTicker(sym);
      setItems((prev) => prev.filter((it) => it.ticker !== sym));
    } catch (err) {
      setError(err?.message || 'Failed to remove ticker.');
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAdd(newTicker, notes);
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <input
            type="text"
            aria-label="Add ticker to watchlist"
            value={newTicker}
            onChange={(e) => setNewTicker(e.target.value)}
            placeholder="Ticker (e.g. TCS)"
            className="rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
          />
          <input
            type="text"
            aria-label="Watchlist notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Optional note"
            className="rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-400"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-400 px-3.5 py-2 text-xs font-extrabold text-slate-950 hover:brightness-105 cursor-pointer"
          >
            <BookmarkPlus className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Add</span>
          </button>
        </form>

        <div className="flex items-center gap-2">
          {activeTicker && (
            <button
              type="button"
              onClick={() => handleAdd(activeTicker, 'Added from terminal')}
              className="rounded-lg border border-white/15 bg-[#181826] px-3 py-2 text-xs font-semibold text-slate-200 hover:border-emerald-400 cursor-pointer"
            >
              + Watch {activeTicker}
            </button>
          )}
          {items.length >= 2 && (
            <button
              type="button"
              onClick={() => onCompareTickers?.(items.slice(0, 4).map((i) => i.ticker))}
              className="rounded-lg border border-sky-400/40 bg-sky-500/15 px-3 py-2 text-xs font-semibold text-sky-200 hover:bg-sky-500/25 cursor-pointer"
            >
              Compare Top {Math.min(4, items.length)}
            </button>
          )}
        </div>
      </div>

      {error && <ErrorPanel message={error} onRetry={() => load()} />}

      {loading ? (
        <LoadingPanel message="Loading watchlist..." />
      ) : items.length === 0 ? (
        <EmptyPanel
          title="Watchlist is empty"
          description="Add Indian equity symbols above or click '+ Watch' to track setups here."
        />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {items.map((item) => (
            <div key={item.id} className="glass-card p-4 flex items-center justify-between gap-3">
              <div>
                <div className="font-mono text-sm font-extrabold text-white">{item.ticker}</div>
                <div className="text-[11px] text-slate-400">{item.notes || 'Saved to watchlist'}</div>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onSelectTicker?.(item.ticker)}
                  aria-label={`Analyze ${item.ticker}`}
                  className="rounded-lg border border-white/15 bg-[#101018] p-1.5 text-emerald-400 hover:border-emerald-400 cursor-pointer"
                >
                  <ArrowUpRight className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => handleRemove(item.ticker)}
                  aria-label={`Remove ${item.ticker} from watchlist`}
                  className="rounded-lg border border-white/15 bg-[#101018] p-1.5 text-rose-400 hover:border-rose-400 cursor-pointer"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
