"""
FastAPI Backend for Stock Intelligence (India Edition).
Single source of truth for market data ingestion, quantitative setup scoring,
chart series, compare/screener, NivMantra-compatible auth/portfolio, alerts, and backtesting.
"""
import logging
import os
import re
import time
from typing import List, Optional
import uuid
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
import uvicorn

from backend.auth import (
    create_access_token,
    get_optional_current_user,
    hash_password,
    require_current_user,
    resolve_effective_user_id,
    verify_password,
)
from backend.backtest.engine import Nifty500Backtester
from backend.data_fetcher import DISCLAIMER_TEXT, fetch_live_stock_analysis, get_default_service
from backend.infra.logging_config import configure_structured_logging
from backend.product_service import (
    compare_stocks,
    evaluate_user_alerts,
    score_portfolio_holdings,
    screen_stocks,
)
from backend.scoring_config import BACKTEST_DEFAULTS, get_scoring_config_snapshot
from backend.settings import settings

configure_structured_logging(settings.log_level)
logger = logging.getLogger("stock_intelligence.api")

TICKER_RE = re.compile(r"^[A-Za-z0-9._&-]{1,24}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_ticker_param(raw_ticker: str) -> str:
    cleaned = raw_ticker.strip().upper()
    if not TICKER_RE.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail="Invalid ticker symbol format. Use 1-24 alphanumeric characters (e.g. RELIANCE, M&M, TCS.NS).",
        )
    return cleaned


app = FastAPI(
    title="Stock Intelligence — India Backend API",
    description="Educational Technical & Fundamental Setup Scoring + Nifty 500 Backtester",
    version="1.4.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "HTTP request completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
        },
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "detail": "Request validation failed.",
            "errors": jsonable_encoder(exc.errors()),
            "request_id": request_id,
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "detail": exc.detail,
            "request_id": request_id,
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None)
    logger.exception(
        "Unhandled server exception",
        extra={"request_id": request_id, "method": request.method, "path": request.url.path},
    )
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "detail": "Internal server error.",
            "request_id": request_id,
        },
    )


class BacktestRequest(BaseModel):
    years: int = Field(default=int(BACKTEST_DEFAULTS["years"]), ge=3, le=5)
    max_symbols: Optional[int] = Field(default=None, ge=5, le=500)
    initial_capital: float = Field(default=float(BACKTEST_DEFAULTS["initial_capital"]), gt=0)
    max_positions: int = Field(default=int(BACKTEST_DEFAULTS["max_positions"]), ge=1, le=50)
    entry_score_threshold: float = Field(default=float(BACKTEST_DEFAULTS["entry_score_threshold"]), ge=0, le=100)
    exit_score_threshold: float = Field(default=float(BACKTEST_DEFAULTS["exit_score_threshold"]), ge=0, le=100)
    max_holding_days: int = Field(default=int(BACKTEST_DEFAULTS["max_holding_days"]), ge=1, le=252)
    cost_bps: float = Field(default=float(BACKTEST_DEFAULTS["cost_bps"]), ge=0, le=200)
    slippage_bps: float = Field(default=float(BACKTEST_DEFAULTS["slippage_bps"]), ge=0, le=200)


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        clean = v.strip().lower()
        if not EMAIL_RE.match(clean):
            raise ValueError("Invalid email address format.")
        return clean


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        clean = v.strip().lower()
        if not EMAIL_RE.match(clean):
            raise ValueError("Invalid email address format.")
        return clean


class WatchlistRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=24)
    notes: Optional[str] = Field(default=None, max_length=255)

    @field_validator("ticker")
    @classmethod
    def check_ticker(cls, v: str) -> str:
        clean = v.strip().upper()
        if not TICKER_RE.match(clean):
            raise ValueError("Invalid ticker symbol format.")
        return clean


class HoldingRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=24)
    quantity: float = Field(..., gt=0)
    avg_buy_price: float = Field(..., gt=0)
    notes: Optional[str] = Field(default=None, max_length=255)

    @field_validator("ticker")
    @classmethod
    def check_ticker(cls, v: str) -> str:
        clean = v.strip().upper()
        if not TICKER_RE.match(clean):
            raise ValueError("Invalid ticker symbol format.")
        return clean


class AlertRuleRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=24)
    rule_type: str = Field(..., pattern="^(score_change|stop_breach)$")
    threshold: float = Field(..., ge=0)
    baseline_score: Optional[int] = Field(default=None, ge=0, le=100)

    @field_validator("ticker")
    @classmethod
    def check_ticker(cls, v: str) -> str:
        clean = v.strip().upper()
        if not TICKER_RE.match(clean):
            raise ValueError("Invalid ticker symbol format.")
        return clean


class ScreenerRequest(BaseModel):
    tickers: Optional[List[str]] = Field(default=None, max_length=50)
    min_score: Optional[int] = Field(default=None, ge=0, le=100)
    sector: Optional[str] = Field(default=None, max_length=120)
    max_pe: Optional[float] = Field(default=None, gt=0)
    max_debt_to_equity: Optional[float] = Field(default=None, ge=0)
    exclude_high_risk: bool = False


_default_backtester: Optional[Nifty500Backtester] = None


def get_default_backtester() -> Nifty500Backtester:
    global _default_backtester
    if _default_backtester is None:
        svc = get_default_service()
        _default_backtester = Nifty500Backtester(cache=svc.cache)
    return _default_backtester


# ---- Health & Methodology ----


@app.get("/api/health")
def health_check():
    svc = get_default_service()
    return {
        "status": "healthy",
        "engine": "Stock Intelligence India v1.4",
        "env": settings.app_env,
        "supported_exchanges": ["NSE", "BSE"],
        "cache_backend": svc.cache.name,
        "db_backend": svc.repository.dialect,
        "providers": {
            "price": svc.price_provider.provider_name,
            "fundamentals": svc.fundamentals_provider.provider_name,
            "derivatives": svc.derivatives_provider.provider_name,
        },
    }


@app.get("/api/methodology")
def get_methodology():
    cfg = get_scoring_config_snapshot()
    return {
        **cfg,
        "missing_data_policy": (
            "Unavailable or restricted metrics return null and are excluded from pillar and composite calculations. "
            "Remaining pillar weights are re-normalized over available pillars, and the visible "
            "confidence indicator drops proportionally to reflect missing factor coverage."
        ),
        "implemented_indicators": [
            "EMA (50, 200) with Golden/Death Cross detection (requires ≥ 200 bars)",
            "RSI (14-period Wilder smoothing with exact textbook warm-up) + confirmed swing Bullish/Bearish Divergence",
            "MACD (12, 26, 9)",
            "Bollinger Bands (20-period, 2 std dev)",
            "ATR (14-period Wilder) and 20-day realized log-return volatility dispersion bands",
            "Order Blocks (opposing candle prior to 1.5x displacement), 3-candle Fair Value Gaps, and Liquidity Sweeps",
        ],
        "data_sources_and_terms": [
            "OHLCV & Core Valuation Ratios: Yahoo Finance (yfinance) with TTL/Redis cache, backoff retries, and rate limiting.",
            "Indian Shareholding, Promoter Pledge, ROCE %, Industry Peers, F&O PCR & Delivery %: DalalOS REST API (when DALALOS_API_KEY is configured server-side) with aggressive 12h-7d caching. Note: DalalOS exchange-derived fields (such as delivery % when flagged exchange_prices='withheld' or 'not_for_redistribution') carry redistribution limits and are marked unavailable when restricted.",
            "India VIX: Live ^INDIAVIX index feed via Yahoo Finance (yfinance).",
            "PCR / Option Chain Fallback: Official Upstox Developer API v2 (requires daily UPSTOX_ACCESS_TOKEN; degrades gracefully when unconfigured).",
            "NSE Delivery % & SEBI Reg-31 Fallback: Automated scraping of nseindia.com is disabled per NSE Terms of Use and Akamai WAF; pluggable OfficialNseFileProvider accepts local official files in OFFICIAL_FEED_DIR.",
            "Backtester: Causal technical setup simulation across Nifty 500 constituents (3-5y) vs Nifty 50 (^NSEI) buy-and-hold with transaction costs and slippage; excludes historical fundamentals to prevent look-ahead bias and notes survivorship bias.",
        ],
        "disclaimer": DISCLAIMER_TEXT,
    }


# ---- Auth Endpoints (Consistent with NivMantra) ----


