import React from 'react';
import { getSetupTone } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export function HeroScoreGauge({ score, label = 'Composite Setup Score' }) {
  const isAvailable = score !== null && score !== undefined && !Number.isNaN(Number(score));
  const clamped = isAvailable ? Math.max(0, Math.min(100, Number(score))) : 0;
  const radius = 70;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (circumference * clamped) / 100;

  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={isAvailable ? clamped : undefined}
      aria-valuetext={isAvailable ? `${clamped} out of 100` : 'Data unavailable'}
      className="relative w-36 h-36 shrink-0"
    >
      <svg className="w-full h-full -rotate-90" viewBox="0 0 160 160" aria-hidden="true">
        <defs>
          <linearGradient id="heroScoreGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#ff9933" />
            <stop offset="50%" stopColor="#00aaff" />
            <stop offset="100%" stopColor="#00ff88" />
          </linearGradient>
        </defs>
        <circle
          cx="80"
          cy="80"
          r={radius}
          fill="none"
          stroke="rgba(255,255,255,0.06)"
          strokeWidth="12"
        />
        <circle
          cx="80"
          cy="80"
          r={radius}
          fill="none"
          stroke="url(#heroScoreGrad)"
          strokeWidth="12"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={isAvailable ? offset : circumference}
          className="transition-all duration-500"
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="font-mono text-3xl font-black text-white">
          {isAvailable ? clamped : 'N/A'}
        </span>
        <span className="text-[10px] font-bold tracking-widest text-slate-400">
          SETUP SCORE
        </span>
      </div>
    </div>
  );
}

