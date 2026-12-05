import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import ScoreGauge, { HeroScoreGauge, SubGauge } from '../ScoreGauge.jsx';
import PositionSizer from '../PositionSizer.jsx';
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../PanelState.jsx';
import StockIntelligencePage from '../../pages/StockIntelligencePage.jsx';
import * as apiClient from '../../api/client.js';

const SAMPLE_ANALYSIS = {
  ticker: 'INFY',
  symbol: 'INFY.NS',
  company_name: 'Infosys Limited',
  sector: 'Information Technology',
  cmp: 1600.0,
  price_change: 25.0,
  pct_change: 1.59,
  is_positive: true,
  '52w_high': 1850.0,
  '52w_low': 1350.0,
  candle_count: 250,
  quant_scores: {
    technical: 78.0,
    fundamental: 82.5,
    sentiment: null,
    risk_reward: 75.0,
    overall: 79,
    setup_label: 'FAVORABLE ALIGNMENT',
    effective_weights: {
      technical: 0.4375,
      fundamental: 0.375,
      sentiment: 0.0,
      risk_reward: 0.1875,
    },
    explainability: {
      baseline_neutral: 50.0,
      raised_by: [{ key: 'ema200', label: '200-Day EMA Trend', raw_value: 1450.0, factor_score: 85.0, weighted_delta: 5.36 }],
      lowered_by: [],
      excluded: ['promoter_pledge', 'pcr', 'delivery_pct'],
    },
    confidence: {
      score_pct: 76,
      label: 'MODERATE',
      factors_available: 8,
      factors_total: 11,
      missing_factors: ['promoter_pledge', 'pcr', 'delivery_pct'],
    },
  },
  technicals: {
    ema50: 1550.0,
    ema200: 1450.0,
    ema_crosses: { regime: 'golden_cross_regime', recent_cross: null, bars_ago: null },
    rsi: 54.2,
    rsi_divergence: { bullish: null, bearish: null },
    macd: 12.1,
    macd_signal: 9.8,
    macd_hist: 2.3,
    bb_upper: 1680.0,
    bb_lower: 1480.0,
    atr_14: 28.0,
    order_blocks: { bullish: null, bearish: null },
    fair_value_gaps: { bullish: null, bearish: null },
    liquidity_sweeps: { bullish: null, bearish: null },
  },
  volatility_ranges: {
    horizon_days: 20,
    annualized_volatility_pct: 22.4,
    expected_1sigma_move_inr: 101.0,
    bands: [
      { label: '+0.5σ to +1.0σ Upper Volatility Band', type: 'upper', low: 1650.5, high: 1701.0 },
      { label: '±0.5σ Central Volatility Band', type: 'neutral', low: 1549.5, high: 1650.5 },
      { label: '-1.0σ to -0.5σ Lower Volatility Band', type: 'lower', low: 1499.0, high: 1549.5 },
    ],
    note: 'Symmetric 20-trading-day dispersion bands.',
  },
  fundamentals: {
    pe_ratio: 24.5,
    forward_pe: 22.1,
    peg_ratio: null,
    pb_ratio: 7.2,
    debt_to_equity: 0.08,
    roe_pct: 29.4,
    roce_pct: null,
    free_cash_flow_display: '₹22,500.0 Cr',
    market_cap_display: '₹6,60,000.0 Cr',
    promoter_holding_pct: null,
    promoter_pledge_pct: null,
  },
  derivatives_and_flows: {
    pcr: null,
    delivery_pct: null,
    india_vix: 13.5,
  },
  peer_comparison: {
    industry: 'Information Technology',
    status: 'ok',
    peers: [],
    medians: { pe_ratio: 26.0, pb_ratio: 8.0, roe_pct: 25.0, roce_pct: null },
    relative: { pe_vs_peer_pct: -5.77, pb_vs_peer_pct: -10.0, roe_vs_peer_diff_pts: 4.4, roce_vs_peer_diff_pts: null },
  },
  risk_flags: { flags: [], active_count: 0, verified_count: 2, total_checks: 4 },
  data_as_of: {
    price_ohlcv: { as_of: '2026-12-05T10:00:00Z', source: 'yfinance', status: 'ok', cached: false },
    india_vix: { as_of: '2026-12-05T10:00:00Z', source: 'yfinance (^INDIAVIX)', status: 'ok', cached: false },
  },
  reference_levels: {
    entry_range: '₹1,480.00 – ₹1,600.00',
    support_basis: '20-Day Lower Bollinger Band',
    stop_loss_display: '₹1,450.00',
    stop_basis: '0.5× ATR(14) below reference support',
    target_1_display: '₹1,680.00',
    target_1_basis: '20-Day Upper Bollinger Band',
    target_1_rr: 0.53,
    target_2_display: '₹1,850.00',
    target_2_basis: '52-Week High Resistance',
    target_2_rr: 1.67,
    risk_per_share: 150.0,
    risk_reward_ratio: 1.67,
    risk_reward: '1 : 1.67',
    note: 'Educational reference levels only.',
  },
  assessment: { label: 'FAVORABLE ALIGNMENT', summary: 'INFY shows favorable alignment.' },
  ai_explanation: { text: 'INFY setup score is 79/100 with 76% confidence.', mode: 'deterministic_fallback' },
  snapshot: { persisted: true, snapshot_id: 42, backend: 'sqlite' },
};

