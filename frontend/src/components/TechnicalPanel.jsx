import React from 'react';
import { formatINR } from '../utils/formatters.js';
import { EmptyPanel, LoadingPanel, UnavailableValue } from './PanelState.jsx';

function ZoneRange({ zone }) {
  if (!zone) return <UnavailableValue label="None detected in lookback" />;
  return (
    <span className="font-mono text-slate-100">
      {formatINR(zone.low)} – {formatINR(zone.high)}
      {zone.mid !== undefined ? ` (mid ${formatINR(zone.mid)})` : ''}
    </span>
  );
}

export default function TechnicalPanel({ data, loading }) {
  if (loading && !data) {
    return <LoadingPanel message="Computing technical indicators and SMC structure..." />;
  }
  if (!data) {
    return (
      <EmptyPanel
        title="No technical data"
        description="Search for an Indian equity ticker to inspect EMA, RSI, MACD, Order Blocks, FVGs, and Liquidity Sweeps."
      />
    );
  }

  const tech = data.technicals || {};
  const priceAsOf = data.data_as_of?.price_ohlcv?.as_of;
  const cross = tech.ema_crosses;
  const divObj = tech.rsi_divergence || {};
  const sweeps = tech.liquidity_sweeps || {};
  const ob = tech.order_blocks || {};
  const fvg = tech.fair_value_gaps || {};

  const dist52w =
    data['52w_high'] && data.cmp
      ? `${(((data['52w_high'] - data.cmp) / data['52w_high']) * 100).toFixed(1)}% below 52W high`
      : null;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
      {/* Classical Technical Indicators */}
      <div className="glass-card p-5">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h3 className="text-sm font-bold text-white">Layer A: Classical Technical Indicators</h3>
          <span className="rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-[10px] font-bold text-amber-300">
            AS OF {priceAsOf || 'N/A'}
          </span>
        </div>
        <ul className="space-y-2.5 text-xs text-slate-300 leading-relaxed">
          <li>
            <strong className="text-white">200-Day EMA:</strong>{' '}
            {tech.ema200 !== null && tech.ema200 !== undefined ? (
              <>
                Price ({formatINR(data.cmp)}) is{' '}
                <span className={data.cmp >= tech.ema200 ? 'text-emerald-400 font-semibold' : 'text-rose-400 font-semibold'}>
                  {data.cmp >= tech.ema200 ? 'above' : 'below'}
                </span>{' '}
                200 EMA ({formatINR(tech.ema200)}).
              </>
            ) : (
              <UnavailableValue label={`Data unavailable (requires ≥ 200 bars; received ${data.candle_count ?? 0})`} />
            )}
          </li>
          <li>
            <strong className="text-white">50-Day EMA:</strong>{' '}
            {tech.ema50 !== null && tech.ema50 !== undefined ? (
              `${data.cmp >= tech.ema50 ? 'Above' : 'Below'} 50 EMA (${formatINR(tech.ema50)}).`
            ) : (
              <UnavailableValue />
            )}
          </li>
          <li>
            <strong className="text-white">Golden / Death Cross:</strong>{' '}
            {cross ? (
              <>
                {cross.regime === 'golden_cross_regime'
                  ? 'Golden Cross Regime (50 EMA ≥ 200 EMA)'
                  : 'Death Cross Regime (50 EMA < 200 EMA)'}
                {cross.recent_cross
                  ? ` · Recent ${cross.recent_cross.replace('_', ' ')} (${cross.bars_ago} bars ago)`
                  : ''}
              </>
            ) : (
              <UnavailableValue label="Requires ≥ 200 bars" />
            )}
          </li>
          <li>
            <strong className="text-white">RSI (14-Period Wilder):</strong>{' '}
            {tech.rsi !== null && tech.rsi !== undefined ? (
              <span>
                <strong className="font-mono text-white">{tech.rsi}</strong> (
                {tech.rsi < 35
                  ? 'Oversold zone (<35)'
                  : tech.rsi > 70
                  ? 'Overbought zone (>70)'
                  : 'Neutral range'}
                )
              </span>
            ) : (
              <UnavailableValue />
            )}
          </li>
          <li>
            <strong className="text-white">RSI Divergence:</strong>{' '}
            {divObj.bullish || divObj.bearish ? (
              <span>
                {divObj.bullish &&
                  `Bullish divergence (low ${formatINR(divObj.bullish.prior_low)} → ${formatINR(divObj.bullish.recent_low)}, RSI ${divObj.bullish.prior_rsi} → ${divObj.bullish.recent_rsi})`}
                {divObj.bullish && divObj.bearish ? '; ' : ''}
                {divObj.bearish &&
                  `Bearish divergence (high ${formatINR(divObj.bearish.prior_high)} → ${formatINR(divObj.bearish.recent_high)}, RSI ${divObj.bearish.prior_rsi} → ${divObj.bearish.recent_rsi})`}
              </span>
            ) : (
              'None detected across recent confirmed swings'
            )}
          </li>
          <li>
            <strong className="text-white">MACD (12, 26, 9):</strong>{' '}
            {tech.macd !== null && tech.macd !== undefined
              ? `MACD ${tech.macd} vs Signal ${tech.macd_signal} (Histogram: ${tech.macd_hist})`
              : <UnavailableValue />}
          </li>
          <li>
            <strong className="text-white">Bollinger Bands (20, 2σ):</strong>{' '}
            {tech.bb_upper !== null && tech.bb_lower !== null
              ? `Upper ${formatINR(tech.bb_upper)} | Lower ${formatINR(tech.bb_lower)}`
              : <UnavailableValue />}
          </li>
        </ul>
      </div>

      {/* SMC / Price Action Patterns */}
      <div className="glass-card p-5">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h3 className="text-sm font-bold text-white">Layer B: Order Blocks, FVGs &amp; Sweeps</h3>
          <span className="rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2.5 py-0.5 text-[10px] font-bold text-emerald-300">
            PATTERN SCAN
          </span>
        </div>
        <ul className="space-y-2.5 text-xs text-slate-300 leading-relaxed">
          <li>
            <strong className="text-white">Bullish Order Block:</strong> <ZoneRange zone={ob.bullish} />
          </li>
          <li>
            <strong className="text-white">Bearish Order Block:</strong> <ZoneRange zone={ob.bearish} />
          </li>
          <li>
            <strong className="text-white">Bullish Fair Value Gap:</strong> <ZoneRange zone={fvg.bullish} />
          </li>
          <li>
            <strong className="text-white">Bearish Fair Value Gap:</strong> <ZoneRange zone={fvg.bearish} />
          </li>
          <li>
            <strong className="text-white">Liquidity Sweeps:</strong>{' '}
            {sweeps.bullish || sweeps.bearish ? (
              <span>
                {sweeps.bullish &&
                  `Bullish sweep below ${formatINR(sweeps.bullish.swept_level)} (wick ${formatINR(sweeps.bullish.wick_low)}, close ${formatINR(sweeps.bullish.close)})`}
                {sweeps.bullish && sweeps.bearish ? '; ' : ''}
                {sweeps.bearish &&
                  `Bearish sweep above ${formatINR(sweeps.bearish.swept_level)} (wick ${formatINR(sweeps.bearish.wick_high)}, close ${formatINR(sweeps.bearish.close)})`}
              </span>
            ) : (
              'None detected in recent bars'
            )}
          </li>
        </ul>
      </div>

      {/* 52-Week & Volatility Structure */}
      <div className="glass-card p-5">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h3 className="text-sm font-bold text-white">Layer C: 52-Week Range &amp; Volatility</h3>
          <span className="rounded-full border border-sky-500/30 bg-sky-500/15 px-2.5 py-0.5 text-[10px] font-bold text-sky-300">
            STRUCTURE
          </span>
        </div>
        <ul className="space-y-2 text-xs text-slate-300">
          <li>
            <strong className="text-white">52-Week Range:</strong> {formatINR(data['52w_low'])} ⟷ {formatINR(data['52w_high'])}
          </li>
          <li>
            <strong className="text-white">Distance from 52W High:</strong> {dist52w || <UnavailableValue />}
          </li>
          <li>
            <strong className="text-white">14-Day ATR:</strong>{' '}
            {tech.atr_14 !== null && tech.atr_14 !== undefined ? formatINR(tech.atr_14) : <UnavailableValue />}
          </li>
          <li>
            <strong className="text-white">Historical Candles Analyzed:</strong> {data.candle_count ?? 0} daily bars
          </li>
        </ul>
      </div>

      {/* Technical Summary */}
      <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-5 flex flex-col justify-center">
        <div className="text-xs font-bold uppercase tracking-wider text-emerald-400 mb-2">
          Technical Observation Summary
        </div>
        <p className="text-xs text-slate-200 leading-relaxed">
          {data.assessment?.summary || <UnavailableValue />}
        </p>
      </div>
    </div>
  );
}
