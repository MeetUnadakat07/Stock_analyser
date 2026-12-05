"""
Snapshot, Backtest, Auth User, Watchlist, Portfolio & Alerts Persistence Repository.
"""
from datetime import timezone
import logging
import os
from typing import Any, Dict, List, Optional
from sqlalchemy import create_engine, desc, select
from sqlalchemy.orm import sessionmaker

from backend.db.models import (
    AlertEvent,
    AlertRule,
    AnalysisSnapshot,
    BacktestRun,
    Base,
    PortfolioHolding,
    UserAccount,
    WatchlistItem,
)

logger = logging.getLogger(__name__)


def _iso_utc(dt: Any) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_database_url(raw_url: Optional[str] = None) -> str:
    """
    Normalize DATABASE_URL for SQLAlchemy + psycopg v3 on Render / Supabase PostgreSQL.
    Falls back to local SQLite only if DATABASE_URL is unset.
    """
    url = (raw_url if raw_url is not None else os.getenv("DATABASE_URL", "")).strip()
    if not url:
        return "sqlite:///./stock_intelligence.db"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class SnapshotRepository:
    """Persists and queries snapshots, backtests, auth users, watchlists, holdings, and alerts."""

    def __init__(self, database_url: Optional[str] = None):
        self.database_url = normalize_database_url(database_url)
        self.dialect = "postgresql" if self.database_url.startswith("postgresql") else "sqlite"

        connect_args = {"check_same_thread": False} if self.dialect == "sqlite" else {}
        self.engine = create_engine(
            self.database_url,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self._initialized = False

    def ensure_tables(self) -> None:
        if not self._initialized:
            Base.metadata.create_all(bind=self.engine)
            self._initialized = True

    def close(self) -> None:
        self.engine.dispose()

    # ---- Analysis Snapshots ----

    def save_snapshot(
        self,
        ticker: str,
        symbol: str,
        inputs: Dict[str, Any],
        scores: Dict[str, Any],
        overall_score: Optional[int],
        confidence_pct: int,
    ) -> Dict[str, Any]:
        try:
            self.ensure_tables()
            with self.SessionLocal() as session:
                snap = AnalysisSnapshot(
                    ticker=ticker.strip().upper(),
                    symbol=symbol.strip().upper(),
                    overall_score=overall_score,
                    confidence_pct=confidence_pct,
                    inputs_json=inputs,
                    scores_json=scores,
                )
                session.add(snap)
                session.commit()
                session.refresh(snap)
                return {
                    "persisted": True,
                    "snapshot_id": snap.id,
                    "backend": self.dialect,
                    "saved_at": _iso_utc(snap.created_at),
                }
        except Exception as exc:
            logger.warning("Failed to persist snapshot for %s (%s): %s", ticker, self.dialect, exc)
            return {"persisted": False, "snapshot_id": None, "backend": self.dialect, "error": str(exc)}

    def get_recent_snapshots(self, ticker: str, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            self.ensure_tables()
            clean = ticker.strip().upper()
            with self.SessionLocal() as session:
                stmt = (
                    select(AnalysisSnapshot)
                    .where(AnalysisSnapshot.ticker == clean)
                    .order_by(desc(AnalysisSnapshot.created_at), desc(AnalysisSnapshot.id))
                    .limit(limit)
                )
                rows = session.scalars(stmt).all()
                return [
                    {
                        "id": row.id,
                        "ticker": row.ticker,
                        "symbol": row.symbol,
                        "created_at": _iso_utc(row.created_at),
                        "overall_score": row.overall_score,
                        "confidence_pct": row.confidence_pct,
                        "inputs": row.inputs_json,
                        "scores": row.scores_json,
                    }
                    for row in rows
                ]
        except Exception as exc:
            logger.warning("Failed to query snapshots for %s: %s", ticker, exc)
            return []

    # ---- Backtest Runs ----

    def save_backtest_run(self, backtest_result: Dict[str, Any]) -> Dict[str, Any]:
        try:
            self.ensure_tables()
            metrics = backtest_result.get("metrics") or {}
            with self.SessionLocal() as session:
                run = BacktestRun(
                    universe=str(backtest_result.get("universe", "Nifty 500")),
                    period_years=int(backtest_result.get("period_years", 5)),
                    number_of_trades=int(metrics.get("number_of_trades") or 0),
                    hit_rate_pct=metrics.get("hit_rate_pct"),
                    total_return_pct=metrics.get("total_return_pct"),
                    max_drawdown_pct=metrics.get("max_drawdown_pct"),
                    sharpe_ratio=metrics.get("sharpe_ratio"),
                    results_json=backtest_result,
                )
                session.add(run)
                session.commit()
                session.refresh(run)
                return {
                    "persisted": True,
                    "run_id": run.id,
                    "backend": self.dialect,
                    "saved_at": _iso_utc(run.created_at),
                }
        except Exception as exc:
            logger.warning("Failed to persist backtest run (%s): %s", self.dialect, exc)
            return {"persisted": False, "run_id": None, "backend": self.dialect, "error": str(exc)}

    def get_recent_backtest_runs(self, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            self.ensure_tables()
            with self.SessionLocal() as session:
                stmt = (
                    select(BacktestRun)
                    .order_by(desc(BacktestRun.created_at), desc(BacktestRun.id))
                    .limit(limit)
                )
                rows = session.scalars(stmt).all()
                return [
                    {
                        "run_id": row.id,
                        "universe": row.universe,
                        "period_years": row.period_years,
                        "created_at": _iso_utc(row.created_at),
                        "number_of_trades": row.number_of_trades,
                        "hit_rate_pct": row.hit_rate_pct,
                        "total_return_pct": row.total_return_pct,
                        "max_drawdown_pct": row.max_drawdown_pct,
                        "sharpe_ratio": row.sharpe_ratio,
                        "data": row.results_json,
                    }
                    for row in rows
                ]
        except Exception as exc:
            logger.warning("Failed to query backtest runs: %s", exc)
            return []

    # ---- Auth Users ----

    def create_user(self, email: str, full_name: str, password_hash: str) -> Dict[str, Any]:
        self.ensure_tables()
        norm_email = email.strip().lower()
        with self.SessionLocal() as session:
            existing = session.scalar(select(UserAccount).where(UserAccount.email == norm_email))
            if existing is not None:
                raise ValueError("An account with this email already exists.")
            user = UserAccount(email=norm_email, full_name=full_name.strip(), password_hash=password_hash)
            session.add(user)
            session.commit()
            session.refresh(user)
            return {"id": str(user.id), "email": user.email, "name": user.full_name}

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        self.ensure_tables()
        norm_email = email.strip().lower()
        with self.SessionLocal() as session:
            user = session.scalar(select(UserAccount).where(UserAccount.email == norm_email))
            if user is None:
                return None
            return {
                "id": str(user.id),
                "email": user.email,
                "name": user.full_name,
                "password_hash": user.password_hash,
            }

    # ---- Watchlist ----

    def list_watchlist(self, user_id: str) -> List[Dict[str, Any]]:
        self.ensure_tables()
        with self.SessionLocal() as session:
            stmt = (
                select(WatchlistItem)
                .where(WatchlistItem.user_id == user_id)
                .order_by(desc(WatchlistItem.created_at))
            )
            return [
                {
                    "id": r.id,
                    "ticker": r.ticker,
                    "notes": r.notes,
                    "created_at": _iso_utc(r.created_at),
                }
                for r in session.scalars(stmt).all()
            ]

    def add_watchlist_item(self, user_id: str, ticker: str, notes: Optional[str] = None) -> Dict[str, Any]:
        self.ensure_tables()
        clean = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
        if not clean:
            raise ValueError("Ticker cannot be empty.")
        with self.SessionLocal() as session:
            existing = session.scalar(
                select(WatchlistItem).where(
                    WatchlistItem.user_id == user_id, WatchlistItem.ticker == clean
                )
            )
            if existing is not None:
                existing.notes = notes
                session.commit()
                session.refresh(existing)
                return {
                    "id": existing.id,
                    "ticker": existing.ticker,
                    "notes": existing.notes,
                    "created_at": _iso_utc(existing.created_at),
                }
            item = WatchlistItem(user_id=user_id, ticker=clean, notes=notes)
            session.add(item)
            session.commit()
            session.refresh(item)
            return {
                "id": item.id,
                "ticker": item.ticker,
                "notes": item.notes,
                "created_at": _iso_utc(item.created_at),
            }

    def remove_watchlist_item(self, user_id: str, ticker: str) -> bool:
        self.ensure_tables()
        clean = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
        with self.SessionLocal() as session:
            existing = session.scalar(
                select(WatchlistItem).where(
                    WatchlistItem.user_id == user_id, WatchlistItem.ticker == clean
                )
            )
            if existing is None:
                return False
            session.delete(existing)
            session.commit()
            return True

    # ---- Portfolio Holdings ----

    def list_holdings(self, user_id: str) -> List[Dict[str, Any]]:
        self.ensure_tables()
        with self.SessionLocal() as session:
            stmt = (
                select(PortfolioHolding)
                .where(PortfolioHolding.user_id == user_id)
                .order_by(PortfolioHolding.ticker)
            )
            return [
                {
                    "id": r.id,
                    "ticker": r.ticker,
                    "quantity": r.quantity,
                    "avg_buy_price": r.avg_buy_price,
                    "notes": r.notes,
                    "created_at": _iso_utc(r.created_at),
                }
                for r in session.scalars(stmt).all()
            ]

    def upsert_holding(
        self,
        user_id: str,
        ticker: str,
        quantity: float,
        avg_buy_price: float,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        self.ensure_tables()
        clean = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
        if not clean or quantity <= 0 or avg_buy_price <= 0:
            raise ValueError("Ticker, positive quantity, and positive avg_buy_price are required.")
        with self.SessionLocal() as session:
            existing = session.scalar(
                select(PortfolioHolding).where(
                    PortfolioHolding.user_id == user_id, PortfolioHolding.ticker == clean
                )
            )
            if existing is not None:
                existing.quantity = float(quantity)
                existing.avg_buy_price = float(avg_buy_price)
                existing.notes = notes
                session.commit()
                session.refresh(existing)
                row = existing
            else:
                row = PortfolioHolding(
                    user_id=user_id,
                    ticker=clean,
                    quantity=float(quantity),
                    avg_buy_price=float(avg_buy_price),
                    notes=notes,
                )
                session.add(row)
                session.commit()
                session.refresh(row)
            return {
                "id": row.id,
                "ticker": row.ticker,
                "quantity": row.quantity,
                "avg_buy_price": row.avg_buy_price,
                "notes": row.notes,
                "created_at": _iso_utc(row.created_at),
            }

    def delete_holding(self, user_id: str, holding_id: int) -> bool:
        self.ensure_tables()
        with self.SessionLocal() as session:
            row = session.scalar(
                select(PortfolioHolding).where(
                    PortfolioHolding.user_id == user_id, PortfolioHolding.id == holding_id
                )
            )
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    # ---- Alerts ----

    def list_alert_rules(self, user_id: str) -> List[Dict[str, Any]]:
        self.ensure_tables()
        with self.SessionLocal() as session:
            stmt = (
                select(AlertRule)
                .where(AlertRule.user_id == user_id)
                .order_by(desc(AlertRule.created_at))
            )
            return [
                {
                    "id": r.id,
                    "ticker": r.ticker,
                    "rule_type": r.rule_type,
                    "threshold": r.threshold,
                    "baseline_score": r.baseline_score,
                    "is_active": r.is_active,
                    "created_at": _iso_utc(r.created_at),
                }
                for r in session.scalars(stmt).all()
            ]

    def create_alert_rule(
        self,
        user_id: str,
        ticker: str,
        rule_type: str,
        threshold: float,
        baseline_score: Optional[int] = None,
    ) -> Dict[str, Any]:
        self.ensure_tables()
        clean = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
        if rule_type not in ("score_change", "stop_breach"):
            raise ValueError("rule_type must be 'score_change' or 'stop_breach'.")
        if not clean:
            raise ValueError("Ticker cannot be empty.")
        with self.SessionLocal() as session:
            rule = AlertRule(
                user_id=user_id,
                ticker=clean,
                rule_type=rule_type,
                threshold=float(threshold),
                baseline_score=baseline_score,
                is_active=True,
            )
            session.add(rule)
            session.commit()
            session.refresh(rule)
            return {
                "id": rule.id,
                "ticker": rule.ticker,
                "rule_type": rule.rule_type,
                "threshold": rule.threshold,
                "baseline_score": rule.baseline_score,
                "is_active": rule.is_active,
                "created_at": _iso_utc(rule.created_at),
            }

    def delete_alert_rule(self, user_id: str, rule_id: int) -> bool:
        self.ensure_tables()
        with self.SessionLocal() as session:
            row = session.scalar(
                select(AlertRule).where(AlertRule.user_id == user_id, AlertRule.id == rule_id)
            )
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    def record_alert_event(
        self,
        rule_id: int,
        user_id: str,
        ticker: str,
        rule_type: str,
        message: str,
        triggered_price: Optional[float],
        triggered_score: Optional[int],
    ) -> Dict[str, Any]:
        self.ensure_tables()
        with self.SessionLocal() as session:
            ev = AlertEvent(
                rule_id=rule_id,
                user_id=user_id,
                ticker=ticker,
                rule_type=rule_type,
                message=message,
                triggered_price=triggered_price,
                triggered_score=triggered_score,
            )
            session.add(ev)
            session.commit()
            session.refresh(ev)
            return {
                "id": ev.id,
                "rule_id": ev.rule_id,
                "ticker": ev.ticker,
                "rule_type": ev.rule_type,
                "message": ev.message,
                "triggered_price": ev.triggered_price,
                "triggered_score": ev.triggered_score,
                "created_at": _iso_utc(ev.created_at),
            }

    def list_alert_events(self, user_id: str, limit: int = 25) -> List[Dict[str, Any]]:
        self.ensure_tables()
        with self.SessionLocal() as session:
            stmt = (
                select(AlertEvent)
                .where(AlertEvent.user_id == user_id)
                .order_by(desc(AlertEvent.created_at), desc(AlertEvent.id))
                .limit(limit)
            )
            return [
                {
                    "id": r.id,
                    "rule_id": r.rule_id,
                    "ticker": r.ticker,
                    "rule_type": r.rule_type,
                    "message": r.message,
                    "triggered_price": r.triggered_price,
                    "triggered_score": r.triggered_score,
                    "created_at": _iso_utc(r.created_at),
                }
                for r in session.scalars(stmt).all()
            ]
