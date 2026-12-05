import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import StockIntelligencePage from '../../pages/StockIntelligencePage.jsx';
import * as apiClient from '../../api/client.js';

vi.mock('lightweight-charts', () => {
  const seriesMock = { setData: vi.fn(), createPriceLine: vi.fn() };
  const chartMock = {
    addSeries: vi.fn(() => seriesMock),
    timeScale: vi.fn(() => ({ fitContent: vi.fn() })),
    applyOptions: vi.fn(),
    remove: vi.fn(),
  };
  return {
    createChart: vi.fn(() => chartMock),
    CandlestickSeries: 'CandlestickSeries',
    LineSeries: 'LineSeries',
    LineStyle: { Solid: 0, Dotted: 1, Dashed: 2, SparseDotted: 4 },
  };
});

function makeAnalysis(ticker) {
  return {
    ticker,
    symbol: `${ticker}.NS`,
    company_name: `${ticker} Limited`,
    sector: 'Technology',
    cmp: 3500.0,
    price_change: 40.0,
    pct_change: 1.16,
    is_positive: true,
    '52w_high': 4000.0,
    '52w_low': 3000.0,
    candle_count: 250,
    chart_series: {
      candles: [{ time: '2026-12-05', open: 3460, high: 3510, low: 3450, close: 3500, volume: 100000 }],
      ema50: [{ time: '2026-12-05', value: 3420 }],
      ema200: [{ time: '2026-12-05', value: 3250 }],
    },
    quant_scores: {
      technical: 80.0,
      fundamental: 75.0,
      sentiment: null,
      risk_reward: 75.0,
      overall: 77,
      setup_label: 'FAVORABLE ALIGNMENT',
      effective_weights: { technical: 0.4375, fundamental: 0.375, sentiment: 0.0, risk_reward: 0.1875 },
      explainability: { baseline_neutral: 50.0, raised_by: [], lowered_by: [], excluded: ['pcr'] },
      confidence: { score_pct: 76, label: 'MODERATE', factors_available: 8, factors_total: 11, missing_factors: ['pcr'] },
    },
    technicals: {
      ema50: 3420.0,
      ema200: 3250.0,
      ema_crosses: { regime: 'golden_cross_regime', recent_cross: null, bars_ago: null },
      rsi: 55.0,
      rsi_divergence: { bullish: null, bearish: null },
      macd: 10.0,
      macd_signal: 8.0,
      macd_hist: 2.0,
      bb_upper: 3600.0,
      bb_lower: 3300.0,
      atr_14: 45.0,
      order_blocks: { bullish: null, bearish: null },
      fair_value_gaps: { bullish: null, bearish: null },
      liquidity_sweeps: { bullish: null, bearish: null },
    },
    volatility_ranges: {
      horizon_days: 20,
      annualized_volatility_pct: 18.5,
      expected_1sigma_move_inr: 180.0,
      bands: [{ label: '±0.5σ Central Volatility Band', type: 'neutral', low: 3410.0, high: 3590.0 }],
      note: 'Symmetric dispersion band.',
    },
    fundamentals: { pe_ratio: 26.0, pb_ratio: 10.0, roe_pct: 38.0, roce_pct: null, debt_to_equity: 0.05 },
    derivatives_and_flows: { pcr: null, delivery_pct: null, india_vix: 13.2 },
    peer_comparison: { industry: 'IT', status: 'ok', peers: [], medians: {}, relative: {} },
    risk_flags: { flags: [], active_count: 0, verified_count: 2, total_checks: 4 },
    data_as_of: { price_ohlcv: { as_of: '2026-12-05T10:00:00Z', source: 'yfinance', status: 'ok', cached: false } },
    reference_levels: {
      entry_range: '₹3,300.00 – ₹3,500.00',
      support_basis: '20-Day Lower Bollinger Band',
      stop_loss: 3277.5,
      stop_loss_display: '₹3,277.50',
      stop_basis: '0.5× ATR(14) below reference support',
      target_1_display: '₹3,600.00',
      target_1_basis: '20-Day Upper Bollinger Band',
      target_1_rr: 0.45,
      target_2_display: '₹4,000.00',
      target_2_basis: '52-Week High Resistance',
      target_2_rr: 2.25,
      risk_per_share: 222.5,
      risk_reward_ratio: 2.25,
      risk_reward: '1 : 2.25',
    },
    assessment: { label: 'FAVORABLE ALIGNMENT', summary: `${ticker} summary.` },
    ai_explanation: { text: `${ticker} setup score is 77/100.`, mode: 'deterministic_fallback' },
    snapshot: { persisted: true, snapshot_id: 1, backend: 'sqlite' },
  };
}

describe('Key End-to-End UI Flows', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(apiClient, 'fetchMethodology').mockResolvedValue({
      pillar_weights: { technical: 0.35, fundamental: 0.3, sentiment: 0.2, risk_reward: 0.15 },
      missing_data_policy: 'Excluded',
      implemented_indicators: ['EMA'],
      data_sources_and_terms: ['Yahoo Finance'],
      disclaimer: 'Educational only.',
    });
    vi.spyOn(apiClient, 'fetchBacktests').mockResolvedValue({ success: true, runs: [] });
    vi.spyOn(apiClient, 'fetchWatchlist').mockResolvedValue({ success: true, items: [] });
    vi.spyOn(apiClient, 'fetchAlerts').mockResolvedValue({ success: true, rules: [], events: [] });
    vi.spyOn(apiClient, 'fetchStockAnalysis').mockImplementation(async (sym) => makeAnalysis(sym));
  });

  it('loads default ticker, searches new ticker, and switches tabs', async () => {
    render(<StockIntelligencePage initialTicker="RELIANCE" />);

    await waitFor(() => {
      expect(screen.getByText(/RELIANCE Limited/i)).toBeInTheDocument();
    });

    const input = screen.getByLabelText(/Indian Stock Symbol/i);
    fireEvent.change(input, { target: { value: 'TCS' } });
    fireEvent.submit(input.closest('form'));

    await waitFor(() => {
      expect(screen.getByText(/TCS Limited/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('tab', { name: /Watchlist/i }));
    await waitFor(() => {
      expect(screen.getByText(/Watchlist is empty/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('tab', { name: /Methodology/i }));
    await waitFor(() => {
      expect(screen.getByText(/Scoring Weights & Missing-Data Policy/i)).toBeInTheDocument();
    });
  });

  it('authenticates via AuthModal and stores nivmantra_token', async () => {
    vi.spyOn(apiClient, 'loginUser').mockResolvedValue({
      success: true,
      access_token: 'jwt_tok_123',
      user: { id: '7', email: 'meet@example.com', name: 'Meet' },
    });

    render(<StockIntelligencePage initialTicker="RELIANCE" />);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Sign In/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Sign In/i }));
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: 'meet@example.com' } });
    fireEvent.change(screen.getByLabelText(/Password/i), { target: { value: 'secret123' } });
    fireEvent.click(screen.getAllByRole('button', { name: /Sign In/i }).at(-1));

    await waitFor(() => {
      expect(window.localStorage.getItem('nivmantra_token')).toBe('jwt_tok_123');
      expect(screen.getByRole('button', { name: /Meet/i })).toBeInTheDocument();
    });
  });
});
