# Stock Intelligence — India Edition (NSE & BSE)

An educational technical and fundamental setup analyzer + look-ahead-free Nifty 500 backtester for Indian equities, built with **FastAPI**, **SQLAlchemy / PostgreSQL**, and a modular **React + Vite + Tailwind CSS (ES6+)** frontend.

> **Educational Tool Only:** Setup scores, dispersion bands, and backtest metrics are computed strictly from historical OHLCV data and available public ratios. Not SEBI-registered investment advice.

---

## Project Structure

```text
stock-alpha-terminal-india/
├── backend/
│   ├── server.py              # FastAPI REST endpoints (/api/stock/{ticker}, /api/backtest, /api/methodology) + /terminal dist
│   ├── scoring_config.py      # Single centralized config for all weights, thresholds, and backtest defaults
│   ├── quant_engine.py        # Indicators (Wilder RSI, EMA, MACD, BB, ATR), SMC signals & volatility ranges
│   ├── data_fetcher.py        # Orchestrator: providers, data_as_of metadata, snapshot persistence
│   ├── backtest/
│   │   ├── data/ind_nifty500list.csv  # Official NSE Nifty 500 constituent list
│   │   ├── universe.py        # Nifty 500 symbol loader
│   │   └── engine.py          # Causal t-close -> t+1-open Nifty 500 backtester vs Nifty 50 (^NSEI)
│   ├── infra/
│   │   ├── cache.py           # TTLCache + optional RedisCache
│   │   └── resilience.py      # Exponential backoff retries & token-bucket rate limiter
│   ├── providers/             # PriceProvider, FundamentalsProvider, DerivativesProvider
│   └── db/                    # SQLAlchemy models & SnapshotRepository (PostgreSQL / SQLite)
├── frontend/                  # Modular React 18 + Vite + Tailwind CSS v4 (ES6+)
│   ├── vite.config.js         # Proxies /api -> http://localhost:8000; builds to dist/ (base: /terminal/)
│   ├── index.html
│   └── src/
│       ├── api/client.js      # Single API client with AbortController cancellation
│       ├── hooks/             # useStockAnalysis, useMethodology, useBacktester
│       ├── pages/             # StockIntelligencePage.jsx
│       ├── components/        # Modular UI components + __tests__/
│       └── utils/             # Pure display formatters (no scoring logic)
├── tests/                     # Python unit & FastAPI integration tests
└── requirements.txt
```

---

## Frontend Component Tree

```mermaid
flowchart TD
    Main["main.jsx"] --> App["App.jsx"]
    App --> Page["StockIntelligencePage.jsx"]

    Page --> Disclaimer["Educational Disclaimer Banner"]
    Page --> SearchBar["SearchBar.jsx"]
    SearchBar --> DataStatusBadge["DataStatusBadge.jsx"]

    Page --> StockHeader["StockHeader.jsx (Copy / CSV / PDF / Auth)"]
    Page --> ScoreGauge["ScoreGauge.jsx (Hero + Confidence Bar)"]
    ScoreGauge --> HeroScoreGauge["HeroScoreGauge"]
    ScoreGauge --> SubTech["SubGauge (Technical)"]
    ScoreGauge --> SubFund["SubGauge (Fundamental)"]
    ScoreGauge --> SubSent["SubGauge (Sentiment & Flows)"]

    Page --> Chart["CandlestickChart.jsx (TradingView Lightweight Charts)"]
    Page --> Tabs["InsightsTabsPanel.jsx"]
    Tabs --> TechnicalPanel["TechnicalPanel.jsx (Classical + SMC)"]
    Tabs --> FundamentalsTable["FundamentalsTable.jsx (Metrics + Nifty 500 Peers)"]
    Tabs --> DerivativesView["Derivatives, VIX & Flows view"]
    Tabs --> GovernanceView["Governance, Risk Flags & Factor Attribution view"]
    Tabs --> WatchlistPanel["WatchlistPanel.jsx"]
    Tabs --> ComparisonView["ComparisonView.jsx"]
    Tabs --> ScreenerPanel["ScreenerPanel.jsx"]
    Tabs --> PortfolioPanel["PortfolioPanel.jsx (Holdings Scoring + Weak Flags)"]
    Tabs --> AlertsPanel["AlertsPanel.jsx (Score Change & Stop Breach)"]
    Tabs --> BacktestPanel["BacktestPanel.jsx (Nifty 500 vs ^NSEI)"]
    Tabs --> MethodologyView["Methodology & Limitations view"]

    Page --> TradePlanCard["TradePlanCard.jsx (Reference Levels)"]
    TradePlanCard --> ScenarioCards["ScenarioCards.jsx (20d Volatility Dispersion)"]
    Page --> PositionSizer["PositionSizer.jsx (1.5% INR Risk Calculator)"]
    Page --> VerdictCard["VerdictCard.jsx (Grounded Summary & Attribution)"]
    Page --> AuthModal["AuthModal.jsx (NivMantra JWT Auth)"]
    Page --> Toast["Toast.jsx"]

    TechnicalPanel -.-> PanelState["PanelState.jsx (Loading / Empty / Error / UnavailableValue)"]
    FundamentalsTable -.-> PanelState
    ScoreGauge -.-> PanelState
    PositionSizer -.-> PanelState
```

