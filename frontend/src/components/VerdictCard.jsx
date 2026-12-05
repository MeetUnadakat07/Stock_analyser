import React from 'react';
import { getSetupTone } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function VerdictCard({ data, loading }) {
  if (loading && !data) {
    return <LoadingPanel message="Generating grounded insight summary..." />;
  }
  if (!data) {
    return (
      <EmptyPanel
        title="No grounded summary yet"
        description="Search for an NSE/BSE ticker above to view the grounded setup summary and attribution."
      />
    );
  }

  const scores = data.quant_scores || {};
  const expl = scores.explainability || {};
  const rf = data.risk_flags || {};
  const ai = data.ai_explanation || {};
  const tone = getSetupTone(scores.setup_label);

  const topUp =
    (expl.raised_by || [])
      .slice(0, 2)
      .map((f) => `${f.label} (+${f.weighted_delta})`)
      .join(', ') || 'None';
  const topDown =
    (expl.lowered_by || [])
      .slice(0, 2)
      .map((f) => `${f.label} (${f.weighted_delta})`)
      .join(', ') || 'None';

  const modeLabel =
    ai.mode === 'groq_validated'
      ? `GROQ VALIDATED (${ai.model || 'LLM'})`
      : 'DETERMINISTIC GROUNDED SUMMARY';

  return (
    <section
      aria-label="Grounded Insight and Setup Summary"
      className={`rounded-2xl border ${tone.borderClass} bg-gradient-to-br from-[#141420] to-[#101c16] p-6 shadow-xl`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <h2 className="text-lg sm:text-xl font-black tracking-tight text-white">
          GROUNDED INSIGHT &amp; SETUP SUMMARY
        </h2>

        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full border border-sky-500/35 bg-sky-500/15 px-3 py-1 text-[10px] font-bold uppercase text-sky-300">
            {modeLabel}
          </span>
          <span className={`rounded-full border px-4 py-1 text-xs font-black uppercase ${tone.badgeClass}`}>
            {scores.setup_label || 'DATA UNAVAILABLE'}
          </span>
        </div>
      </div>

      <p className="border-l-4 border-emerald-400 pl-4 text-sm text-slate-200 leading-relaxed">
        {ai.text || data.assessment?.summary || <UnavailableValue />}
      </p>

      <div className="mt-3 text-xs text-slate-400">
        Score Attribution — Raised by: <span className="text-slate-200">{topUp}</span> | Lowered by:{' '}
        <span className="text-slate-200">{topDown}</span> | Risk Flags Active:{' '}
        <span className="text-slate-200">{rf.active_count ?? 0}</span>
      </div>
    </section>
  );
}