export function SubGauge({
  title,
  score,
  badgeText,
  detail,
  accentColor = '#00ff88',
  pillClass = 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
}) {
  const isAvailable = score !== null && score !== undefined && !Number.isNaN(Number(score));
  const clamped = isAvailable ? Math.max(0, Math.min(100, Number(score))) : 0;
  const radius = 42;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (circumference * clamped) / 100;

  return (
    <div className="glass-card p-4 flex flex-col items-center text-center">
      <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2.5">
        {title}
      </div>
      <div
        role="progressbar"
        aria-label={`${title} score`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={isAvailable ? clamped : undefined}
        aria-valuetext={isAvailable ? `${clamped} out of 100` : 'Data unavailable'}
        className="relative w-24 h-24 mb-2"
      >
        <svg className="w-full h-full -rotate-90" viewBox="0 0 100 100" aria-hidden="true">
          <circle
            cx="50"
            cy="50"
            r={radius}
            fill="none"
            stroke="rgba(255,255,255,0.06)"
            strokeWidth="8"
          />
          <circle
            cx="50"
            cy="50"
            r={radius}
            fill="none"
            stroke={isAvailable ? accentColor : '#475569'}
            strokeWidth="8"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={isAvailable ? offset : circumference}
            className="transition-all duration-500"
          />
        </svg>
        <div
          className="absolute inset-0 flex items-center justify-center font-mono text-xl font-extrabold"
          style={{ color: isAvailable ? accentColor : '#94a3b8' }}
        >
          {isAvailable ? clamped : 'N/A'}
        </div>
      </div>

      <span className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase ${pillClass}`}>
        {badgeText}
      </span>
      <p className="text-[11px] text-slate-400 mt-2 leading-snug">{detail}</p>
    </div>
  );
}

function WeightRow({ label, score, effectiveWt }) {
  const isAvailable = score !== null && score !== undefined;
  const pctWt = Math.round((effectiveWt || 0) * 100);
  const pts = isAvailable ? (Number(score) * (effectiveWt || 0)).toFixed(1) : null;

  return (
    <div className="flex items-center justify-between gap-2 text-xs">
      <span className="text-slate-400">{label}</span>
      <span className="font-semibold text-slate-200 text-right">
        {isAvailable ? `${score} / 100 (${pctWt}% eff. wt · ${pts} pts)` : 'Data unavailable (excluded · 0% wt)'}
      </span>
    </div>
  );
}

export default function ScoreGauge({ data, loading }) {
  if (loading && !data) {
    return <LoadingPanel message="Computing setup score and pillar diagnostics..." />;
  }
  if (!data) {
    return (
      <EmptyPanel
        title="Setup score unavailable"
        description="Run an analysis above to view composite setup scoring and data confidence."
      />
    );
  }

  const scores = data.quant_scores || {};
  const conf = scores.confidence || {};
  const eff = scores.effective_weights || {};
  const tone = getSetupTone(scores.setup_label);

  const confPct = conf.score_pct ?? 0;
  const confLabel = conf.label || 'LOW';
  const missingList = conf.missing_factors || [];
  const barColor =
    confPct >= 85 ? 'bg-emerald-400' : confPct >= 60 ? 'bg-amber-400' : 'bg-rose-400';

  return (
    <section aria-label="Composite Setup Score and Pillar Breakdown" className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      {/* Left Hero Card */}
      <div className="lg:col-span-5 glass-panel p-6 flex flex-col justify-between gap-4">
        <div>
          <div className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
            Composite Setup Score (Educational)
          </div>
          <div className="flex flex-col sm:flex-row items-center gap-5">
            <HeroScoreGauge score={scores.overall} label="Composite Setup Score" />
            <div className="flex flex-col gap-2 text-center sm:text-left">
              <span
                className={`inline-block w-fit mx-auto sm:mx-0 rounded-full border px-3.5 py-1 text-xs font-extrabold uppercase tracking-wide ${tone.badgeClass}`}
              >
                {scores.setup_label || 'DATA UNAVAILABLE'}
              </span>
              <p className="text-xs text-slate-300 leading-relaxed">
                {data.assessment?.summary || <UnavailableValue />}
              </p>
            </div>
          </div>
        </div>

        <div className="border-t border-white/10 pt-3 flex flex-col gap-1.5 font-mono">
          <WeightRow label="Technical (35% nominal):" score={scores.technical} effectiveWt={eff.technical} />
          <WeightRow label="Fundamental (30% nominal):" score={scores.fundamental} effectiveWt={eff.fundamental} />
          <WeightRow label="Sentiment & Flows (20% nominal):" score={scores.sentiment} effectiveWt={eff.sentiment} />
          <WeightRow label="Risk-to-Reward (15% nominal):" score={scores.risk_reward} effectiveWt={eff.risk_reward} />
        </div>

        <div className="glass-card p-3 flex flex-col gap-2">
          <div className="flex items-center justify-between text-xs font-bold">
            <span className="text-slate-300">DATA CONFIDENCE INDICATOR</span>
            <span className="font-mono text-white">
              {confPct}% ({confLabel}) · {conf.factors_available ?? 0}/{conf.factors_total ?? 0} factors
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="Data completeness confidence"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={confPct}
            className="w-full h-1.5 rounded-full bg-white/10 overflow-hidden"
          >
            <div className={`h-full rounded-full transition-all duration-300 ${barColor}`} style={{ width: `${confPct}%` }} />
          </div>
          <p className="text-[11px] text-slate-400">
            {missingList.length
              ? `Excluded unavailable factors: ${missingList.join(', ')}`
              : 'All model factors available.'}
          </p>
        </div>
      </div>

      {/* Right Sub-Gauges */}
      <div className="lg:col-span-7 glass-panel p-6 flex flex-col justify-between gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400">
            Pillar Diagnostic Breakdown
          </h2>
          <span className="text-[11px] text-slate-400">
            Missing factors are excluded rather than estimated
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <SubGauge
            title="Technical Structure"
            score={scores.technical}
            badgeText="OHLCV"
            accentColor="#ffcc00"
            pillClass="bg-amber-500/15 text-amber-300 border-amber-500/30"
            detail="EMA (50/200), Wilder RSI (14), MACD histogram & Bollinger Bands."
          />
          <SubGauge
            title="Fundamental Ratios"
            score={scores.fundamental}
            badgeText="DALALOS + YAHOO"
            accentColor="#00ff88"
            pillClass="bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
            detail="ROE %, ROCE %, Debt/Equity, P/E & Promoter Pledge when available."
          />
          <SubGauge
            title="Sentiment & Flows"
            score={scores.sentiment}
            badgeText={scores.sentiment !== null && scores.sentiment !== undefined ? 'ACTIVE' : 'UNAVAILABLE'}
            accentColor="#00aaff"
            pillClass={
              scores.sentiment !== null && scores.sentiment !== undefined
                ? 'bg-sky-500/15 text-sky-300 border-sky-500/30'
                : 'bg-white/5 text-slate-400 border-white/10'
            }
            detail="PCR & NSE Delivery % (DalalOS / Upstox / official feed). India VIX tracked separately."
          />
        </div>
      </div>
    </section>
  );
}