---

## Implemented & Verified Capabilities

1. **Centralized Config & Verified Indicators (`backend/scoring_config.py`, `backend/quant_engine.py`)**
   - **Wilder RSI (14):** Fixed warm-up (indices `0..13` are `NaN`; index `14` uses the exact mean of the first 14 price changes `delta[1..14]`, verified against Wilder's textbook reference table).
   - **Trend & Momentum:** EMA (50, 200) with Golden/Death Cross detection, MACD (12, 26, 9), Bollinger Bands (20, 2σ), and Wilder ATR (14).
   - **Signals:** Bullish/Bearish Order Blocks, 3-candle Fair Value Gaps, confirmed-swing RSI Bullish/Bearish Divergence, and Liquidity Sweeps.
   - **Volatility-Derived Ranges:** 20-day dispersion bands derived from realized log-return volatility and ATR(14) with zero directional probabilities.

2. **Nifty 500 Backtester (`backend/backtest/engine.py`, `POST/GET /api/backtest`)**
   - Evaluates causal technical setup scores on bar `t` close and executes at bar `t+1` open with modeled transaction costs (`15 bps`/side) and slippage (`10 bps`/side).
   - Benchmarks daily equity against **Nifty 50 (`^NSEI`) Buy & Hold** and outputs `hit_rate_pct`, `avg_return_pct`, `total_return_pct`, `cagr_pct`, `max_drawdown_pct`, `sharpe_ratio`, and `number_of_trades`.
   - Persists runs in PostgreSQL/SQLite (`backtest_runs`) and explicitly notes **survivorship bias**, exclusion of historical fundamentals (to avoid look-ahead bias), and flat execution assumptions.

3. **Insight Layer (`backend/insights/`)**
   - **Factor-Level Explainability:** Breaks down every factor's signed impact (`weighted_delta`) relative to a neutral 50 baseline (`raised_by`, `lowered_by`, `excluded`).
   - **Sector / Peer Comparison (`peer_comparison.py`):** Matches same-industry Nifty 500 peers and computes median P/E, P/B, ROE %, and ROCE % (when exposed; `null` otherwise).
   - **Risk Flags (`risk_flags.py`):** Evaluates High Promoter Pledge, Rising / Elevated Debt (YoY balance-sheet Total Debt & D/E), Low Liquidity (20-day avg daily turnover), and Upcoming Earnings (within 14 days).
   - **Groq Grounded Explainer (`groq_explainer.py`):** Prompts Groq strictly with computed JSON and runs a deterministic numeric grounding validator that rejects/regenerates any draft introducing unsupported figures, falling back to a grounded template when needed.

4. **React + Vite + Tailwind Frontend (`frontend/`)**
   - Single API client module (`src/api/client.js`) with `AbortController` request cancellation; Vite proxies `/api` to `http://localhost:8000` in dev mode.
   - Production bundle (`frontend/dist`) is served by FastAPI at `/terminal`.
   - Explicit loading, empty, error, and `"Data unavailable"` states across every panel with zero `innerHTML`, zero `document.getElementById`, and zero client-side scoring or fallback fabrication.

---

## Running Backend & Frontend

### 1. Environment Configuration
```bash
cp .env.example .env
# Edit .env: set JWT_SECRET_KEY (required when APP_ENV=production), CORS_ORIGINS, DATABASE_URL, etc.
```

### 2. Docker Compose (PostgreSQL + Redis + FastAPI + Vite)
```bash
docker compose up --build
# Frontend dev server: http://localhost:5173
# FastAPI backend & Swagger docs: http://localhost:8000/docs
```

### 3. Local Manual Setup
```bash
pip install -r requirements.txt
python -m uvicorn backend.server:app --host 0.0.0.0 --port 8000 --reload
```

```bash
cd frontend
npm install
npm run dev
```

Production build (served by FastAPI at `http://localhost:8000/terminal/`):
```bash
cd frontend
npm run build
```

---

## Running Tests

```bash
# Backend pytest suite (unit, provider, backtester, auth, security & API tests)
pytest -v

# Frontend React component & key UI flow tests (Vitest + React Testing Library)
cd frontend && npm test
```
