import React, { useCallback, useEffect, useState } from 'react';
import { BellPlus, Play, Trash2 } from 'lucide-react';
import {
  createAlertRule,
  deleteAlertRule,
  evaluateAlerts,
  fetchAlerts,
} from '../api/client.js';
import { EmptyPanel, ErrorPanel, LoadingPanel } from './PanelState.jsx';

export default function AlertsPanel({ activeTicker, currentScore, currentStop, authKey }) {
  const [rules, setRules] = useState([]);
  const [events, setEvents] = useState([]);
  const [ticker, setTicker] = useState(activeTicker || 'RELIANCE');
  const [ruleType, setRuleType] = useState('stop_breach');
  const [threshold, setThreshold] = useState(currentStop ? String(currentStop) : '1200');
  const [loading, setLoading] = useState(true);
  const [evaluating, setEvaluating] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (activeTicker) setTicker(activeTicker);
    if (ruleType === 'stop_breach' && currentStop) {
      setThreshold(String(currentStop));
    }
  }, [activeTicker, currentStop, ruleType]);

  const load = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchAlerts({ signal });
      setRules(res.rules || []);
      setEvents(res.events || []);
    } catch (err) {
      if (!err?.isAborted) setError(err?.message || 'Unable to load alerts.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load, authKey]);

  const handleCreate = async (e) => {
    e.preventDefault();
    try {
      await createAlertRule({
        ticker: ticker.trim().toUpperCase(),
        rule_type: ruleType,
        threshold: Number(threshold),
        baseline_score: ruleType === 'score_change' ? currentScore ?? 50 : null,
      });
      await load();
    } catch (err) {
      setError(err?.message || 'Failed to create alert rule.');
    }
  };

  const handleDelete = async (id) => {
    try {
      await deleteAlertRule(id);
      await load();
    } catch (err) {
      setError(err?.message || 'Failed to delete alert rule.');
    }
  };

  const handleEvaluate = async () => {
    setEvaluating(true);
    setError(null);
    try {
      await evaluateAlerts();
      await load();
    } catch (err) {
      setError(err?.message || 'Alert evaluation failed.');
    } finally {
      setEvaluating(false);
    }
  };

  return (
    <div className="space-y-4">
      <form onSubmit={handleCreate} className="glass-card p-4 flex flex-wrap items-center gap-2.5">
        <input
          type="text"
          aria-label="Alert ticker"
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
          required
          className="w-28 rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
        />
        <select
          aria-label="Alert rule type"
          value={ruleType}
          onChange={(e) => {
            const next = e.target.value;
            setRuleType(next);
            setThreshold(next === 'score_change' ? '5' : String(currentStop || 1200));
          }}
          className="rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-400"
        >
          <option value="stop_breach">Stop Level Breach (CMP ≤ ₹)</option>
          <option value="score_change">Score Change (|Δ| ≥ pts)</option>
        </select>
        <input
          type="number"
          step="any"
          min="0"
          aria-label="Alert threshold"
          value={threshold}
          onChange={(e) => setThreshold(e.target.value)}
          required
          className="w-28 rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400"
        />
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-400 px-3.5 py-2 text-xs font-extrabold text-slate-950 cursor-pointer"
        >
          <BellPlus className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Add Alert</span>
        </button>
        <button
          type="button"
          onClick={handleEvaluate}
          disabled={evaluating}
          className="inline-flex items-center gap-1.5 rounded-lg border border-sky-400/40 bg-sky-500/15 px-3.5 py-2 text-xs font-semibold text-sky-200 hover:bg-sky-500/25 cursor-pointer ml-auto"
        >
          <Play className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{evaluating ? 'Checking...' : 'Evaluate Now'}</span>
        </button>
      </form>

      {error && <ErrorPanel message={error} onRetry={() => load()} />}

      {loading ? (
        <LoadingPanel message="Loading alert rules and triggered events..." />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="glass-card p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
              Active Alert Rules ({rules.length})
            </h3>
            {rules.length === 0 ? (
              <EmptyPanel title="No alert rules" description="Create a stop breach or score change rule above." />
            ) : (
              <ul className="space-y-2 text-xs">
                {rules.map((r) => (
                  <li key={r.id} className="flex items-center justify-between gap-2 border-b border-white/5 pb-2">
                    <div>
                      <strong className="font-mono text-white">{r.ticker}</strong>{' '}
                      <span className="text-slate-400">
                        {r.rule_type === 'stop_breach'
                          ? `Stop breach ≤ ₹${r.threshold}`
                          : `Score change ≥ ${r.threshold} pts (baseline ${r.baseline_score ?? 'N/A'})`}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDelete(r.id)}
                      aria-label={`Delete alert rule ${r.id}`}
                      className="text-rose-400 hover:text-rose-300 p-1 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="glass-card p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
              Triggered Alert Events ({events.length})
            </h3>
            {events.length === 0 ? (
              <EmptyPanel title="No alerts triggered yet" description="Rules are checked automatically on each stock lookup or via Evaluate Now." />
            ) : (
              <ul className="space-y-2 text-xs">
                {events.map((ev) => (
                  <li key={ev.id} className="border-b border-white/5 pb-2">
                    <div className="font-semibold text-amber-300">{ev.message}</div>
                    <div className="font-mono text-[10px] text-slate-400">{ev.created_at}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
