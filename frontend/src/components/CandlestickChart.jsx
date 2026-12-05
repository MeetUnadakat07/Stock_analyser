import React, { useEffect, useRef, useState } from 'react';
import { CandlestickSeries, createChart, LineSeries, LineStyle } from 'lightweight-charts';
import { EmptyPanel, LoadingPanel } from './PanelState.jsx';

export default function CandlestickChart({ data, loading }) {
  const containerRef = useRef(null);
  const [showEma, setShowEma] = useState(true);
  const [showSmcZones, setShowSmcZones] = useState(true);
  const [showRefLevels, setShowRefLevels] = useState(true);

  const candles = data?.chart_series?.candles || [];

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !candles.length) return;

    const chart = createChart(el, {
      width: el.clientWidth || 700,
      height: 380,
      layout: {
        background: { color: '#0b0b12' },
        textColor: '#94a3b8',
      },
      grid: {
        vertLines: { color: 'rgba(255,255,255,0.04)' },
        horzLines: { color: 'rgba(255,255,255,0.04)' },
      },
      crosshair: { mode: 0 },
      rightPriceScale: { borderColor: 'rgba(255,255,255,0.1)' },
      timeScale: { borderColor: 'rgba(255,255,255,0.1)', timeVisible: true },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#10b981',
      downColor: '#f43f5e',
      borderVisible: false,
      wickUpColor: '#10b981',
      wickDownColor: '#f43f5e',
    });
    candleSeries.setData(candles);

    if (showEma) {
      const ema50 = data?.chart_series?.ema50 || [];
      const ema200 = data?.chart_series?.ema200 || [];
      if (ema50.length) {
        const s50 = chart.addSeries(LineSeries, {
          color: '#f59e0b',
          lineWidth: 2,
          title: 'EMA 50',
        });
        s50.setData(ema50);
      }
      if (ema200.length) {
        const s200 = chart.addSeries(LineSeries, {
          color: '#38bdf8',
          lineWidth: 2,
          title: 'EMA 200',
        });
        s200.setData(ema200);
      }
    }

    const addLevelLine = (price, color, title, style = LineStyle.Dashed) => {
      if (price === null || price === undefined || Number.isNaN(Number(price))) return;
      candleSeries.createPriceLine({
        price: Number(price),
        color,
        lineWidth: 1,
        lineStyle: style,
        axisLabelVisible: true,
        title,
      });
    };

    if (showRefLevels) {
      const ref = data?.reference_levels || {};
      addLevelLine(ref.entry_low, '#38bdf8', 'Support Low', LineStyle.Dotted);
      addLevelLine(ref.entry_high, '#38bdf8', 'Support High', LineStyle.Dotted);
      addLevelLine(ref.stop_loss, '#f43f5e', 'Invalidation', LineStyle.Solid);
      addLevelLine(ref.target_1, '#fbbf24', 'Target 1', LineStyle.Dashed);
      addLevelLine(ref.target_2, '#10b981', 'Target 2', LineStyle.Dashed);
    }

    if (showSmcZones) {
      const ob = data?.technicals?.order_blocks || {};
      const fvg = data?.technicals?.fair_value_gaps || {};
      if (ob.bullish) {
        addLevelLine(ob.bullish.low, '#34d399', 'Bull OB Low', LineStyle.SparseDotted);
        addLevelLine(ob.bullish.high, '#34d399', 'Bull OB High', LineStyle.SparseDotted);
      }
      if (ob.bearish) {
        addLevelLine(ob.bearish.low, '#fb7185', 'Bear OB Low', LineStyle.SparseDotted);
        addLevelLine(ob.bearish.high, '#fb7185', 'Bear OB High', LineStyle.SparseDotted);
      }
      if (fvg.bullish) {
        addLevelLine(fvg.bullish.mid, '#a78bfa', 'Bull FVG Mid', LineStyle.Dotted);
      }
      if (fvg.bearish) {
        addLevelLine(fvg.bearish.mid, '#c084fc', 'Bear FVG Mid', LineStyle.Dotted);
      }
    }

    chart.timeScale().fitContent();

    let resizeObserver = null;
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver((entries) => {
        for (const entry of entries) {
          if (entry.contentRect.width > 0) {
            chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
          }
        }
      });
      resizeObserver.observe(el);
    }

    return () => {
      resizeObserver?.disconnect();
      chart.remove();
    };
  }, [candles, data, showEma, showRefLevels, showSmcZones]);

  if (loading && !data) {
    return <LoadingPanel message="Rendering candlestick chart and price structure..." />;
  }

  if (!data || !candles.length) {
    return (
      <EmptyPanel
        title="Candlestick chart unavailable"
        description="No OHLCV candle series returned for this symbol."
      />
    );
  }

  return (
    <section aria-label="Interactive Candlestick Price Structure Chart" className="glass-panel p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div>
          <h2 className="text-sm font-bold text-white">
            {data.ticker} Price Structure (TradingView Lightweight Charts)
          </h2>
          <p className="text-[11px] text-slate-400">
            Daily OHLCV candles with EMA 50/200, Order Blocks / FVG zones, and Reference Levels
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={showEma}
              onChange={(e) => setShowEma(e.target.checked)}
              className="accent-amber-400"
            />
            <span>EMA 50/200</span>
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={showSmcZones}
              onChange={(e) => setShowSmcZones(e.target.checked)}
              className="accent-emerald-400"
            />
            <span>OB / FVG Zones</span>
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={showRefLevels}
              onChange={(e) => setShowRefLevels(e.target.checked)}
              className="accent-sky-400"
            />
            <span>Entry / Stop / Targets</span>
          </label>
        </div>
      </div>

      <div
        ref={containerRef}
        data-testid="lightweight-candlestick-container"
        className="w-full h-[380px] rounded-xl overflow-hidden border border-white/10 bg-[#0b0b12]"
      />
    </section>
  );
}