describe('ScoreGauge', () => {
  it('renders accessible progressbars and unavailable state for missing sentiment pillar', () => {
    render(<ScoreGauge data={SAMPLE_ANALYSIS} loading={false} />);

    const heroGauge = screen.getByRole('progressbar', { name: /Composite Setup Score/i });
    expect(heroGauge).toHaveAttribute('aria-valuenow', '79');
    expect(screen.getByText('FAVORABLE ALIGNMENT')).toBeInTheDocument();
    expect(screen.getByText(/76% \(MODERATE\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Data unavailable \(excluded · 0% wt\)/i)).toBeInTheDocument();

    const sentGauge = screen.getByRole('progressbar', { name: /Sentiment & Flows score/i });
    expect(sentGauge).toHaveAttribute('aria-valuetext', 'Data unavailable');
  });

  it('renders loading and empty states cleanly', () => {
    const { rerender } = render(<ScoreGauge data={null} loading={true} />);
    expect(screen.getByRole('status')).toHaveTextContent(/Computing setup score/i);

    rerender(<ScoreGauge data={null} loading={false} />);
    expect(screen.getByText(/Setup score unavailable/i)).toBeInTheDocument();
  });

  it('handles null score on standalone HeroScoreGauge and SubGauge', () => {
    render(
      <>
        <HeroScoreGauge score={null} label="Hero" />
        <SubGauge title="Sentiment" score={null} badgeText="UNAVAILABLE" detail="No feed" />
      </>
    );
    expect(screen.getByRole('progressbar', { name: 'Hero' })).toHaveAttribute('aria-valuetext', 'Data unavailable');
    expect(screen.getByRole('progressbar', { name: 'Sentiment score' })).toHaveAttribute('aria-valuetext', 'Data unavailable');
  });
});

describe('PositionSizer', () => {
  it('computes 1.5% risk budget share count dynamically from capital input', () => {
    render(<PositionSizer data={SAMPLE_ANALYSIS} loading={false} />);

    // Default capital = 500000 -> 1.5% = 7500 -> 7500 / 150 = 50 shares
    expect(screen.getByTestId('position-sizer-output')).toHaveTextContent('50 Shares');

    const input = screen.getByLabelText(/Educational Position Sizer \(INR\)/i);
    fireEvent.change(input, { target: { value: '1000000' } });
    // 1.5% of 1,000,000 = 15,000 -> 15000 / 150 = 100 shares
    expect(screen.getByTestId('position-sizer-output')).toHaveTextContent('100 Shares');
  });

  it('shows unavailable message when risk_per_share is missing and validates zero capital', () => {
    const noStopData = {
      ...SAMPLE_ANALYSIS,
      reference_levels: { ...SAMPLE_ANALYSIS.reference_levels, risk_per_share: null },
    };
    const { rerender } = render(<PositionSizer data={noStopData} loading={false} />);
    expect(screen.getByText(/Reference invalidation level unavailable for sizing/i)).toBeInTheDocument();

    rerender(<PositionSizer data={SAMPLE_ANALYSIS} loading={false} />);
    const input = screen.getByLabelText(/Educational Position Sizer \(INR\)/i);
    fireEvent.change(input, { target: { value: '0' } });
    expect(screen.getByText(/Enter a positive capital amount/i)).toBeInTheDocument();
  });
});

describe('Error and Empty states', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders ErrorPanel retry action and EmptyPanel/LoadingPanel', () => {
    const onRetry = vi.fn();
    render(
      <>
        <LoadingPanel message="Fetching..." />
        <EmptyPanel title="Nothing yet" description="Pick a ticker." />
        <ErrorPanel message="Backend down" onRetry={onRetry} />
      </>
    );
    expect(screen.getByText('Fetching...')).toBeInTheDocument();
    expect(screen.getByText('Nothing yet')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Backend down');

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('displays error banner and empty state on StockIntelligencePage when API fails or initialTicker is empty', async () => {
    vi.spyOn(apiClient, 'fetchMethodology').mockResolvedValue({
      pillar_weights: { technical: 0.35, fundamental: 0.3, sentiment: 0.2, risk_reward: 0.15 },
      missing_data_policy: 'Excluded',
      implemented_indicators: [],
      data_sources_and_terms: [],
      disclaimer: 'Educational only.',
    });
    vi.spyOn(apiClient, 'fetchBacktests').mockResolvedValue({ success: true, runs: [] });
    vi.spyOn(apiClient, 'fetchStockAnalysis').mockRejectedValue(new Error('Connection refused'));

    render(<StockIntelligencePage initialTicker="RELIANCE" />);

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/Connection refused/i);
    });
    expect(screen.getByText('BACKEND / DATA ERROR')).toBeInTheDocument();
  });

  it('renders EmptyPanel when initialTicker is empty', async () => {
    vi.spyOn(apiClient, 'fetchMethodology').mockResolvedValue({
      pillar_weights: { technical: 0.35, fundamental: 0.3, sentiment: 0.2, risk_reward: 0.15 },
      missing_data_policy: 'Excluded',
      implemented_indicators: [],
      data_sources_and_terms: [],
      disclaimer: 'Educational only.',
    });
    vi.spyOn(apiClient, 'fetchBacktests').mockResolvedValue({ success: true, runs: [] });

    render(<StockIntelligencePage initialTicker="" />);

    await waitFor(() => {
      expect(screen.getByText('No symbol selected')).toBeInTheDocument();
    });
  });
});


