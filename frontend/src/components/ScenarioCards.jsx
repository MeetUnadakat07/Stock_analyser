import React from 'react';
import { formatINR } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

export default function ScenarioCards({ volatilityRanges, loading }) {
  if (loading && !volatilityRanges) {
    return <LoadingPanel message="Computing volatility-derived dispersion bands..." />;
  }
  if (!volatilityRanges || !Array.isArray(volatilityRanges.bands)) {
    return (
      <EmptyPanel
        title="Volatility ranges unavailable"
        description="Insufficient historical log-return data (requires ≥ 21 daily candles)."
      />
    );
  }

  return (
    <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.02] p-4">
      <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400 mb-3">
        {volatilityRanges.horizon_days}-Day Volatility Ranges (Annualized Vol:{' '}
        {volatilityRanges.annualized_volatility_pct}% · 1σ Move: ±
        {formatINR(volatilityRanges.expected_1sigma_move_inr)})
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {volatilityRanges.bands.map((band) => {
          const borderAccent =
            band.type === 'upper'
              ? 'border-l-emerald-400'
              : band.type === 'lower'
              ? 'border-l-rose-400'
              : 'border-l-sky-400';

          return (
            <div
              key={band.label}
              className={`glass-card border-l-4 ${borderAccent} p-3.5`}
            >
              <div className="text-[11px] font-extrabold uppercase text-slate-300 mb-1">
                {band.label}
              </div>
              <div className="font-mono text-sm font-extrabold text-white">
                {band.low !== null && band.high !== null
                  ? `${formatINR(band.low)} – ${formatINR(band.high)}`
                  : <UnavailableValue />}
              </div>
            </div>
          );
        })}
      </div>

      {volatilityRanges.note && (
        <p className="text-[11px] text-slate-400 mt-2.5">{volatilityRanges.note}</p>
      )}
    </div>
  );
}
