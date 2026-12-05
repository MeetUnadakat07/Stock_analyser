"""
Unit and API integration tests for Stock Intelligence (Phase 0 + Phase 1).
"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend.data_fetcher import (
    StockIntelligenceService,
    analyze_stock_from_data,
    format_crores,
    format_inr,
)
from backend.db.repository import SnapshotRepository, normalize_database_url
from backend.infra.cache import TTLCache, create_cache_backend
from backend.infra.resilience import TokenBucketRateLimiter, retry_with_backoff
from backend.providers.indian_feeds import (
    CompositeDerivativesProvider,
    CompositeFundamentalsProvider,
    OfficialNseFileProvider,
    UpstoxDerivativesProvider,
)
from backend.providers.yfinance_provider import (
    YFinanceFundamentalsProvider,
    YFinanceIndiaVixProvider,
    YFinancePriceProvider,
)
from backend.quant_engine import (
    calculate_atr,
    calculate_bollinger_bands,
    calculate_ema,
    calculate_macd,
    calculate_rsi,
    compute_quant_scores,
    compute_reference_levels,
    detect_fair_value_gaps,
    detect_order_blocks,
)
from backend.server import app


def _make_sample_ohlcv(rows: int = 220, trend: float = 0.5) -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=rows, freq="B", tz="UTC")
    base = 1000.0 + np.arange(rows) * trend + np.sin(np.arange(rows) * 0.25) * 12.0
    opens = base - 2.0
    closes = base + 2.0
    highs = np.maximum(opens, closes) + 5.0
    lows = np.minimum(opens, closes) - 5.0
    volumes = np.full(rows, 1_000_000)
    return pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": volumes},
        index=dates,
    )


class TestQuantEngineTruthfulness(unittest.TestCase):
    def test_missing_factors_return_none_and_lower_confidence(self):
        res_empty = compute_quant_scores(cmp=100.0, ema50=None, ema200=None, rsi=None)
        self.assertIsNone(res_empty["technical"])
        self.assertIsNone(res_empty["fundamental"])
        self.assertIsNone(res_empty["sentiment"])
        self.assertIsNone(res_empty["risk_reward"])
        self.assertIsNone(res_empty["overall"])
        self.assertEqual(res_empty["setup_label"], "DATA UNAVAILABLE")
        self.assertEqual(res_empty["confidence"]["score_pct"], 0)
        self.assertEqual(res_empty["confidence"]["label"], "LOW")

        res_partial = compute_quant_scores(
            cmp=1500.0,
            ema50=1450.0,
            ema200=1400.0,
            rsi=48.0,
            macd_hist=2.5,
            pe=22.0,
            roe=18.0,
            debt_to_equity=0.3,
            promoter_pledge=None,
            pcr=None,
            delivery_pct=None,
            risk_reward_ratio=2.2,
        )
        self.assertIsNotNone(res_partial["technical"])
        self.assertIsNotNone(res_partial["fundamental"])
        self.assertIsNone(res_partial["sentiment"])
        self.assertEqual(res_partial["effective_weights"]["sentiment"], 0.0)
        self.assertAlmostEqual(sum(res_partial["effective_weights"].values()), 1.0, places=3)
        self.assertLess(res_partial["confidence"]["score_pct"], 100)

    def test_order_blocks_do_not_fabricate_when_absent(self):
        rows = 30
        dates = pd.date_range("2025-01-01", periods=rows, freq="B")
        df = pd.DataFrame(
            {
                "Open": np.full(rows, 100.0),
                "High": np.full(rows, 105.0),
                "Low": np.full(rows, 95.0),
                "Close": np.full(rows, 101.0),
                "Volume": np.full(rows, 10000),
            },
            index=dates,
        )
        obs = detect_order_blocks(df)
        self.assertIsNone(obs["bullish"])
        self.assertIsNone(obs["bearish"])

    def test_order_blocks_and_fvg_detection(self):
        df = _make_sample_ohlcv(40, trend=0.0)
        df.iloc[20, df.columns.get_loc("Open")] = 1005.0
        df.iloc[20, df.columns.get_loc("Close")] = 1000.0
        df.iloc[20, df.columns.get_loc("High")] = 1006.0
        df.iloc[20, df.columns.get_loc("Low")] = 998.0
        df.iloc[21, df.columns.get_loc("Open")] = 1001.0
        df.iloc[21, df.columns.get_loc("Close")] = 1025.0
        df.iloc[21, df.columns.get_loc("High")] = 1026.0
        df.iloc[21, df.columns.get_loc("Low")] = 1001.0
        df.iloc[22, df.columns.get_loc("Low")] = 1015.0
        obs = detect_order_blocks(df)
        fvgs = detect_fair_value_gaps(df)
        self.assertIsNotNone(obs["bullish"])
        self.assertIsNotNone(fvgs["bullish"])

    def test_reference_levels_compute_dynamic_risk_reward(self):
        df = _make_sample_ohlcv(220, trend=0.5)
        cmp = float(df["Close"].iloc[-1])
        bb_u, _, bb_l = calculate_bollinger_bands(df["Close"])
        atr = calculate_atr(df, 14)
        ref = compute_reference_levels(
            cmp=cmp,
            df=df,
            order_blocks={"bullish": None, "bearish": None},
            fair_value_gaps={"bullish": None, "bearish": None},
            bb_upper=float(bb_u.iloc[-1]),
            bb_lower=float(bb_l.iloc[-1]),
            high_52w=float(df["High"].max()) + 40.0,
            atr_14=atr,
        )
        expected_rr = round((ref["target_2"] - round(cmp, 2)) / ref["risk_per_share"], 2)
        self.assertEqual(ref["risk_reward_ratio"], expected_rr)
        self.assertEqual(ref["risk_reward"], f"1 : {expected_rr:.2f}")

    def test_rsi_and_indicators_on_constant_series(self):
        s = pd.Series([100.0] * 30)
        self.assertAlmostEqual(float(calculate_rsi(s, 14).iloc[-1]), 50.0)
        self.assertAlmostEqual(float(calculate_ema(s, 10).iloc[-1]), 100.0)
        _, _, hist = calculate_macd(s)
        self.assertAlmostEqual(float(hist.iloc[-1]), 0.0)


class TestDataFetcherNoFakeDefaults(unittest.TestCase):
    def test_missing_fundamentals_remain_none(self):
        df = _make_sample_ohlcv(100, trend=0.4)
        result = analyze_stock_from_data("TESTCO", "TESTCO.NS", df, info={})
        self.assertIsNone(result["technicals"]["ema200"])
        self.assertIsNotNone(result["technicals"]["ema50"])
        for key in (
            "pe_ratio",
            "forward_pe",
            "peg_ratio",
            "pb_ratio",
            "debt_to_equity",
            "roe_pct",
            "roce_pct",
            "free_cash_flow",
            "market_cap",
            "dividend_yield_pct",
            "promoter_holding_pct",
            "promoter_pledge_pct",
        ):
            self.assertIsNone(result["fundamentals"][key])
        self.assertIn("data_as_of", result)
        self.assertIsNotNone(result["data_as_of"]["price_ohlcv"]["as_of"])
        self.assertIsNone(result["data_as_of"]["roce_pct"]["as_of"])

    def test_valid_fundamentals_parsed_without_roce_proxy(self):
        df = _make_sample_ohlcv(220, trend=0.4)
        info = {
            "longName": "Test Industries Ltd",
            "sector": "Industrials",
            "trailingPE": 19.5,
            "debtToEquity": 45.0,
            "returnOnEquity": 0.18,
            "freeCashflow": -125_000_000,
        }
        result = analyze_stock_from_data("TESTCO", "TESTCO.NS", df, info=info)
        self.assertEqual(result["fundamentals"]["pe_ratio"], 19.5)
        self.assertEqual(result["fundamentals"]["debt_to_equity"], 0.45)
        self.assertEqual(result["fundamentals"]["roe_pct"], 18.0)
        self.assertIsNone(result["fundamentals"]["roce_pct"])
        self.assertEqual(result["fundamentals"]["free_cash_flow_display"], "-₹12.5 Cr")

    def test_formatters(self):
        self.assertIsNone(format_inr(None))
        self.assertIsNone(format_crores(None))
        self.assertEqual(format_crores(0.0), "₹0.0 Cr")


class TestInfraAndProvidersPhase1(unittest.TestCase):
    def test_ttl_cache_expiry_and_redis_fallback(self):
        now = [100.0]
        cache = TTLCache(clock_fn=lambda: now[0])
        cache.set("k1", {"a": 1}, ttl_seconds=60)
        self.assertEqual(cache.get("k1")[0], {"a": 1})
        now[0] = 161.0
        self.assertIsNone(cache.get("k1"))

        fallback = create_cache_backend(redis_url="redis://127.0.0.1:6399/0")
        self.assertEqual(fallback.name, "memory_ttl")

    def test_retry_with_backoff_and_rate_limiter(self):
        attempts = [0]
        sleeps = []

        def flaky():
            attempts[0] += 1
            if attempts[0] < 3:
                raise RuntimeError("transient")
            return "ok"

        res = retry_with_backoff(
            flaky, max_retries=2, initial_delay=0.1, jitter=False, sleep_fn=sleeps.append
        )
        self.assertEqual(res, "ok")
        self.assertEqual(sleeps, [0.1, 0.2])

        clock = [0.0]
        limiter_sleeps = []

        def fake_sleep(dt):
            limiter_sleeps.append(dt)
            clock[0] += dt

        limiter = TokenBucketRateLimiter(
            rate_per_second=1.0, capacity=1, clock_fn=lambda: clock[0], sleep_fn=fake_sleep
        )
        self.assertTrue(limiter.acquire())
        self.assertTrue(limiter.acquire(max_wait=2.0))
        self.assertEqual(limiter_sleeps, [1.0])

    def test_yfinance_price_cache_and_india_vix_provider(self):
        df = _make_sample_ohlcv(220)
        vix_df = pd.DataFrame(
            {"Close": [13.42, 13.85]},
            index=pd.date_range("2026-12-03", periods=2, freq="B", tz="UTC"),
        )

        mock_ticker = MagicMock()
        mock_ticker.history.return_value = df
        factory = MagicMock(return_value=mock_ticker)

        cache = TTLCache()
        price_prov = YFinancePriceProvider(cache=cache, ticker_factory=factory, sleep_fn=lambda _: None)
        r1 = price_prov.fetch_ohlcv("RELIANCE")
        r2 = price_prov.fetch_ohlcv("RELIANCE")
        self.assertFalse(r1.cached)
        self.assertTrue(r2.cached)
        self.assertEqual(factory.call_count, 1)  # Second call hit cache

        vix_ticker = MagicMock()
        vix_ticker.history.return_value = vix_df
        vix_prov = YFinanceIndiaVixProvider(
            cache=cache, ticker_factory=lambda _: vix_ticker, sleep_fn=lambda _: None
        )
        vix_res = vix_prov.fetch_derivatives_and_flows("RELIANCE.NS")
        self.assertEqual(vix_res.fields["india_vix"].value, 13.85)
        self.assertEqual(vix_res.fields["india_vix"].status, "ok")
        self.assertIsNotNone(vix_res.fields["india_vix"].as_of)

    def test_upstox_pcr_provider_and_graceful_degradation(self):
        unconf = UpstoxDerivativesProvider(access_token="")
        res_unconf = unconf.fetch_derivatives_and_flows("RELIANCE.NS")
        self.assertIsNone(res_unconf.fields["pcr"].value)
        self.assertEqual(res_unconf.fields["pcr"].status, "unconfigured")

        # Mocked Upstox Option Chain response
        def fake_get(url, params=None, headers=None, timeout=10):
            resp = MagicMock()
            resp.status_code = 200
            if url.endswith("/option/contract"):
                resp.json.return_value = {"data": [{"expiry": "2026-12-31"}]}
            else:
                resp.json.return_value = {
                    "data": [
                        {
                            "call_options": {"market_data": {"oi": 1000}},
                            "put_options": {"market_data": {"oi": 1250}},
                        }
                    ]
                }
            return resp

        upstox = UpstoxDerivativesProvider(
            access_token="tok_123",
            instrument_map={"RELIANCE": "NSE_EQ|INE002A01018"},
            http_get=fake_get,
            sleep_fn=lambda _: None,
        )
        res_ok = upstox.fetch_derivatives_and_flows("RELIANCE.NS")
        self.assertEqual(res_ok.fields["pcr"].value, 1.25)
        self.assertEqual(res_ok.fields["pcr"].status, "ok")
        self.assertEqual(res_ok.fields["pcr"].source, "upstox_v2")

    def test_official_nse_file_provider_and_restricted_degradation(self):
        # Without files -> restricted graceful degradation
        empty_prov = OfficialNseFileProvider(feed_dir="")
        self.assertIsNone(empty_prov.get_delivery_pct("RELIANCE").value)
        self.assertEqual(empty_prov.get_delivery_pct("RELIANCE").status, "restricted")
        self.assertEqual(
            empty_prov.get_shareholding("RELIANCE")["promoter_pledge_pct"].status, "restricted"
        )

        # With valid official CSV/JSON files -> parsed with as_of timestamps
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "delivery_mto.csv").write_text(
                "SYMBOL,SERIES,DELIVERY_PCT,AS_OF\nRELIANCE,EQ,58.4,2026-12-04T10:00:00Z\n",
                encoding="utf-8",
            )
            (p / "shareholding.json").write_text(
                json.dumps(
                    {
                        "RELIANCE": {
                            "promoter_holding_pct": 50.31,
                            "promoter_pledge_pct": 0.0,
                            "as_of": "2026-09-30T00:00:00Z",
                        }
                    }
                ),
                encoding="utf-8",
            )
            file_prov = OfficialNseFileProvider(feed_dir=tmp)
            del_snap = file_prov.get_delivery_pct("RELIANCE.NS")
            shp = file_prov.get_shareholding("RELIANCE.NS")
            self.assertEqual(del_snap.value, 58.4)
            self.assertEqual(del_snap.as_of, "2026-12-04T10:00:00Z")
            self.assertEqual(shp["promoter_holding_pct"].value, 50.31)
            self.assertEqual(shp["promoter_pledge_pct"].value, 0.0)


class TestPersistenceAndEndpoints(unittest.TestCase):
    def test_database_url_normalization_and_snapshot_persistence(self):
        self.assertEqual(
            normalize_database_url("postgres://u:p@host:5432/db"),
            "postgresql+psycopg://u:p@host:5432/db",
        )
        self.assertEqual(
            normalize_database_url("postgresql://u:p@host:5432/db"),
            "postgresql+psycopg://u:p@host:5432/db",
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test_snaps.db"
            repo = SnapshotRepository(database_url=f"sqlite:///{db_path}")
            try:
                meta = repo.save_snapshot(
                    ticker="TCS",
                    symbol="TCS.NS",
                    inputs={"cmp": 4100.0},
                    scores={"overall": 72},
                    overall_score=72,
                    confidence_pct=76,
                )
                self.assertTrue(meta["persisted"])
                self.assertIsNotNone(meta["snapshot_id"])

                history = repo.get_recent_snapshots("TCS", limit=5)
                self.assertEqual(len(history), 1)
                self.assertEqual(history[0]["ticker"], "TCS")
                self.assertEqual(history[0]["overall_score"], 72)
                self.assertEqual(history[0]["inputs"]["cmp"], 4100.0)
            finally:
                repo.close()

    def test_service_end_to_end_persists_and_exposes_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "svc.db"
            repo = SnapshotRepository(database_url=f"sqlite:///{db_path}")
            try:
                df = _make_sample_ohlcv(220, trend=0.5)
                vix_df = pd.DataFrame(
                    {"Close": [14.12]},
                    index=pd.date_range("2026-12-04", periods=1, freq="B", tz="UTC"),
                )

                def fake_yf_ticker(sym):
                    t = MagicMock()
                    if sym == "^INDIAVIX":
                        t.history.return_value = vix_df
                    else:
                        t.history.return_value = df
                        t.info = {"longName": "Infosys Ltd", "trailingPE": 25.0, "returnOnEquity": 0.28}
                    return t

                cache = TTLCache()
                svc = StockIntelligenceService(
                    price_provider=YFinancePriceProvider(cache=cache, ticker_factory=fake_yf_ticker),
                    fundamentals_provider=CompositeFundamentalsProvider(
                        primary=YFinanceFundamentalsProvider(cache=cache, ticker_factory=fake_yf_ticker),
                        shareholding_provider=OfficialNseFileProvider(feed_dir=""),
                    ),
                    derivatives_provider=CompositeDerivativesProvider(
                        vix_provider=YFinanceIndiaVixProvider(cache=cache, ticker_factory=fake_yf_ticker),
                        pcr_provider=UpstoxDerivativesProvider(access_token=""),
                        delivery_provider=OfficialNseFileProvider(feed_dir=""),
                    ),
                    repository=repo,
                    cache=cache,
                )

                with patch("backend.server.get_default_service", return_value=svc), patch(
                    "backend.server.fetch_live_stock_analysis", side_effect=svc.analyze_stock
                ):
                    client = TestClient(app)
                    r = client.get("/api/stock/INFY")
                    self.assertEqual(r.status_code, 200)
                    data = r.json()["data"]
                    self.assertTrue(data["snapshot"]["persisted"])
                    self.assertEqual(data["derivatives_and_flows"]["india_vix"], 14.12)
                    self.assertIsNone(data["derivatives_and_flows"]["pcr"])
                    self.assertIsNotNone(data["data_as_of"]["india_vix"]["as_of"])

                    hist = client.get("/api/stock/INFY/history")
                    self.assertEqual(hist.status_code, 200)
                    self.assertEqual(hist.json()["count"], 1)
            finally:
                repo.close()


if __name__ == "__main__":
    unittest.main()


class TestPhase2IndicatorsAndSignals(unittest.TestCase):
    def test_wilder_rsi_warmup_and_reference_values(self):
        # J. Welles Wilder Jr. (1978) textbook 14-day RSI reference price series
        prices = pd.Series(
            [
                44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42,
                45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00,
                46.03, 46.41, 46.22, 45.64,
            ]
        )
        rsi = calculate_rsi(prices, period=14)
        # Indices 0..13 must be NaN (no premature/polluted warm-up values)
        self.assertTrue(rsi.iloc[:14].isna().all())
        # Index 14..19 match exact unrounded Wilder (1978) smoothing math
        self.assertAlmostEqual(float(rsi.iloc[14]), 70.4641, places=3)
        self.assertAlmostEqual(float(rsi.iloc[15]), 66.2496, places=3)
        self.assertAlmostEqual(float(rsi.iloc[19]), 57.9150, places=3)

    def test_ema_macd_bb_atr_reference_values(self):
        # Hand-verifiable 5-bar EMA (k = 2/(5+1) = 1/3)
        s = pd.Series([10.0, 11.0, 12.0, 13.0, 14.0])
        ema5 = calculate_ema(s, 5)
        expected = [10.0]
        k = 2.0 / 6.0
        for p in [11.0, 12.0, 13.0, 14.0]:
            expected.append(p * k + expected[-1] * (1.0 - k))
        for i, exp in enumerate(expected):
            self.assertAlmostEqual(float(ema5.iloc[i]), exp, places=6)

        # Bollinger Bands on known 5-bar window [10, 12, 14, 16, 18] -> mean=14, sample std=sqrt(10)=3.162278
        s_bb = pd.Series([10.0, 12.0, 14.0, 16.0, 18.0])
        u, m, l = calculate_bollinger_bands(s_bb, period=5, std_dev=2.0)
        self.assertTrue(u.iloc[:4].isna().all())
        self.assertAlmostEqual(float(m.iloc[4]), 14.0, places=6)
        self.assertAlmostEqual(float(u.iloc[4]), 14.0 + 2.0 * np.sqrt(10.0), places=5)
        self.assertAlmostEqual(float(l.iloc[4]), 14.0 - 2.0 * np.sqrt(10.0), places=5)

        # ATR on constant true range of 4.0 per bar
        dates = pd.date_range("2026-01-01", periods=20, freq="B")
        df_atr = pd.DataFrame(
            {
                "Open": np.full(20, 100.0),
                "High": np.full(20, 102.0),
                "Low": np.full(20, 98.0),
                "Close": np.full(20, 100.0),
                "Volume": np.full(20, 1000),
            },
            index=dates,
        )
        self.assertAlmostEqual(calculate_atr(df_atr, period=14), 4.0, places=2)

    def test_ema_cross_rsi_divergence_liquidity_sweeps_and_vol_ranges(self):
        from backend.quant_engine import (
            compute_volatility_ranges,
            detect_ema_crosses,
            detect_liquidity_sweeps,
            detect_rsi_divergence,
        )

        # Golden cross detection
        e50 = pd.Series([95.0] * 195 + [98.0, 99.0, 101.0, 103.0, 105.0])
        e200 = pd.Series([100.0] * 200)
        cross = detect_ema_crosses(e50, e200, lookback_bars=10)
        self.assertIsNotNone(cross)
        self.assertEqual(cross["recent_cross"], "golden_cross")
        self.assertEqual(cross["bars_ago"], 2)

        # Synthetic bullish RSI divergence (two confirmed swing lows: p2 < p1, rsi2 > rsi1)
        n = 50
        dates = pd.date_range("2026-01-01", periods=n, freq="B")
        lows = np.full(n, 105.0)
        highs = np.full(n, 112.0)
        closes = np.full(n, 108.0)
        rsi_vals = np.full(n, 50.0)
        lows[12] = 95.0
        rsi_vals[12] = 28.0
        lows[32] = 90.0  # lower price low
        rsi_vals[32] = 36.0  # higher RSI low
        df_div = pd.DataFrame(
            {"Open": closes, "High": highs, "Low": lows, "Close": closes, "Volume": np.full(n, 1000)},
            index=dates,
        )
        div = detect_rsi_divergence(df_div, pd.Series(rsi_vals, index=dates), lookback=50, swing_window=5)
        self.assertIsNotNone(div["bullish"])
        self.assertEqual(div["bullish"]["prior_low"], 95.0)
        self.assertEqual(div["bullish"]["recent_low"], 90.0)

        # Liquidity sweep: recent bar wicks below prior swing low (95.0) and closes above it
        df_sweep = df_div.copy()
        df_sweep.iloc[48, df_sweep.columns.get_loc("Low")] = 88.0
        df_sweep.iloc[48, df_sweep.columns.get_loc("Close")] = 96.0
        sweeps = detect_liquidity_sweeps(df_sweep, lookback=50, swing_window=5, recent_bars=5)
        self.assertIsNotNone(sweeps["bullish"])
        self.assertEqual(sweeps["bullish"]["swept_level"], 90.0)

        # Volatility ranges
        df_vol = _make_sample_ohlcv(100, trend=0.4)
        vr = compute_volatility_ranges(
            cmp=float(df_vol["Close"].iloc[-1]),
            closes=df_vol["Close"],
            atr_14=calculate_atr(df_vol),
        )
        self.assertIsNotNone(vr)
        self.assertEqual(len(vr["bands"]), 3)
        self.assertGreater(vr["annualized_volatility_pct"], 0.0)


class TestNifty500BacktesterPhase2(unittest.TestCase):
    def test_nifty500_universe_loads_500_constituents(self):
        from backend.backtest.universe import load_nifty500_constituents

        items = load_nifty500_constituents()
        self.assertGreaterEqual(len(items), 490)
        self.assertTrue(all(it["yf_symbol"].endswith(".NS") for it in items))

    def test_backtester_no_lookahead_costs_and_api_persistence(self):
        from backend.backtest.engine import Nifty500Backtester, compute_causal_technical_score_series

        # Create 3-year synthetic universe (2 trending stocks + benchmark)
        rows = 520
        dates = pd.date_range("2023-01-02", periods=rows, freq="B", tz="UTC")
        t = np.arange(rows, dtype=float)
        # Stock A: downtrend then moderate uptrend with realistic pullbacks (triggers entries & exits)
        close_a = 1000.0 - 0.3 * np.minimum(t, 220) + 0.35 * np.maximum(0.0, t - 220) + 18.0 * np.sin(t * 0.22)
        df_a = pd.DataFrame(
            {
                "Open": close_a - 1.5,
                "High": close_a + 4.0,
                "Low": close_a - 4.0,
                "Close": close_a,
                "Volume": np.full(rows, 500_000),
            },
            index=dates,
        )
        close_b = 500.0 + 0.25 * t + 12.0 * np.cos(t * 0.20)
        df_b = pd.DataFrame(
            {
                "Open": close_b - 1.0,
                "High": close_b + 3.0,
                "Low": close_b - 3.0,
                "Close": close_b,
                "Volume": np.full(rows, 400_000),
            },
            index=dates,
        )
        bench_df = pd.DataFrame({"Close": 18000.0 + 10.0 * t}, index=dates)

        # 1. Verify causal score has zero look-ahead bias
        s_full, _ = compute_causal_technical_score_series(df_a)
        df_a_mut = df_a.copy()
        df_a_mut.iloc[350:, df_a_mut.columns.get_loc("Close")] *= 3.0
        s_mut, _ = compute_causal_technical_score_series(df_a_mut)
        pd.testing.assert_series_equal(s_full.iloc[:350], s_mut.iloc[:350])

        # 2. Verify transaction costs & slippage strictly reduce final equity
        bt = Nifty500Backtester()
        res_low_cost = bt.run_backtest(
            years=3,
            cost_bps=0.0,
            slippage_bps=0.0,
            universe_data={"STKA.NS": df_a, "STKB.NS": df_b},
            benchmark_df=bench_df,
        )
        res_high_cost = bt.run_backtest(
            years=3,
            cost_bps=50.0,
            slippage_bps=30.0,
            universe_data={"STKA.NS": df_a, "STKB.NS": df_b},
            benchmark_df=bench_df,
        )
        self.assertGreater(res_high_cost["metrics"]["number_of_trades"], 0)
        self.assertGreater(
            res_low_cost["metrics"]["final_equity"], res_high_cost["metrics"]["final_equity"]
        )
        self.assertIsNotNone(res_high_cost["metrics"]["hit_rate_pct"])
        self.assertIsNotNone(res_high_cost["metrics"]["sharpe_ratio"])
        self.assertIsNotNone(res_high_cost["benchmark"]["total_return_pct"])
        self.assertTrue(len(res_high_cost["limitations"]) >= 3)

        # 3. Verify POST /api/backtest and GET /api/backtest persistence
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "bt.db"
            repo = SnapshotRepository(database_url=f"sqlite:///{db_path}")
            try:
                svc_mock = MagicMock()
                svc_mock.repository = repo
                bt_mock = MagicMock()
                bt_mock.run_backtest.return_value = res_high_cost
                with patch("backend.server.get_default_service", return_value=svc_mock), patch(
                    "backend.server.get_default_backtester", return_value=bt_mock
                ):
                    client = TestClient(app)
                    post_r = client.post("/api/backtest", json={"years": 3, "max_symbols": 50})
                    self.assertEqual(post_r.status_code, 200)
                    self.assertTrue(post_r.json()["data"]["persistence"]["persisted"])

                    get_r = client.get("/api/backtest")
                    self.assertEqual(get_r.status_code, 200)
                    self.assertEqual(get_r.json()["count"], 1)
                    self.assertEqual(
                        get_r.json()["runs"][0]["number_of_trades"],
                        res_high_cost["metrics"]["number_of_trades"],
                    )
            finally:
                repo.close()


class TestPhase3InsightLayer(unittest.TestCase):
    def test_factor_explainability_reconstruction(self):
        res = compute_quant_scores(
            cmp=1500.0,
            ema50=1450.0,
            ema200=1400.0,
            rsi=48.0,
            macd_hist=3.0,
            pe=20.0,
            roe=22.0,
            debt_to_equity=0.2,
            promoter_pledge=None,
            pcr=None,
            delivery_pct=None,
            risk_reward_ratio=2.5,
        )
        expl = res["explainability"]
        self.assertGreater(len(expl["raised_by"]), 0)
        self.assertEqual(len(expl["lowered_by"]), 0)
        self.assertIn("promoter_pledge", expl["excluded"])
        reconstructed = 50.0 + sum(f["weighted_delta"] for f in res["factor_breakdown"])
        self.assertAlmostEqual(round(reconstructed), res["overall"], delta=1)

    def test_risk_flags_trigger_and_unavailable_states(self):
        from datetime import date
        from backend.insights.risk_flags import evaluate_risk_flags

        # Thin liquidity + high pledge + rising debt + imminent earnings
        dates = pd.date_range("2026-11-01", periods=20, freq="B")
        df_thin = pd.DataFrame(
            {
                "Open": np.full(20, 100.0),
                "High": np.full(20, 101.0),
                "Low": np.full(20, 99.0),
                "Close": np.full(20, 100.0),
                "Volume": np.full(20, 5_000),  # 5,000 * 100 = ₹5 Lakh/day (< ₹1 Cr)
            },
            index=dates,
        )
        rf = evaluate_risk_flags(
            df=df_thin,
            promoter_pledge_pct=28.5,
            debt_to_equity=1.8,
            debt_change_pct=25.0,
            next_earnings_date="2026-12-12",
            reference_date=date(2026, 12, 5),
        )
        self.assertEqual(rf["active_count"], 4)
        self.assertEqual(rf["verified_count"], 4)
        statuses = {f["id"]: f["status"] for f in rf["flags"]}
        self.assertEqual(statuses["high_pledge"], "HIGH")
        self.assertEqual(statuses["rising_debt"], "HIGH")
        self.assertEqual(statuses["low_liquidity"], "HIGH")
        self.assertEqual(statuses["upcoming_earnings"], "MEDIUM")

        # Missing inputs must report UNAVAILABLE rather than CLEAR
        rf_missing = evaluate_risk_flags(
            df=None,
            promoter_pledge_pct=None,
            debt_to_equity=None,
            debt_change_pct=None,
            next_earnings_date=None,
        )
        self.assertEqual(rf_missing["verified_count"], 0)
        self.assertTrue(all(f["status"] == "UNAVAILABLE" for f in rf_missing["flags"]))

    def test_peer_comparison_matches_nifty500_industry(self):
        from backend.insights.peer_comparison import compute_peer_comparison
        from backend.providers.base import FieldSnapshot, FundamentalsProvider, FundamentalsResult

        class FakeFundProv(FundamentalsProvider):
            def fetch_fundamentals(self, symbol: str) -> FundamentalsResult:
                vals = {
                    "TCS.NS": (28.0, 12.0, 45.0),
                    "WIPRO.NS": (22.0, 4.0, 16.0),
                    "HCLTECH.NS": (26.0, 8.0, 24.0),
                }
                pe, pb, roe = vals.get(symbol, (24.0, 5.0, 20.0))
                return FundamentalsResult(
                    company_name=symbol,
                    fields={
                        "pe_ratio": FieldSnapshot(value=pe, as_of="2026-12-05T00:00:00Z", source="fake", status="ok"),
                        "pb_ratio": FieldSnapshot(value=pb, as_of="2026-12-05T00:00:00Z", source="fake", status="ok"),
                        "roe_pct": FieldSnapshot(value=roe, as_of="2026-12-05T00:00:00Z", source="fake", status="ok"),
                        "roce_pct": FieldSnapshot(value=None, source="unavailable", status="unavailable"),
                    },
                )

        comp = compute_peer_comparison(
            ticker="INFY",
            stock_fundamentals={"pe_ratio": 25.0, "pb_ratio": 7.0, "roe_pct": 30.0, "roce_pct": None},
            fundamentals_provider=FakeFundProv(),
            max_peers=3,
        )
        self.assertEqual(comp["status"], "ok")
        self.assertEqual(comp["peers_count"], 3)
        self.assertIsNotNone(comp["medians"]["pe_ratio"])
        self.assertIsNone(comp["medians"]["roce_pct"])  # No ROCE proxy

    def test_groq_explainer_rejects_and_regenerates_unsupported_numbers(self):
        from backend.insights.groq_explainer import GroundedGroqExplainer, validate_grounded_explanation

        df = _make_sample_ohlcv(220, trend=0.4)
        analysis = analyze_stock_from_data(
            "INFY",
            "INFY.NS",
            df,
            {"longName": "Infosys Ltd", "trailingPE": 25.0, "returnOnEquity": 0.28},
        )
        cmp_val = analysis["cmp"]
        score_val = analysis["quant_scores"]["overall"]
        conf_val = analysis["quant_scores"]["confidence"]["score_pct"]

        # 1. Validator catches hallucinated numbers
        ok_bad, bad_nums = validate_grounded_explanation(
            f"INFY has a 71% win rate and target ₹9999.99.", analysis
        )
        self.assertFalse(ok_bad)
        self.assertIn("71", bad_nums)
        self.assertIn("9999.99", bad_nums)

        # 2. Explainer rejects draft 1 (unsupported 71%) and accepts grounded draft 2
        drafts = [
            f"INFY at ₹{cmp_val} has a 71% probability of rally.",
            f"INFY (CMP ₹{cmp_val}) shows a setup score of {score_val}/100 with {conf_val}% data confidence.",
        ]
        calls = [0]

        def fake_groq(messages):
            idx = calls[0]
            calls[0] += 1
            return drafts[idx]

        explainer = GroundedGroqExplainer(api_key="test_key", client_fn=fake_groq, max_attempts=2)
        out = explainer.explain(analysis)
        self.assertEqual(out["mode"], "groq_validated")
        self.assertTrue(out["validated"])
        self.assertEqual(out["attempts"], 2)
        self.assertIn("71", out["rejected_numbers"])

        # 3. If all drafts fail validation, deterministic fallback is used and validated
        always_bad = GroundedGroqExplainer(
            api_key="test_key",
            client_fn=lambda _: "Guaranteed 88.8% win rate and ₹99999 target!",
            max_attempts=2,
        )
        fb = always_bad.explain(analysis)
        self.assertEqual(fb["mode"], "deterministic_fallback")
        self.assertTrue(fb["validated"])
        self.assertIn("88.8", fb["rejected_numbers"])


class TestTerminalDistServing(unittest.TestCase):
    def test_terminal_serves_built_react_app(self):
        dist_index = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "index.html"
        self.assertTrue(dist_index.exists(), "frontend/dist/index.html must exist after npm run build")
        client = TestClient(app)
        resp = client.get("/terminal/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers.get("content-type", ""))
        self.assertIn('<div id="root"></div>', resp.text)


class TestPhase4ProductFeatures(unittest.TestCase):
    def _build_mock_service(self, repo: SnapshotRepository, pe_map=None, price_override=None):
        pe_map = pe_map or {"RELIANCE": 24.0, "TCS": 28.0, "WEAKCO": 95.0}
        price_override = price_override or {}

        class FakeSvc:
            def __init__(self):
                self.repository = repo

            def analyze_stock(self, ticker_input: str, persist: bool = True, include_peers: bool = True):
                sym = ticker_input.strip().upper()
                trend = -0.6 if sym == "WEAKCO" else 0.5
                df = _make_sample_ohlcv(220, trend=trend)
                if sym in price_override:
                    df.iloc[-1, df.columns.get_loc("Close")] = price_override[sym]
                info = {
                    "longName": f"{sym} Ltd",
                    "sector": "Energy" if sym == "RELIANCE" else "Technology",
                    "trailingPE": pe_map.get(sym, 22.0),
                    "debtToEquity": 190.0 if sym == "WEAKCO" else 20.0,
                    "returnOnEquity": 0.03 if sym == "WEAKCO" else 0.25,
                }
                return analyze_stock_from_data(sym, f"{sym}.NS", df, info=info)

        return FakeSvc()

    def test_auth_watchlist_portfolio_alerts_compare_and_screener(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "phase4.db"
            repo = SnapshotRepository(database_url=f"sqlite:///{db_path}")
            fake_svc = self._build_mock_service(repo)

            try:
                with patch("backend.server.get_default_service", return_value=fake_svc), patch(
                    "backend.server.fetch_live_stock_analysis",
                    side_effect=lambda t: fake_svc.analyze_stock(t),
                ):
                    client = TestClient(app)

                    # 1. Auth signup, login, /me, and 401
                    r_unauth = client.get("/api/auth/me")
                    self.assertEqual(r_unauth.status_code, 401)

                    r_signup = client.post(
                        "/api/auth/signup",
                        json={"email": "trader@example.com", "password": "secret123", "full_name": "Meet Trader"},
                    )
                    self.assertEqual(r_signup.status_code, 200)
                    token = r_signup.json()["access_token"]
                    headers = {"Authorization": f"Bearer {token}"}

                    r_login = client.post(
                        "/api/auth/login",
                        json={"email": "trader@example.com", "password": "secret123"},
                    )
                    self.assertEqual(r_login.status_code, 200)

                    r_me = client.get("/api/auth/me", headers=headers)
                    self.assertEqual(r_me.status_code, 200)
                    self.assertEqual(r_me.json()["user"]["email"], "trader@example.com")

                    # 2. Watchlist CRUD
                    r_w_add = client.post("/api/watchlist", json={"ticker": "RELIANCE", "notes": "Core"}, headers=headers)
                    self.assertEqual(r_w_add.status_code, 200)
                    r_w_list = client.get("/api/watchlist", headers=headers)
                    self.assertEqual(len(r_w_list.json()["items"]), 1)
                    r_w_del = client.delete("/api/watchlist/RELIANCE", headers=headers)
                    self.assertEqual(r_w_del.status_code, 200)

                    # 3. Chart series returned on /api/stock/{ticker}
                    r_stock = client.get("/api/stock/RELIANCE", headers=headers)
                    self.assertEqual(r_stock.status_code, 200)
                    chart = r_stock.json()["data"]["chart_series"]
                    self.assertEqual(len(chart["candles"]), 220)
                    self.assertGreater(len(chart["ema50"]), 0)
                    self.assertGreater(len(chart["ema200"]), 0)

                    # 4. Compare & Filterable Screener
                    r_cmp = client.get("/api/compare?tickers=RELIANCE,TCS,WEAKCO")
                    self.assertEqual(r_cmp.status_code, 200)
                    self.assertEqual(r_cmp.json()["count"], 3)

                    r_scr = client.post(
                        "/api/screener",
                        json={"tickers": ["RELIANCE", "TCS", "WEAKCO"], "min_score": 60, "max_pe": 35},
                    )
                    self.assertEqual(r_scr.status_code, 200)
                    matched_syms = [row["ticker"] for row in r_scr.json()["results"]]
                    self.assertIn("RELIANCE", matched_syms)
                    self.assertNotIn("WEAKCO", matched_syms)

                    # 5. NivMantra Portfolio scoring & weak holding flagging
                    client.post(
                        "/api/portfolio/holdings",
                        json={"ticker": "RELIANCE", "quantity": 10, "avg_buy_price": 1000.0},
                        headers=headers,
                    )
                    client.post(
                        "/api/portfolio/holdings",
                        json={"ticker": "WEAKCO", "quantity": 20, "avg_buy_price": 950.0},
                        headers=headers,
                    )
                    r_port = client.get("/api/portfolio/scored", headers=headers)
                    self.assertEqual(r_port.status_code, 200)
                    pdata = r_port.json()["data"]
                    self.assertGreaterEqual(pdata["weak_count"], 1)
                    weak_row = next(h for h in pdata["holdings"] if h["ticker"] == "WEAKCO")
                    self.assertTrue(weak_row["is_weak"])
                    self.assertGreater(len(weak_row["weak_reasons"]), 0)

                    # 6. Alerts (stop_breach + score_change)
                    r_a1 = client.post(
                        "/api/alerts",
                        json={"ticker": "RELIANCE", "rule_type": "stop_breach", "threshold": 99999.0},
                        headers=headers,
                    )
                    self.assertEqual(r_a1.status_code, 200)
                    r_a2 = client.post(
                        "/api/alerts",
                        json={
                            "ticker": "RELIANCE",
                            "rule_type": "score_change",
                            "threshold": 5,
                            "baseline_score": 10,
                        },
                        headers=headers,
                    )
                    self.assertEqual(r_a2.status_code, 200)

                    r_eval = client.post("/api/alerts/evaluate", headers=headers)
                    self.assertEqual(r_eval.status_code, 200)
                    self.assertEqual(r_eval.json()["triggered_count"], 2)

                    r_alerts = client.get("/api/alerts", headers=headers)
                    self.assertEqual(len(r_alerts.json()["events"]), 2)
            finally:
                repo.close()