@app.post("/api/auth/signup")
def auth_signup(payload: SignupRequest):
    svc = get_default_service()
    try:
        pw_hash = hash_password(payload.password)
        user = svc.repository.create_user(
            email=payload.email, full_name=payload.full_name, password_hash=pw_hash
        )
        token = create_access_token(user_id=user["id"], email=user["email"], name=user["name"])
        return {"success": True, "access_token": token, "token_type": "bearer", "user": user}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest):
    svc = get_default_service()
    user_rec = svc.repository.get_user_by_email(payload.email)
    if user_rec is None or not verify_password(payload.password, user_rec["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    user = {"id": user_rec["id"], "email": user_rec["email"], "name": user_rec["name"]}
    token = create_access_token(user_id=user["id"], email=user["email"], name=user["name"])
    return {"success": True, "access_token": token, "token_type": "bearer", "user": user}


@app.get("/api/auth/me")
def auth_me(current_user: dict = Depends(require_current_user)):
    return {"success": True, "user": current_user}


# ---- Core Stock Analysis & History ----


@app.get("/api/stock/{ticker}")
def analyze_stock(ticker: str, current_user: Optional[dict] = Depends(get_optional_current_user)):
    clean = validate_ticker_param(ticker)
    try:
        data = fetch_live_stock_analysis(clean)
        uid = resolve_effective_user_id(current_user)
        triggered = evaluate_user_alerts(get_default_service(), uid, prefetched_analysis=data)
        data["triggered_alerts"] = triggered
        return {"success": True, "data": data}
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@app.get("/api/stock/{ticker}/history")
def get_stock_snapshot_history(ticker: str, limit: int = Query(10, ge=1, le=50)):
    clean = validate_ticker_param(ticker)
    svc = get_default_service()
    snapshots = svc.repository.get_recent_snapshots(clean, limit=limit)
    return {
        "success": True,
        "ticker": clean,
        "db_backend": svc.repository.dialect,
        "count": len(snapshots),
        "snapshots": snapshots,
    }


# ---- Watchlist, Compare & Screener ----


@app.get("/api/watchlist")
def get_watchlist(current_user: Optional[dict] = Depends(get_optional_current_user)):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    items = svc.repository.list_watchlist(uid)
    return {"success": True, "user_id": uid, "items": items}


@app.post("/api/watchlist")
def add_to_watchlist(
    payload: WatchlistRequest,
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    try:
        item = svc.repository.add_watchlist_item(uid, payload.ticker, notes=payload.notes)
        return {"success": True, "item": item}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.delete("/api/watchlist/{ticker}")
def remove_from_watchlist(
    ticker: str,
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    clean = validate_ticker_param(ticker)
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    removed = svc.repository.remove_watchlist_item(uid, clean)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Ticker '{clean}' not in watchlist.")
    return {"success": True, "removed": clean}


@app.get("/api/compare")
def compare_tickers(tickers: str = Query(..., description="Comma-separated NSE tickers (max 4)")):
    sym_list = [validate_ticker_param(s) for s in tickers.split(",") if s.strip()]
    if not sym_list:
        raise HTTPException(status_code=400, detail="Provide at least one ticker.")
    res = compare_stocks(get_default_service(), sym_list)
    return {"success": True, **res}


@app.post("/api/screener")
def run_screener(payload: Optional[ScreenerRequest] = None):
    req = payload or ScreenerRequest()
    validated_tickers = (
        [validate_ticker_param(t) for t in req.tickers if t.strip()]
        if req.tickers
        else None
    )
    res = screen_stocks(
        get_default_service(),
        tickers=validated_tickers,
        min_score=req.min_score,
        sector=req.sector,
        max_pe=req.max_pe,
        max_debt_to_equity=req.max_debt_to_equity,
        exclude_high_risk=req.exclude_high_risk,
    )
    return {"success": True, **res}


# ---- NivMantra-Compatible Portfolio Holdings Scoring ----


@app.get("/api/portfolio/holdings")
def list_portfolio_holdings(current_user: Optional[dict] = Depends(get_optional_current_user)):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    return {"success": True, "user_id": uid, "holdings": svc.repository.list_holdings(uid)}


@app.post("/api/portfolio/holdings")
def upsert_portfolio_holding(
    payload: HoldingRequest,
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    try:
        holding = svc.repository.upsert_holding(
            user_id=uid,
            ticker=payload.ticker,
            quantity=payload.quantity,
            avg_buy_price=payload.avg_buy_price,
            notes=payload.notes,
        )
        return {"success": True, "holding": holding}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.delete("/api/portfolio/holdings/{holding_id}")
def delete_portfolio_holding(
    holding_id: int,
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    if not svc.repository.delete_holding(uid, holding_id):
        raise HTTPException(status_code=404, detail="Holding not found.")
    return {"success": True, "deleted_id": holding_id}


@app.get("/api/portfolio/scored")
def get_scored_portfolio(current_user: Optional[dict] = Depends(get_optional_current_user)):
    uid = resolve_effective_user_id(current_user)
    data = score_portfolio_holdings(get_default_service(), uid)
    return {"success": True, "data": data}


# ---- Alerts ----


@app.get("/api/alerts")
def get_alerts(current_user: Optional[dict] = Depends(get_optional_current_user)):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    return {
        "success": True,
        "user_id": uid,
        "rules": svc.repository.list_alert_rules(uid),
        "events": svc.repository.list_alert_events(uid),
    }


@app.post("/api/alerts")
def create_alert(
    payload: AlertRuleRequest,
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    try:
        rule = svc.repository.create_alert_rule(
            user_id=uid,
            ticker=payload.ticker,
            rule_type=payload.rule_type,
            threshold=payload.threshold,
            baseline_score=payload.baseline_score,
        )
        return {"success": True, "rule": rule}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.delete("/api/alerts/{rule_id}")
def delete_alert(
    rule_id: int,
    current_user: Optional[dict] = Depends(get_optional_current_user),
):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    if not svc.repository.delete_alert_rule(uid, rule_id):
        raise HTTPException(status_code=404, detail="Alert rule not found.")
    return {"success": True, "deleted_id": rule_id}


@app.post("/api/alerts/evaluate")
def trigger_alert_evaluation(current_user: Optional[dict] = Depends(get_optional_current_user)):
    svc = get_default_service()
    uid = resolve_effective_user_id(current_user)
    events = evaluate_user_alerts(svc, uid)
    return {"success": True, "triggered_count": len(events), "events": events}


# ---- Backtester & Popular ----


@app.post("/api/backtest")
def run_nifty500_backtest(payload: Optional[BacktestRequest] = None):
    req = payload or BacktestRequest()
    svc = get_default_service()
    bt = get_default_backtester()
    try:
        result = bt.run_backtest(
            years=req.years,
            max_symbols=req.max_symbols,
            initial_capital=req.initial_capital,
            max_positions=req.max_positions,
            entry_score_threshold=req.entry_score_threshold,
            exit_score_threshold=req.exit_score_threshold,
            max_holding_days=req.max_holding_days,
            cost_bps=req.cost_bps,
            slippage_bps=req.slippage_bps,
        )
        persist_meta = svc.repository.save_backtest_run(result)
        result["persistence"] = persist_meta
        return {"success": True, "data": result}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.get("/api/backtest")
def get_stored_backtests(limit: int = Query(5, ge=1, le=20)):
    svc = get_default_service()
    runs = svc.repository.get_recent_backtest_runs(limit=limit)
    return {
        "success": True,
        "db_backend": svc.repository.dialect,
        "count": len(runs),
        "runs": runs,
    }


@app.get("/api/popular")
def get_popular_stocks():
    return {
        "Nifty50_Heavyweights": ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "ITC", "LT", "SBIN"],
        "Tech_and_Digital": ["ETERNAL", "POLICYBZR", "NAUKRI", "PAYTM"],
        "Defence_PSU": ["HAL", "BEL", "MAZDOCK", "BDL"],
        "Manufacturing_Auto": ["TATAMOTORS", "MARUTI", "M&M", "DIXON", "POLYCAB"],
        "Consumption_Retail": ["TRENT", "TITAN", "DMART", "NESTLEIND"],
    }


frontend_dist_dir = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
)
if os.path.exists(frontend_dist_dir):
    app.mount("/terminal", StaticFiles(directory=frontend_dist_dir, html=True), name="frontend")

    @app.get("/")
    def root_redirect():
        return RedirectResponse(url="/terminal/")
else:
    @app.get("/")
    def read_root():
        return {
            "status": "API Server Live",
            "engine": "Stock Intelligence — India Backend API",
            "message": "Frontend production build not found at frontend/dist. Run 'npm run build' inside frontend/ or use Vite dev server on http://localhost:5173.",
            "docs": "/docs",
        }


if __name__ == "__main__":
    uvicorn.run("backend.server:app", host="0.0.0.0", port=8000, reload=True)
