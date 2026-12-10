<div align="center">

# 📈 Stock Intelligence — India Edition

**An educational technical + fundamental setup analyzer and look-ahead-free Nifty 500 backtester for Indian equities (NSE & BSE).**

[![Live Demo](https://img.shields.io/badge/Live_Demo-Render-46E3B7?logo=render&logoColor=white)](https://stock-analyser-r73i.onrender.com/terminal/)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-4-06B6D4?logo=tailwindcss&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

[**🚀 Live Demo**](https://stock-analyser-r73i.onrender.com/terminal/) ·
[Features](#-features) ·
[Quick Start](#-quick-start) ·
[API Reference](#-api-reference) ·
[Scoring Methodology](#-scoring-methodology) ·
[Contributing](#-contributing)

</div>

> [!WARNING]
> **Educational tool only — not investment advice.** Setup scores, volatility dispersion bands, and backtest metrics are computed strictly from historical OHLCV data and publicly available ratios. This project is **not SEBI-registered investment advice** and must not be used as the sole basis for any trading or investment decision. Past performance and simulated results do not guarantee future outcomes.

---

## 📑 Table of Contents

- [Overview](#-overview)
- [Live Demo](#-live-demo)
- [Features](#-features)
- [Tech Stack](#-tech-stack)
- [Architecture](#-architecture)
- [Project Structure](#-project-structure)
- [Quick Start](#-quick-start) — get the code and run it locally
  - [Prerequisites](#prerequisites)
  - [1. Get the code](#1-get-the-code)
  - [2. Configure environment](#2-configure-environment)
  - [3a. Run with Docker Compose](#3a-option-a--docker-compose-recommended-full-stack)
  - [3b. Run manually](#3b-option-b--manual-setup-no-docker)
  - [3c. Single-server production build](#3c-option-c--single-server-production-build)
  - [Windows shortcut](#windows-shortcut)
- [Configuration Reference](#-configuration-reference)
- [Using the Terminal](#-using-the-terminal)
- [API Reference](#-api-reference)
- [Scoring Methodology](#-scoring-methodology)
- [Backtesting Methodology](#-backtesting-methodology)
- [Data Sources & Provenance](#-data-sources--provenance)
- [Testing & CI](#-testing--ci)
- [Deployment](#-deployment)
- [Security](#-security)
- [Troubleshooting](#-troubleshooting)
- [Known Limitations](#-known-limitations)
- [Roadmap Ideas](#-roadmap-ideas)
- [Contributing](#-contributing)
- [License](#-license)
- [Author](#-author)
- [Disclaimer](#-disclaimer)

---

## 🔎 Overview

**Stock Intelligence — India Edition** is a full-stack research terminal for Indian equities. Type an NSE ticker (e.g. `RELIANCE`, `TCS`, `HDFCBANK`) and the app returns:

- a transparent **0–100 setup score** broken into Technical, Fundamental, Sentiment & Flows, and Risk/Reward pillars,
- **classical and Smart-Money-Concept (SMC) signals** on an interactive candlestick chart,
- **volatility-derived 20-day dispersion bands** (deliberately *without* directional probabilities),
- **reference trade levels** and an INR **position-size calculator**,
- **risk flags** (promoter pledge, debt, liquidity, upcoming earnings),
- **peer comparison** against same-industry Nifty 500 constituents,
- a **grounded AI explanation** (optional, via Groq) whose every number is validated against the computed data,
- and a **causal Nifty 500 backtester** benchmarked against Nifty 50 buy-and-hold.

Design principles:

| Principle | What it means in practice |
|---|---|
| **Single source of truth** | Every weight, threshold, and backtest default lives in [`backend/scoring_config.py`](backend/scoring_config.py). The frontend performs **no** scoring. |
| **No fabricated data** | If a field can't be fetched, the UI shows **"Data unavailable"** with per-field provenance (source, as-of time, status) rather than a guess. |
| **No look-ahead bias** | Backtest signals are computed on bar *t* close and executed at bar *t+1* open; historical fundamentals are excluded. |
| **Explainable** | Every factor's signed contribution to the score is reported (`raised_by`, `lowered_by`, `excluded`). |
| **Grounded AI** | LLM text is validated by a deterministic numeric grounding check; unsupported figures are rejected and a template fallback is used. |

---

## 🌐 Live Demo

**👉 https://stock-analyser-r73i.onrender.com/terminal/**

> The demo is hosted on Render. If the service has been idle it may take a short while to wake up on the first request (typical for free-tier hosting), and market-data availability depends on the upstream providers. Try tickers such as `RELIANCE`, `TCS`, `INFY`, `HDFCBANK`, or `ITC`.

---

## ✨ Features

### Analysis engine
- **Verified indicators** — Wilder RSI(14) (warm-up verified against Wilder's reference table), EMA 50/200 with Golden/Death Cross detection, MACD (12, 26, 9), Bollinger Bands (20, 2σ), Wilder ATR(14).
- **Smart-Money-Concept signals** — Bullish/Bearish Order Blocks, 3-candle Fair Value Gaps, confirmed-swing RSI Bullish/Bearish Divergence, and Liquidity Sweeps.
- **Composite setup score (0–100)** with a confidence bar and a classification (Favorable / Constructive / Neutral / Cautious / otherwise).
- **Factor-level explainability** — signed `weighted_delta` of each factor relative to a neutral 50 baseline.
- **Volatility dispersion bands** — 20-day ranges from realized log-return volatility and ATR(14), with **zero directional probabilities**.
- **Reference trade levels** — ATR-based stop and targets, plus a **position sizer** (1.5% INR risk model).

### Insight layer
- **Peer / sector comparison** — median P/E, P/B, ROE %, ROCE % across up to 5 same-industry Nifty 500 peers (`null` when not exposed by the provider).
- **Risk flags** — High Promoter Pledge, Rising/Elevated Debt (YoY total debt and D/E), Low Liquidity (20-day average daily turnover), Upcoming Earnings (within 14 days).
- **Groq grounded explainer** *(optional)* — LLM summary constrained to the computed JSON, with deterministic numeric validation and automatic regeneration/fallback.
- **Derivatives, India VIX & flows view** — Put-Call Ratio and delivery % when feeds are configured.

### Productivity tools
- **Watchlist**, **multi-stock comparison** (up to 4 tickers), and a **screener** (min score, sector, max P/E, max D/E, exclude high-risk).
- **Portfolio holdings scoring** with weak-holding flags.
- **Alerts** — score-change and stop-breach rules, evaluated on demand and on each analysis.
- **Exports** — copy summary, CSV, and PDF report from the stock header.
- **JWT authentication** — sign up / log in to persist your watchlist, holdings, and alerts per user.
- **Methodology & Limitations** page served live from `/api/methodology`.

### Engineering
- Pluggable **data providers** (Yahoo Finance by default; optional Upstox and official NSE files).
- **Caching** — in-memory TTL cache with optional Redis backend.
- **Resilience** — exponential-backoff retries and a token-bucket rate limiter.
- **Persistence** — SQLAlchemy with SQLite fallback or PostgreSQL; analysis snapshots and backtest runs are stored.
- **Structured request logging** with request IDs, consistent JSON error envelopes.
- Backend **pytest** suite and frontend **Vitest + React Testing Library** tests, wired into **GitHub Actions** CI.
- Multi-stage **Dockerfile** (non-root runtime) and a full **docker-compose** dev stack.

---

## 🧰 Tech Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic |
| **Data & Quant** | pandas, NumPy, yfinance, requests |
| **Persistence** | SQLAlchemy 2.x, SQLite (default) or PostgreSQL (`psycopg`) |
| **Cache** | In-memory TTL cache, optional Redis |
| **AI (optional)** | Groq API (`groq` SDK) |
| **Frontend** | React 18, Vite 6, Tailwind CSS v4, Lucide icons |
| **Charts** | TradingView [Lightweight Charts](https://github.com/tradingview/lightweight-charts) v5 |
| **Testing** | pytest · Vitest · React Testing Library · jsdom |
| **DevOps** | Docker (multi-stage), Docker Compose, GitHub Actions |

---

## 🏗 Architecture

```mermaid
flowchart LR
    U["Browser<br/>React + Vite + Tailwind"] -->|"/api/*"| API["FastAPI<br/>backend/server.py"]
    API --> SVC["Product Service<br/>+ Data Fetcher"]
    SVC --> QE["Quant Engine<br/>indicators · SMC · scoring"]
    SVC --> INS["Insights<br/>peers · risk flags · Groq explainer"]
    SVC --> BT["Nifty 500 Backtester"]
    SVC --> CACHE[("Cache<br/>TTL memory / Redis")]
    SVC --> DB[("SQLAlchemy<br/>SQLite / PostgreSQL")]
    SVC --> PROV["Providers"]
    PROV --> YF["Yahoo Finance"]
    PROV --> DAL["DalalOS REST API (optional)"]
    PROV --> UP["Upstox (optional fallback)"]
    PROV --> NSE["Official NSE files (optional fallback)"]
    INS -.-> GROQ["Groq LLM (optional)"]
    API -->|"serves frontend/dist at /terminal"| U
```

In production, FastAPI serves both the REST API (`/api/*`) and the built React bundle (`/terminal/`) from one process. In development, the Vite dev server (port `5173`) proxies `/api` to the FastAPI backend (port `8000`).

---

## 📂 Project Structure

```text
Stock_analyser/
├── backend/
│   ├── server.py              # FastAPI app: REST endpoints + serves frontend/dist at /terminal
│   ├── settings.py            # Environment-driven settings (.env), CORS & JWT secret handling
│   ├── scoring_config.py      # Central config: weights, thresholds, backtest defaults
│   ├── quant_engine.py        # Indicators (RSI, EMA, MACD, BB, ATR), SMC signals, volatility ranges
│   ├── data_fetcher.py        # Orchestrator: providers, data_as_of metadata, snapshot persistence
│   ├── product_service.py     # Watchlist, compare, screener, portfolio & alert logic
│   ├── auth.py                # PBKDF2 password hashing + HS256 JWT auth
│   ├── backtest/
│   │   ├── engine.py          # Causal t-close → t+1-open Nifty 500 backtester vs ^NSEI
│   │   ├── universe.py        # Nifty 500 symbol loader
│   │   └── data/ind_nifty500list.csv
│   ├── insights/
│   │   ├── peer_comparison.py # Same-industry Nifty 500 peer medians
│   │   ├── risk_flags.py      # Pledge / debt / liquidity / earnings flags
│   │   └── groq_explainer.py  # Grounded LLM explanation + numeric validator
│   ├── providers/
│   │   ├── base.py            # Provider interfaces + per-field snapshot metadata
│   │   ├── dalalos_provider.py # DalalOS REST API client, shareholding/pledge/ROCE/PCR/delivery
│   │   ├── yfinance_provider.py
│   │   └── indian_feeds.py    # Composite providers, Upstox & official NSE file fallbacks
│   ├── infra/
│   │   ├── cache.py           # TTLCache + optional RedisCache
│   │   ├── resilience.py      # Backoff retries + token-bucket rate limiter
│   │   └── logging_config.py
│   └── db/
│       ├── models.py          # SQLAlchemy models
│       └── repository.py      # Snapshot / user / watchlist / holdings / alerts / backtests
├── frontend/
│   ├── vite.config.js         # Dev proxy /api → :8000; build base /terminal/
│   ├── package.json
│   └── src/
│       ├── api/client.js      # Single API client with AbortController cancellation
│       ├── hooks/             # useStockAnalysis, …
│       ├── pages/             # StockIntelligencePage.jsx
│       ├── components/        # UI components + __tests__/
│       └── utils/             # Display formatters, report export
├── tests/                     # pytest unit + FastAPI integration tests
├── .github/workflows/ci.yml   # CI: backend tests, frontend tests + build
├── Dockerfile                 # Multi-stage build (Node → Python runtime)
├── docker-compose.yml         # PostgreSQL + Redis + backend + Vite dev server
├── requirements.txt
├── .env.example
├── run_server.bat             # Windows convenience launcher
└── package.json
```

<details>
<summary><b>Frontend component tree</b></summary>

```mermaid
flowchart TD
    Main["main.jsx"] --> App["App.jsx"]
    App --> Page["StockIntelligencePage.jsx"]

    Page --> SearchBar["SearchBar.jsx"]
    SearchBar --> DataStatusBadge["DataStatusBadge.jsx"]
    Page --> StockHeader["StockHeader.jsx (Copy / CSV / PDF / Auth)"]
    Page --> ScoreGauge["ScoreGauge.jsx (Hero + Confidence)"]
    Page --> Chart["CandlestickChart.jsx"]
    Page --> Tabs["InsightsTabsPanel.jsx"]
    Tabs --> TechnicalPanel["TechnicalPanel.jsx (Classical + SMC)"]
    Tabs --> FundamentalsTable["FundamentalsTable.jsx (+ peers)"]
    Tabs --> Deriv["Derivatives, VIX & Flows"]
    Tabs --> Gov["Governance, Risk Flags & Attribution"]
    Tabs --> WatchlistPanel["WatchlistPanel.jsx"]
    Tabs --> ComparisonView["ComparisonView.jsx"]
    Tabs --> ScreenerPanel["ScreenerPanel.jsx"]
    Tabs --> PortfolioPanel["PortfolioPanel.jsx"]
    Tabs --> AlertsPanel["AlertsPanel.jsx"]
    Tabs --> BacktestPanel["BacktestPanel.jsx"]
    Tabs --> Methodology["Methodology & Limitations"]
    Page --> TradePlanCard["TradePlanCard.jsx"]
    TradePlanCard --> ScenarioCards["ScenarioCards.jsx"]
    Page --> PositionSizer["PositionSizer.jsx"]
    Page --> VerdictCard["VerdictCard.jsx"]
    Page --> AuthModal["AuthModal.jsx"]
    Page --> Toast["Toast.jsx"]
```

</details>

---

## 🚀 Quick Start

### Prerequisites

| Tool | Version | Needed for |
|---|---|---|
| **Git** | any recent | cloning the repo |
| **Python** | 3.10+ (3.12 recommended — used in Docker & CI) | backend |
| **Node.js** + **npm** | 20 LTS recommended | frontend |
| **Docker** + **Docker Compose v2** | optional | one-command full stack |

You do **not** need API keys to run the app. Yahoo Finance is the default data source, and SQLite and an in-memory cache are used when `DATABASE_URL` / `REDIS_URL` are unset.

### 1. Get the code

```bash
# Clone the repository
git clone https://github.com/MeetUnadakat07/Stock_analyser.git

# Enter the project folder
cd Stock_analyser
```

Prefer not to use Git? On GitHub click **Code → Download ZIP**, extract it, and open the extracted folder in a terminal. To contribute changes later, **Fork** the repo first and clone your fork instead.

### 2. Configure environment

```bash
# macOS / Linux / Git Bash
cp .env.example .env

# Windows PowerShell
Copy-Item .env.example .env
```

The defaults in `.env` work for local development. Optionally set a stable `JWT_SECRET_KEY` (generate one with `openssl rand -hex 32`) so login sessions survive server restarts — if it's empty in development, an ephemeral per-process secret is generated. See the [Configuration Reference](#-configuration-reference).

### 3a. Option A — Docker Compose (recommended, full stack)

Starts PostgreSQL 16, Redis 7, the FastAPI backend (with auto-reload), and the Vite dev server.

```bash
docker compose up --build
```

| Service | URL |
|---|---|
| **Frontend (Vite dev server)** | http://localhost:5173 |
| **Backend API** | http://localhost:8000 |
| **Interactive API docs (Swagger)** | http://localhost:8000/docs |
| PostgreSQL | `localhost:5432` (user/pass `postgres`, db `stock_intelligence` by default) |
| Redis | `localhost:6379` |

Stop with `Ctrl+C`, and remove containers with `docker compose down` (add `-v` to also delete the database and `node_modules` volumes).

> Compose passes `JWT_SECRET_KEY`, `GROQ_API_KEY`, and `GROQ_MODEL` from your shell or from a `.env` file in the project root.

### 3b. Option B — Manual setup (no Docker)

**Backend** (terminal 1, from the project root):

```bash
# Create & activate a virtual environment
python -m venv .venv
source .venv/bin/activate          # macOS / Linux
# .venv\Scripts\activate           # Windows (cmd / PowerShell)

# Install dependencies
pip install -r requirements.txt

# Start the API with auto-reload
python -m uvicorn backend.server:app --host 0.0.0.0 --port 8000 --reload
```

Backend is now live at http://localhost:8000 (docs at http://localhost:8000/docs). With no `DATABASE_URL`, a local `stock_intelligence.db` SQLite file is created automatically.

**Frontend** (terminal 2):

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. The Vite dev server proxies `/api` requests to `http://localhost:8000`. If your backend runs elsewhere, set `VITE_API_PROXY_TARGET`, e.g.:

```bash
# macOS / Linux
VITE_API_PROXY_TARGET=http://localhost:8001 npm run dev
# Windows PowerShell
$env:VITE_API_PROXY_TARGET="http://localhost:8001"; npm run dev
```

### 3c. Option C — Single-server production build

Build the React bundle and let FastAPI serve everything from one port:

```bash
cd frontend
npm install
npm run build        # outputs frontend/dist (base path: /terminal/)
cd ..

python -m uvicorn backend.server:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000/terminal/** — this is the same setup as the live demo. (`http://localhost:8000/` redirects to `/terminal/` once `frontend/dist` exists.)

Or run the production Docker image directly:

```bash
docker build -t stock-intelligence-india .
docker run --rm -p 8000:8000 -e JWT_SECRET_KEY=$(openssl rand -hex 32) stock-intelligence-india
# → http://localhost:8000/terminal/
```

> The image sets `APP_ENV=production`, which **requires** `JWT_SECRET_KEY`; the container will refuse to start without it.

### Windows shortcut

`run_server.bat` checks for Python, installs requirements, and starts the backend with auto-reload. Note that it listens on **port 8001** (not 8000), so if you use it with the Vite dev server, run `VITE_API_PROXY_TARGET=http://localhost:8001 npm run dev` (see above) or edit the port in the script.

### Verify your install

```bash
curl http://localhost:8000/api/health
curl http://localhost:8000/api/stock/RELIANCE
```

A healthy response from `/api/health` reports the engine version, cache backend, DB backend, and active data providers.

---

## ⚙️ Configuration Reference

All configuration is via environment variables (loaded from `.env` by `python-dotenv`). See [`.env.example`](.env.example).

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `development` | `development` or `production`. In `production`, `JWT_SECRET_KEY` is mandatory. |
| `LOG_LEVEL` | `INFO` | Python logging level. |
| `CORS_ORIGINS` | localhost `5173`/`8000` (http, 127.0.0.1 + localhost) | Comma-separated allowed origins. Wildcard `*` is ignored because credentials are enabled. |
| `JWT_SECRET_KEY` | *(empty)* | HS256 signing secret. **Required in production.** In dev an ephemeral secret is generated per process. |
| `JWT_EXPIRY_HOURS` | `24` | Access-token lifetime. |
| `DATABASE_URL` | *(empty → SQLite `./stock_intelligence.db`)* | e.g. `postgresql+psycopg://postgres:postgres@localhost:5432/stock_intelligence`. |
| `REDIS_URL` | *(empty → in-memory TTL cache)* | e.g. `redis://localhost:6379/0`. |
| `GROQ_API_KEY` | *(empty)* | Enables the grounded AI explanation. Without it, a deterministic template summary is used. |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model identifier. |
| `DALALOS_API_KEY` | *(empty)* | DalalOS REST API Bearer key — populates promoter holding/pledge, ROCE %, industry peers, PCR, and delivery % (server-side only; subject to DalalOS plan & exchange redistribution limits). |
| `DALALOS_REQUESTS_PER_MIN` | `8` | DalalOS client token-bucket rate limit (Free plan allows 10 req/min; waits up to 30s instead of dropping). |
| `DALALOS_MAX_CONCURRENCY` | `2` | Maximum concurrent outbound requests to DalalOS (Free plan allows 2 concurrent). |
| `UPSTOX_ACCESS_TOKEN` | *(empty)* | Daily Upstox OAuth token — fallback Put-Call Ratio source. |
| `UPSTOX_INSTRUMENT_MAP_JSON` | *(empty)* | JSON map of symbol → Upstox instrument key, e.g. `{"RELIANCE":"NSE_EQ\|INE002A01018"}`. |
| `OFFICIAL_FEED_DIR` | *(empty)* | Directory of official NSE files (shareholding / delivery data; also checked for the Nifty 500 list). |
| `VITE_API_PROXY_TARGET` | `http://localhost:8000` | *(Frontend dev only)* where Vite proxies `/api`. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `postgres` / `postgres` / `stock_intelligence` | *(Docker Compose only)* Postgres credentials. |

> **Never commit `.env`** — it is already in `.gitignore`.

---

## 🖥 Using the Terminal

1. **Search a ticker** (NSE symbol, e.g. `RELIANCE`, `TCS`, `M&M`) or click a popular stock.
2. Read the **score gauge** and its three sub-gauges (Technical, Fundamental, Sentiment & Flows) plus the confidence bar.
3. Inspect the **candlestick chart** with overlays and SMC signals.
4. Use the **tabs** for technical detail, fundamentals & peers, derivatives/VIX/flows, governance & risk flags, watchlist, compare, screener, portfolio, alerts, backtest, and methodology.
5. Review the **Trade Plan** reference levels, **volatility scenario cards**, and the **Position Sizer** (enter capital and risk in INR).
6. **Export** the analysis as a copy-to-clipboard summary, CSV, or PDF.
7. **Sign up / log in** to save watchlists, holdings, and alerts to your account.

Every panel has explicit loading, empty, error, and **"Data unavailable"** states, and a data-status badge shows the source and freshness of the underlying data.

---

## 📡 API Reference

Base URL: `http://localhost:8000` · Interactive docs: **`/docs`** (Swagger UI).
Successful responses are wrapped as `{ "success": true, ... }`; errors return `{ "success": false, "detail": "...", "request_id": "..." }`.
🔒 = accepts a Bearer JWT (`Authorization: Bearer <token>`) to scope data to your account. It is **optional** on every 🔒 endpoint except `/api/auth/me`, which requires it; without a token, requests fall back to a shared demo-user scope.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Engine version, environment, cache/DB backends, active providers. |
| `GET` | `/api/methodology` | Live scoring configuration, methodology, and limitations. |
| `POST` | `/api/auth/signup` | Create account (`email`, `password` ≥ 6 chars, `full_name`). |
| `POST` | `/api/auth/login` | Log in, returns a JWT. |
| `GET` | `/api/auth/me` 🔒 | Current user profile. |
| `GET` | `/api/stock/{ticker}` 🔒 | Full analysis: score, signals, ranges, trade plan, fundamentals, risk flags, peers, AI explanation, triggered alerts. |
| `GET` | `/api/stock/{ticker}/history?limit=10` | Recent stored analysis snapshots (1–50). |
| `GET` | `/api/popular` | Curated ticker groups for quick access. |
| `GET` | `/api/compare?tickers=A,B,C` | Side-by-side comparison (max 4 tickers). |
| `POST` | `/api/screener` | Filter by `tickers`, `min_score`, `sector`, `max_pe`, `max_debt_to_equity`, `exclude_high_risk`. |
| `GET` / `POST` | `/api/watchlist` 🔒 | List / add a watchlist item. |
| `DELETE` | `/api/watchlist/{ticker}` 🔒 | Remove a watchlist item. |
| `GET` / `POST` | `/api/portfolio/holdings` 🔒 | List / add holdings (`ticker`, `quantity`, `avg_buy_price`). |
| `DELETE` | `/api/portfolio/holdings/{holding_id}` 🔒 | Remove a holding. |
| `GET` | `/api/portfolio/scored` 🔒 | Holdings scored with weak-holding flags. |
| `GET` / `POST` | `/api/alerts` 🔒 | List / create alert rules (`score_change` or `stop_breach`). |
| `DELETE` | `/api/alerts/{rule_id}` 🔒 | Delete an alert rule. |
| `POST` | `/api/alerts/evaluate` 🔒 | Evaluate all of your alert rules now. |
| `POST` | `/api/backtest` | Run the Nifty 500 backtest (parameters below). |
| `GET` | `/api/backtest?limit=5` | Recent stored backtest runs (1–20). |

**Example — analyze a stock**

```bash
curl http://localhost:8000/api/stock/TCS
```

**Example — run a backtest**

```bash
curl -X POST http://localhost:8000/api/backtest \
  -H "Content-Type: application/json" \
  -d '{"years": 3, "max_symbols": 50, "max_positions": 10, "entry_score_threshold": 70}'
```

**Backtest parameters**

| Field | Default | Allowed range |
|---|---|---|
| `years` | 5 | 3 – 5 |
| `max_symbols` | all (Nifty 500) | 5 – 500 |
| `initial_capital` | 1,000,000 | > 0 |
| `max_positions` | 10 | 1 – 50 |
| `entry_score_threshold` | 70 | 0 – 100 |
| `exit_score_threshold` | 45 | 0 – 100 |
| `max_holding_days` | 25 | 1 – 252 |
| `cost_bps` | 15 | 0 – 200 |
| `slippage_bps` | 10 | 0 – 200 |

> ⏱ Full-universe backtests download many price histories and can take a long time. Start with a small `max_symbols` (e.g. 25–50) when experimenting.

**Example — screener**

```bash
curl -X POST http://localhost:8000/api/screener \
  -H "Content-Type: application/json" \
  -d '{"tickers": ["RELIANCE","TCS","INFY","HDFCBANK"], "min_score": 55, "exclude_high_risk": true}'
```

---

## 🧮 Scoring Methodology

The composite score is a weighted blend of four pillars. All weights below are defaults from [`backend/scoring_config.py`](backend/scoring_config.py) and are also exposed live at `/api/methodology`.

| Pillar | Weight | Factors (weight inside pillar) |
|---|---|---|
| **Technical** | 35% | EMA200 position (35%) · EMA50 position (25%) · RSI (25%) · MACD (15%) |
| **Fundamental** | 30% | ROE (20%) · ROCE (20%) · Debt/Equity (25%) · P/E (20%) · Promoter pledge (15%) |
| **Sentiment & Flows** | 20% | Put-Call Ratio (50%) · Delivery % (50%) |
| **Risk / Reward** | 15% | Reference-level risk-reward ratio (100%) |

**Setup classification thresholds:** Favorable ≥ 75 · Constructive ≥ 55 · Neutral ≥ 45 · Cautious ≥ 30 · below that is the weakest tier.
**Confidence thresholds:** High ≥ 85 · Moderate ≥ 60 (based on data coverage/agreement).

Factors whose data is unavailable are **excluded and reported** — not silently defaulted — and each factor's signed impact versus a neutral 50 baseline is returned in the response. To tune the model, edit `scoring_config.py`; no other file needs to change.

**Indicator parameters:** EMA 50/200 · RSI 14 · MACD 12/26/9 · Bollinger 20 / 2σ · ATR 14 · 252 trading days/year.
**Reference levels:** ATR-based stop (0.5× ATR buffer) with targets at 2.0× and 3.5× ATR; 20-day volatility horizon.
**Risk-flag thresholds:** pledge ≥ 10% (medium) / ≥ 20% (high); D/E ≥ 1.0 / ≥ 1.5; debt growth ≥ 15% YoY; 20-day turnover below ₹5 Cr / ₹1 Cr per day; earnings within 14 days.

---

## 🧪 Backtesting Methodology

The backtester (`backend/backtest/engine.py`) is designed to avoid common pitfalls:

- **Universe:** NSE Nifty 500 constituents (`backend/backtest/data/ind_nifty500list.csv`).
- **Causal execution:** technical setup scores are computed on bar *t* close; orders fill at bar *t+1* **open**.
- **Costs modeled:** 15 bps/side transaction cost + 10 bps/side slippage (configurable).
- **Entries/exits:** score ≥ 70 to enter, score ≤ 45 or 25-day max holding or 2×ATR stop to exit; up to 10 concurrent positions (all configurable).
- **Benchmark:** Nifty 50 (`^NSEI`) buy-and-hold.
- **Outputs:** `hit_rate_pct`, `avg_return_pct`, `total_return_pct`, `cagr_pct`, `max_drawdown_pct`, `sharpe_ratio`, `number_of_trades`, plus daily equity curve vs. benchmark.
- **Persistence:** each run is stored in the `backtest_runs` table.
- **Declared caveats:** survivorship bias (today's constituents are used), historical fundamentals excluded (they'd introduce look-ahead bias), and simplified flat execution assumptions.

---

## 🗂 Data Sources & Provenance

| Data | Default source | Optional upgrade |
|---|---|---|
| Daily OHLCV prices | Yahoo Finance (`yfinance`) | — |
| Fundamentals (ROE, D/E, P/E, etc.) | Yahoo Finance | — |
| ROCE % & Industry Peers | Unavailable unless configured | **DalalOS** (`DALALOS_API_KEY`) or Nifty 500 CSV + Yahoo fallback |
| India VIX | Yahoo Finance | — |
| Put-Call Ratio | Unavailable unless configured | **DalalOS** (`DALALOS_API_KEY`) or **Upstox** (`UPSTOX_ACCESS_TOKEN`) |
| Promoter holding, pledge, delivery % | Unavailable unless configured | **DalalOS** (`DALALOS_API_KEY`) or **Official NSE files** (`OFFICIAL_FEED_DIR`). *Note: DalalOS exchange-derived delivery % carries redistribution restrictions and is marked unavailable when flagged `withheld` or `not_for_redistribution`.* |
| Nifty 500 constituents | Bundled CSV | `OFFICIAL_FEED_DIR` override |

Every field carries **provenance metadata** — `source`, `as_of`, `status` (`ok` · `unavailable` · `unconfigured` · `restricted` · `error`), `cached`, and an explanatory `note` — so you always know where a number came from and how fresh it is. Yahoo Finance data is unofficial, may be delayed, and may occasionally be incomplete or rate-limited.

---

## ✅ Testing & CI

```bash
# Backend (from project root, with your virtualenv active)
pytest -v

# Frontend (component + key-flow tests)
cd frontend
npm test
```

`package.json` also exposes `npm test` at the repo root, which runs the `tests/` folder via `unittest`.

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs on every push and pull request to `main`/`master`:

1. **Backend** — Python 3.12, `pip install -r requirements.txt`, `pytest -v`
2. **Frontend** — Node 20, `npm ci`, `npm test` (Vitest), `npm run build`

---

## ☁️ Deployment

The repository ships a multi-stage `Dockerfile`: stage 1 builds the React bundle with Node 20; stage 2 runs FastAPI on `python:3.12-slim` as a non-root user and serves the API plus `frontend/dist` at `/terminal`. This is how the [live demo on Render](https://stock-analyser-r73i.onrender.com/terminal/) can be reproduced.

Checklist for any host (Render, Railway, Fly.io, a VM, Kubernetes, …):

- [ ] Set `APP_ENV=production` and a strong `JWT_SECRET_KEY` (`openssl rand -hex 32`).
- [ ] Set `CORS_ORIGINS` to your real public origin(s).
- [ ] Provide a managed PostgreSQL via `DATABASE_URL` (SQLite files are lost on ephemeral filesystems).
- [ ] Optionally provide `REDIS_URL` for a shared cache and `GROQ_API_KEY` for AI explanations.
- [ ] Expose container port **8000** (or configure your host's port mapping accordingly — the image's start command binds `0.0.0.0:8000`).
- [ ] Use `/api/health` as the health-check endpoint.

---

## 🔐 Security

- Passwords are hashed with **PBKDF2-HMAC-SHA256** and a random 16-byte salt, verified in constant time.
- Auth uses **HS256 JWTs** with a configurable expiry; production refuses to start without `JWT_SECRET_KEY`.
- **No secrets in source** — everything is read from environment variables.
- **CORS** uses an explicit origin allow-list; wildcard origins are rejected when credentials are enabled.
- **Input validation** — Pydantic models with length/range limits, and strict ticker-format validation.
- Generic 500 responses (with a `request_id` for log correlation) avoid leaking internals.
- The Docker runtime runs as a **non-root** user.

Found a vulnerability? Please **do not** open a public issue — contact the maintainer privately via GitHub.

---

## 🛠 Troubleshooting

| Symptom | Likely cause & fix |
|---|---|
| `RuntimeError: JWT_SECRET_KEY environment variable is required in production.` | You set `APP_ENV=production` (the Docker image does by default). Provide `JWT_SECRET_KEY`. |
| Frontend shows network errors on `localhost:5173` | Backend isn't running or is on a different port. Start it on `8000` or set `VITE_API_PROXY_TARGET`. |
| `http://localhost:8000/` shows JSON saying the frontend build wasn't found | Run `cd frontend && npm run build`, or use the dev server at `:5173`. |
| Blank page at `/terminal/` | The bundle is built with base `/terminal/` — open the URL **with** the trailing path, not `/`. |
| "Data unavailable" on PCR / delivery % / promoter pledge / ROCE | Expected unless you configure `DALALOS_API_KEY`, Upstox, or official NSE files (or if DalalOS withholds exchange redistribution fields). See [Data Sources](#-data-sources--provenance). |
| "Data unavailable" or errors for a ticker | Check the NSE symbol (use `M&M`, not `M and M`). Yahoo Finance may be rate-limiting or lacking data — retry later. |
| Login stops working after restarting the backend | No `JWT_SECRET_KEY` set in dev, so a new ephemeral secret is generated each start. Set a fixed one in `.env`. |
| `pip` can't build `psycopg` | Use the bundled binary wheel (`psycopg[binary]` is already in `requirements.txt`) and upgrade pip: `python -m pip install -U pip`. |
| Port already in use | Change the port (`--port 8010`) or stop the other process. |
| Docker: `postgres`/`redis` unhealthy | Ports `5432`/`6379` may already be in use locally; stop those services or change the port mappings in `docker-compose.yml`. |
| Backtest very slow | Lower `max_symbols` and `years`. |

---

## ⚠️ Known Limitations

- **Unofficial data:** Yahoo Finance is not an exchange-grade feed — expect delays and gaps.
- **Survivorship bias** in backtests (current Nifty 500 list applied to the past).
- **Fundamentals excluded from backtests** to avoid look-ahead bias, so backtests measure the technical setup only.
- **Simplified execution model:** flat cost and slippage; no liquidity-based impact, taxes, or corporate-action nuances.
- **Scores are heuristics**, not forecasts; dispersion bands carry no directional probability.
- **Sentiment inputs** (PCR, delivery %) and **promoter pledge** are only available with optional feeds configured.
- Alerts are **evaluated on demand** (when you analyze a stock or trigger evaluation) rather than pushed in real time.
- Not intended for intraday or high-frequency use.

---

## 🗺 Roadmap Ideas

- Scheduled background alert evaluation with email / Telegram notifications
- Additional official data providers and intraday support
- Point-in-time fundamentals for survivorship-free backtesting
- Sector-level dashboards and heat maps
- Saved screener presets and shareable report links

Contributions towards any of these are welcome.

---

## 🤝 Contributing

Contributions, bug reports, and feature ideas are welcome!

1. **Fork** the repository and create a branch: `git checkout -b feature/my-feature`
2. Set up the project as described in [Quick Start](#-quick-start).
3. Make your changes. Keep **all scoring weights and thresholds in `backend/scoring_config.py`** and keep scoring logic out of the frontend.
4. Add or update tests, then make sure everything passes:
   ```bash
   pytest -v
   cd frontend && npm test && npm run build
   ```
5. Commit with a clear message, push, and open a **Pull Request** describing what and why.

CI must pass before a PR can be merged. For larger changes, please open an issue first to discuss the approach.

---

## 📄 License

`package.json` declares the project under the **MIT License**. If you fork or redistribute it, consider adding a `LICENSE` file containing the MIT text to the repository root.

---

## 👤 Author

**Meet Unadakat** — [@MeetUnadakat07](https://github.com/MeetUnadakat07)

If you find this project useful, please consider giving it a ⭐ on [GitHub](https://github.com/MeetUnadakat07/Stock_analyser)!

---

## 📢 Disclaimer

This software is provided for **educational and research purposes only**. It is **not** a SEBI-registered investment advisory or research-analyst service, and nothing it displays constitutes a recommendation to buy, sell, or hold any security. Market data may be delayed, inaccurate, or incomplete. Trading and investing in securities involve substantial risk of loss. The author and contributors accept **no liability** for any losses arising from the use of this software. Always do your own research and consult a qualified, SEBI-registered financial adviser before making investment decisions.
