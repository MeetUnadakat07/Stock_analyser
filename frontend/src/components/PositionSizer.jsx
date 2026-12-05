import React, { useState } from 'react';
import { formatINR } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function PositionSizer({ data, loading }) {
  const [capitalInput, setCapitalInput] = useState('500000');

  if (loading && !data) {
    return <LoadingPanel message="Loading computed risk metrics..." />;
  }
  if (!data) {
    return (
      <EmptyPanel
        title="Risk metrics & sizer unavailable"
        description="Load a ticker above to compute Risk:Reward, ATR volatility, and educational position sizing."
      />
    );
  }

  const ref = data.reference_levels || {};
  const tech = data.technicals || {};
  const deriv = data.derivatives_and_flows || {};
  const vixMeta = data.data_as_of?.india_vix || {};
  const conf = data.quant_scores?.confidence || {};

  const cmp = Number(data.cmp);
  const riskPerShare = Number(ref.risk_per_share);
  const capital = parseFloat(capitalInput);
  const canSize = Number.isFinite(cmp) && cmp > 0 && Number.isFinite(riskPerShare) && riskPerShare > 0 && Number.isFinite(capital) && capital > 0;

  const riskBudget = Number.isFinite(capital) && capital > 0 ? capital * 0.015 : 0;
  const shares = canSize ? Math.floor(riskBudget / riskPerShare) : 0;
  const notional = canSize ? Math.round(shares * cmp) : 0;

  return (
    <aside aria-label="Computed Risk Metrics and Educational Position Sizer" className="glass-panel p-6 flex flex-col justify-between gap-5">
      <div>
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
          Computed Risk &amp; Market Context
        </h2>

        <div className="divide-y divide-white/10 text-xs">
          <div className="py-2.5 flex items-center justify-between gap-2">
            <span className="text-slate-400">Computed Risk-to-Reward (T2):</span>
            <span className="font-mono font-bold text-emerald-400">
              {ref.risk_reward || <UnavailableValue />}
            </span>
          </div>
          <div className="py-2.5 flex items-center justify-between gap-2">
            <span className="text-slate-400">Risk per Share (CMP − Stop):</span>
            <span className="font-mono font-bold text-white">
              {ref.risk_per_share !== null && ref.risk_per_share !== undefined
                ? formatINR(ref.risk_per_share)
                : <UnavailableValue />}
            </span>
          </div>
          <div className="py-2.5 flex items-center justify-between gap-2">
            <span className="text-slate-400">14-Day ATR Volatility:</span>
            <span className="font-mono font-bold text-white">
              {tech.atr_14 !== null && tech.atr_14 !== undefined ? formatINR(tech.atr_14) : <UnavailableValue />}
            </span>
          </div>
          <div className="py-2.5 flex items-center justify-between gap-2">
            <span className="text-slate-400">India VIX (^INDIAVIX):</span>
            <span className="font-mono font-bold text-sky-300">
              {deriv.india_vix !== null && deriv.india_vix !== undefined
                ? `${deriv.india_vix}${vixMeta.as_of ? ` (${vixMeta.as_of})` : ''}`
                : <UnavailableValue />}
            </span>
          </div>
          <div className="py-2.5 flex items-center justify-between gap-2">
            <span className="text-slate-400">Data Confidence:</span>
            <span className="font-mono font-bold text-white">
              {conf.score_pct ?? 0}% ({conf.label || 'LOW'})
            </span>
          </div>
        </div>
      </div>

      {/* Educational Position Sizer */}
      <div className="glass-card p-4">
        <div className="flex items-center justify-between gap-2 mb-2.5">
          <label
            htmlFor="position-sizer-capital"
            className="text-xs font-bold uppercase tracking-wide text-amber-400"
          >
            Educational Position Sizer (INR)
          </label>
          <span className="text-[10px] font-bold text-emerald-400">1.5% RISK BUDGET</span>
        </div>

        <div className="flex items-center gap-2 mb-2">
          <span className="font-mono text-xs text-slate-400">₹</span>
          <input
            id="position-sizer-capital"
            type="number"
            min="0"
            step="1000"
            value={capitalInput}
            onChange={(e) => setCapitalInput(e.target.value)}
            placeholder="Sample Capital"
            className="w-full rounded-lg border border-white/15 bg-[#0b0b12] px-3 py-2 font-mono text-xs text-white focus:outline-none focus:border-emerald-400 focus:ring-2 focus:ring-emerald-400/25"
          />
        </div>

        {!Number.isFinite(riskPerShare) || riskPerShare <= 0 ? (
          <div className="text-xs text-slate-400">
            Reference invalidation level unavailable for sizing.
          </div>
        ) : !Number.isFinite(capital) || capital <= 0 ? (
          <div className="text-xs text-amber-300">Enter a positive capital amount.</div>
        ) : (
          <>
            <div className="text-[11px] text-slate-400 mb-1">
              Risk Budget (1.5%): ₹{Math.round(riskBudget).toLocaleString('en-IN')} · Risk/Share:{' '}
              {formatINR(riskPerShare)}
            </div>
            <div className="font-mono text-xs font-semibold text-emerald-400" data-testid="position-sizer-output">
              Educational Size Estimate: {shares.toLocaleString('en-IN')} Shares (~₹
              {notional.toLocaleString('en-IN')} notional)
            </div>
          </>
        )}
      </div>
    </aside>
  );
}