import CandlestickChart from '../CandlestickChart.jsx';
import PortfolioPanel from '../PortfolioPanel.jsx';
import { buildCsvString } from '../../utils/exportReport.js';

vi.mock('lightweight-charts', () => {
  const seriesMock = {
    setData: vi.fn(),
    createPriceLine: vi.fn(),
  };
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

describe('Phase 4 Product Features', () => {
  it('renders CandlestickChart with layer toggles and handles empty candles', () => {
    const chartData = {
      ...SAMPLE_ANALYSIS,
      chart_series: {
        candles: [
          { time: '2026-12-04', open: 1580, high: 1605, low: 1575, close: 1600, volume: 100000 },
        ],
        ema50: [{ time: '2026-12-04', value: 1550 }],
        ema200: [{ time: '2026-12-04', value: 1450 }],
      },
    };
    const { rerender } = render(<CandlestickChart data={chartData} loading={false} />);
    expect(screen.getByTestId('lightweight-candlestick-container')).toBeInTheDocument();
    expect(screen.getByLabelText('EMA 50/200')).toBeChecked();

    rerender(<CandlestickChart data={null} loading={false} />);
    expect(screen.getByText(/Candlestick chart unavailable/i)).toBeInTheDocument();
  });

  it('renders PortfolioPanel weak holding flags and CSV escaping', async () => {
    vi.spyOn(apiClient, 'fetchScoredPortfolio').mockResolvedValue({
      success: true,
      data: {
        total_invested: 10000,
        total_market_value: 9200,
        total_unrealized_pnl: -800,
        total_unrealized_pnl_pct: -8.0,
        weighted_setup_score: 42.0,
        weak_count: 1,
        holdings: [
          {
            id: 1,
            ticker: 'WEAKCO',
            quantity: 10,
            avg_buy_price: 1000,
            cmp: 920,
            unrealized_pnl: -800,
            unrealized_pnl_pct: -8.0,
            weight_pct: 100,
            setup_score: 42,
            is_weak: true,
            weak_reasons: ['Weak setup score (42/100 < 55)'],
          },
        ],
      },
    });

    render(<PortfolioPanel authKey="demo_user_101" />);
    await waitFor(() => {
      expect(screen.getByText('WEAK HOLDING')).toBeInTheDocument();
    });
    expect(screen.getByText(/Weak setup score \(42\/100 < 55\)/i)).toBeInTheDocument();

    const csv = buildCsvString(['Ticker', 'Note'], [['INFY', 'Hello, "world"']]);
    expect(csv).toBe('Ticker,Note\r\nINFY,"Hello, ""world"""');
  });
});
