"""
Unit & Integration Tests for DalalOS REST Provider (mocked HTTP only — zero live calls).
"""
import json
from unittest.mock import MagicMock
import numpy as np
import pandas as pd
import pytest
import requests

from backend.db.repository import SnapshotRepository
from backend.infra.cache import TTLCache
from backend.infra.resilience import TokenBucketRateLimiter
from backend.insights.peer_comparison import compute_peer_comparison
from backend.providers.base import PriceSeriesResult
from backend.providers.dalalos_provider import (
    DalalOSClient,
    DalalOSDerivativesProvider,
    DalalOSFundamentalsProvider,
)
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
from backend.quant_engine import compute_quant_scores
from backend.scoring_config import FUNDAMENTAL_FACTOR_WEIGHTS
from backend.data_fetcher import StockIntelligenceService


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict, headers: dict = None):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)
        self.headers = headers or ({"X-DalalOS-Credits-Charged": "1"} if status_code == 200 else {})

    def json(self):
        return self._payload


def _reliance_responses():
    return {
        "/stocks/RELIANCE/derivatives-positioning": _FakeResponse(
            200,
            {
                "status": "success",
                "data": {
                    "symbol": "RELIANCE",
                    "trade_date": "2026-11-27",
                    "pcr": 0.649794486691,
                },
                "source": "nse-fo-bhavcopy",
                "cached_at": "2026-11-27T00:00:00+00:00",
                "stale": False,
                "reason_code": None,
            },
        ),
        "/stocks/RELIANCE/quote": _FakeResponse(
            200,
            {
                "status": "success",
                "data": {
                    "nse_symbol": "RELIANCE",
                    "price": 1382.6,
                    "deliv_pct": 54.74,
                },
                "as_of": "2026-11-27",
                "cached_at": "2026-11-27T14:45:05+00:00",
                "source": "nse-bhavcopy",
                "stale": False,
                "reason_code": None,
            },
        ),
        "/stocks/RELIANCE/shareholding": _FakeResponse(
            200,
            {
                "status": "success",
                "data": {
                    "nse_symbol": "RELIANCE",
                    "name": "Reliance Industries Limited",
                    "periods": [
                        {"period_end": "2026-09-30", "promoter_pct": 50.44},
                    ],
                },
                "as_of": "2026-09-30",
                "cached_at": "2026-10-21T16:00:22+00:00",
                "source": "bse-shp",
                "stale": False,
                "reason_code": None,
            },
        ),
        "/stocks/RELIANCE/pledge-trend": _FakeResponse(
            200,
            {
                "status": "success",
                "data": {
                    "nse_symbol": "RELIANCE",
                    "name": "Reliance Industries Limited",
                    "latest_pledged_pct": 0,
                    "periods": [
                        {
                            "period_end": "2026-09-30",
                            "promoter_pct": 50.44,
                            "pledged_pct": 0,
                            "pledge_disclosed": True,
                        }
                    ],
                },
                "as_of": "2026-09-30",
                "cached_at": "2026-10-21T16:00:22+00:00",
                "source": "bse-shp",
                "stale": False,
                "reason_code": None,
            },
        ),
        "/stocks/RELIANCE/peers": _FakeResponse(
            200,
            {
                "status": "success",
                "data": {
                    "query_name": "Reliance Industries Limited",
                    "grain_value": "Refineries & Marketing",
                    "peers": [
                        {
                            "nse_symbol": "RELIANCE",
                            "name": "Reliance Industries Limited",
                            "company_type": "general",
                            "pe": 22.79,
                            "pb": 1.98,
                            "roe": 0.094,
                            "roce": 0.1265,
                            "is_query": True,
                            "null_reasons": {},
                        },
                        {
                            "nse_symbol": "IOC",
                            "name": "Indian Oil Corporation Limited",
                            "company_type": "general",
                            "pe": 4.34,
                            "pb": 0.90,
                            "roe": 0.142,
                            "roce": 0.1655,
                            "is_query": False,
                            "null_reasons": {},
                        },
                        {
                            "nse_symbol": "BPCL",
                            "name": "Bharat Petroleum Corporation Limited",
                            "company_type": "general",
                            "pe": 8.04,
                            "pb": 1.25,
                            "roe": 0.184,
                            "roce": None,  # Must be excluded cleanly from ROCE median
                            "is_query": False,
                            "null_reasons": {"roce": "inputs_unavailable"},
                        },
                    ],
                },
                "as_of": "2026-11-27",
                "cached_at": "2026-11-27T14:45:05+00:00",
                "source": "indian-stock-mcp",
                "stale": False,
                "reason_code": None,
            },
        ),
    }


def _make_sample_df(rows: int = 230) -> pd.DataFrame:
    dates = pd.date_range("2025-11-01", periods=rows, freq="B")
    close = 1300.0 + np.arange(rows) * 0.6 + np.sin(np.arange(rows) * 0.2) * 8.0
    return pd.DataFrame(
        {
            "Open": close - 2.0,
            "High": close + 6.0,
            "Low": close - 6.0,
            "Close": close,
            "Volume": np.full(rows, 8_000_000.0),
        },
        index=dates,
    )


def test_fundamental_weights_sum_to_one_and_roce_scoring():
    assert sum(FUNDAMENTAL_FACTOR_WEIGHTS.values()) == pytest.approx(1.0, abs=1e-9)
    assert "roce_pct" in FUNDAMENTAL_FACTOR_WEIGHTS

    high = compute_quant_scores(cmp=100, ema50=95, ema200=90, rsi=55, macd_hist=1.2, roce=24.0)
    weak = compute_quant_scores(cmp=100, ema50=95, ema200=90, rsi=55, macd_hist=1.2, roce=5.0)
    missing = compute_quant_scores(cmp=100, ema50=95, ema200=90, rsi=55, macd_hist=1.2, roce=None)

    assert high["fundamental"] > weak["fundamental"]
    assert "roce_pct" in missing["explainability"]["excluded"]
    assert "roce_pct" not in high["explainability"]["excluded"]


def test_missing_api_key_returns_unconfigured_with_zero_http_calls():
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(args[0])
        return _FakeResponse(200, {})

    client = DalalOSClient(api_key="", http_get=fake_get)
    fund = DalalOSFundamentalsProvider(client=client).fetch_fundamentals("RELIANCE.NS")
    deriv = DalalOSDerivativesProvider(client=client).fetch_derivatives_and_flows("RELIANCE.NS")

    assert len(calls) == 0
    for key in ("promoter_holding_pct", "promoter_pledge_pct", "roce_pct"):
        assert fund.fields[key].value is None
        assert fund.fields[key].status == "unconfigured"
    for key in ("pcr", "delivery_pct"):
        assert deriv.fields[key].value is None
        assert deriv.fields[key].status == "unconfigured"


def test_dalalos_end_to_end_reliance_and_cache_hit():
    routes = _reliance_responses()
    http_calls = []

    def fake_get(url, params=None, headers=None, timeout=15):
        assert headers["Authorization"] == "Bearer isk_test_secret_12345"
        path = url.replace("https://mcp.dalalos.in/v1", "")
        http_calls.append(path)
        return routes[path]

    cache = TTLCache()
    client = DalalOSClient(
        api_key="isk_test_secret_12345",
        cache=cache,
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=fake_get,
    )

    df = _make_sample_df(230)
    vix_df = pd.DataFrame(
        {"Close": [13.5, 14.0]},
        index=pd.date_range("2026-11-26", periods=2, freq="B"),
    )

    def fake_yf_ticker(sym):
        t = MagicMock()
        if sym == "^INDIAVIX":
            t.history.return_value = vix_df
        else:
            t.history.return_value = df
            t.info = {
                "longName": "Reliance Industries Limited",
                "sector": "Energy",
                "trailingPE": 23.0,
                "priceToBook": 2.0,
                "debtToEquity": 41.0,
                "returnOnEquity": 0.094,
            }
        return t

    repo = SnapshotRepository(database_url="sqlite:///:memory:")
    try:
        svc = StockIntelligenceService(
            price_provider=YFinancePriceProvider(cache=cache, ticker_factory=fake_yf_ticker),
            fundamentals_provider=CompositeFundamentalsProvider(
                primary=YFinanceFundamentalsProvider(cache=cache, ticker_factory=fake_yf_ticker),
                shareholding_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSFundamentalsProvider(client=client),
            ),
            derivatives_provider=CompositeDerivativesProvider(
                vix_provider=YFinanceIndiaVixProvider(cache=cache, ticker_factory=fake_yf_ticker),
                pcr_provider=UpstoxDerivativesProvider(access_token=""),
                delivery_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSDerivativesProvider(client=client),
            ),
            repository=repo,
            cache=cache,
            dalalos_client=client,
        )

        res1 = svc.analyze_stock("RELIANCE")
        assert res1["fundamentals"]["roce_pct"] == 12.65
        assert res1["fundamentals"]["promoter_holding_pct"] == 50.44
        assert res1["fundamentals"]["promoter_pledge_pct"] == 0.0
        assert res1["derivatives_and_flows"]["pcr"] == 0.6498
        assert res1["derivatives_and_flows"]["delivery_pct"] == 54.74
        assert res1["quant_scores"]["sentiment"] is not None

        # Risk flag for promoter pledge is now evaluated (CLEAR), not UNAVAILABLE
        pledge_flag = next(f for f in res1["risk_flags"]["flags"] if f["id"] == "high_pledge")
        assert pledge_flag["status"] == "CLEAR"
        assert pledge_flag["value"] == 0.0

        # Peers fetched via single DalalOS /peers call (cached, reused from fundamentals fetch!)
        pc = res1["peer_comparison"]
        assert pc["source"] == "dalalos"
        assert pc["industry"] == "Refineries & Marketing"
        assert pc["peers_count"] == 2
        assert pc["medians"]["roce_pct"] == 16.55  # Only IOC reported ROCE (BPCL is None)

        # Ensure secret API key never leaks anywhere into payload
        assert "isk_test_secret_12345" not in json.dumps(res1)

        first_call_count = len(http_calls)
        assert first_call_count == 5  # shareholding, pledge-trend, peers, derivatives-positioning, quote (NO duplicate /peers!)

        # Second analyze must hit TTL cache and spend ZERO DalalOS credits (0 HTTP calls)
        res2 = svc.analyze_stock("RELIANCE")
        assert len(http_calls) == first_call_count
        assert res2["data_as_of"]["pcr"]["cached"] is True
        assert res2["data_as_of"]["roce_pct"]["cached"] is True
    finally:
        repo.close()


@pytest.mark.parametrize("flag_value", ["withheld", "not_for_redistribution"])
def test_exchange_prices_restriction_marks_delivery_unavailable(flag_value):
    def fake_get(url, **kwargs):
        if "/derivatives-positioning" in url:
            return _FakeResponse(200, {"status": "success", "data": {"pcr": 0.91}, "as_of": "2026-11-27"})
        return _FakeResponse(
            200,
            {
                "status": "success",
                "exchange_prices": flag_value,
                "data": {"nse_symbol": "RELIANCE", "deliv_pct": 54.74},
                "as_of": "2026-11-27",
            },
        )

    client = DalalOSClient(
        api_key="isk_test_key",
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=fake_get,
    )
    deriv = DalalOSDerivativesProvider(client=client).fetch_derivatives_and_flows("RELIANCE")
    assert deriv.fields["pcr"].status == "ok"
    assert deriv.fields["delivery_pct"].value is None
    assert deriv.fields["delivery_pct"].status == "unavailable"
    assert flag_value in (deriv.fields["delivery_pct"].note or "")


def test_roce_derived_from_financials_fallback_and_bank_exclusion():
    def fake_get(url, **kwargs):
        if "/shareholding" in url:
            return _FakeResponse(200, {"status": "success", "data": {"periods": []}, "reason_code": "no_data"})
        if "/pledge-trend" in url:
            return _FakeResponse(200, {"status": "success", "data": {"periods": []}, "reason_code": "no_data"})
        if "/peers" in url:
            return _FakeResponse(
                200,
                {
                    "status": "success",
                    "data": {"peers": [{"nse_symbol": "TATAMOTORS", "is_query": True, "roce": None}]},
                },
            )
        if "/financials" in url:
            return _FakeResponse(
                200,
                {
                    "status": "success",
                    "as_of": "2026-09-30",
                    "data": {
                        "company_type": "general",
                        "ttm": {"operating_income": 250.0, "period_end": "2026-09-30"},
                        "periods": [
                            {"period_end": "2026-09-30", "balance_sheet": {"total_debt": 400.0, "stockholders_equity": 800.0}},
                            {"period_end": "2026-06-30", "balance_sheet": {"total_debt": 350.0, "stockholders_equity": 750.0}},
                            {"period_end": "2026-03-31", "balance_sheet": {"total_debt": 320.0, "stockholders_equity": 730.0}},
                            {"period_end": "2025-12-31", "balance_sheet": {"total_debt": 310.0, "stockholders_equity": 710.0}},
                            {"period_end": "2025-09-30", "balance_sheet": {"total_debt": 300.0, "stockholders_equity": 500.0}},
                        ],
                    },
                },
            )
        return _FakeResponse(404, {"status": "error", "reason_code": "not_found"})

    client = DalalOSClient(
        api_key="isk_test_key",
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=fake_get,
    )
    res = DalalOSFundamentalsProvider(client=client).fetch_fundamentals("TATAMOTORS")
    # HTTP 200 + reason_code="no_data" -> unavailable (not an error)
    assert res.fields["promoter_holding_pct"].value is None
    assert res.fields["promoter_holding_pct"].status == "unavailable"
    assert res.fields["promoter_pledge_pct"].value is None
    assert res.fields["promoter_pledge_pct"].status == "unavailable"
    # avg_ce = ((400+800) + (300+500)) / 2 = (1200 + 800)/2 = 1000; 250/1000 * 100 = 25.0%
    assert res.fields["roce_pct"].value == 25.0
    assert res.fields["roce_pct"].status == "ok"
    assert "derived" in res.fields["roce_pct"].source
    assert "derived" in (res.fields["roce_pct"].note or "").lower()

    # Bank entity -> ROCE unavailable cleanly
    def bank_get(url, **kwargs):
        if "/peers" in url:
            return _FakeResponse(
                200,
                {
                    "status": "success",
                    "data": {
                        "peers": [
                            {
                                "nse_symbol": "HDFCBANK",
                                "is_query": True,
                                "company_type": "bank",
                                "roce": None,
                                "null_reasons": {"roce": "not_applicable_company_type"},
                            }
                        ]
                    },
                },
            )
        return _FakeResponse(200, {"status": "success", "data": {"periods": []}, "reason_code": "no_data"})

    bank_client = DalalOSClient(
        api_key="isk_test_key",
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=bank_get,
    )
    bank_res = DalalOSFundamentalsProvider(client=bank_client).fetch_fundamentals("HDFCBANK")
    assert bank_res.fields["roce_pct"].value is None
    assert bank_res.fields["roce_pct"].status == "unavailable"


@pytest.mark.parametrize(
    "status_code,reason_code",
    [
        (401, "unauthorized"),
        (402, "quota_exceeded"),
        (403, "surface_not_in_plan"),
        (404, "not_found"),
    ],
)
def test_non_retryable_http_errors_never_retry_and_do_not_crash(status_code, reason_code):
    call_count = [0]

    def fake_get(url, **kwargs):
        call_count[0] += 1
        return _FakeResponse(
            status_code,
            {"status": "error", "error": f"Error {status_code}", "reason_code": reason_code},
        )

    client = DalalOSClient(
        api_key="isk_test_key",
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=fake_get,
        sleep_fn=lambda _: None,
    )
    deriv = DalalOSDerivativesProvider(client=client).fetch_derivatives_and_flows("RELIANCE")
    expected_calls = 1 if status_code == 402 else 2  # 402 trips breaker on first error
    assert call_count[0] == expected_calls
    assert deriv.fields["pcr"].value is None
    assert deriv.fields["pcr"].status == "unavailable"
    assert deriv.fields["delivery_pct"].value is None
    assert deriv.fields["delivery_pct"].status == "unavailable"
    if status_code == 402:
        assert "quota_exhausted" in (deriv.fields["pcr"].note or "")
        assert "quota_exhausted" in (deriv.fields["delivery_pct"].note or "")
    elif status_code in (401, 403):
        assert "auth_error" in (deriv.fields["pcr"].note or "")


def test_429_and_timeout_retry_and_degrade_gracefully():
    attempts = [0]

    def flaky_then_ok(url, **kwargs):
        attempts[0] += 1
        if attempts[0] == 1:
            return _FakeResponse(429, {"status": "error", "reason_code": "rate_limited"})
        return _FakeResponse(200, {"status": "success", "data": {"pcr": 1.12}, "as_of": "2026-11-27"})

    client_ok = DalalOSClient(
        api_key="isk_test_key",
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=flaky_then_ok,
        sleep_fn=lambda _: None,
    )
    env = client_ok.fetch_derivatives_positioning("INFY")
    assert attempts[0] == 2
    assert env["data"]["pcr"] == 1.12

    timeout_attempts = [0]

    def always_timeout(url, **kwargs):
        timeout_attempts[0] += 1
        raise requests.Timeout("timed out")

    client_to = DalalOSClient(
        api_key="isk_test_key",
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=always_timeout,
        sleep_fn=lambda _: None,
    )
    deriv = DalalOSDerivativesProvider(client=client_to).fetch_derivatives_and_flows("INFY")
    # 3 attempts each (1 initial + 2 retries) * 2 endpoints = 6
    assert timeout_attempts[0] == 6
    assert deriv.fields["pcr"].value is None
    assert deriv.fields["pcr"].status == "unavailable"
    assert deriv.fields["delivery_pct"].value is None
    assert deriv.fields["delivery_pct"].status == "unavailable"


def test_limiter_config_waits_across_5_tickers_instead_of_dropping(monkeypatch):
    monkeypatch.setenv("DALALOS_REQUESTS_PER_MIN", "8")
    monkeypatch.setenv("DALALOS_MAX_CONCURRENCY", "2")

    # Deterministic virtual clock + sleep so waiting 5 tickers (~25 calls) runs in <10ms wall time
    now = [1000.0]
    sleeps = []

    def fake_clock():
        return now[0]

    def fake_sleep(dt):
        sleeps.append(dt)
        now[0] += dt

    rpm = 8.0
    limiter = TokenBucketRateLimiter(
        rate_per_second=rpm / 60.0,
        capacity=8,  # >= 7 burst capacity
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )

    tickers = ["ITC", "M&M", "BAJAJ-AUTO", "ADANIENT", "PAYTM"]
    http_calls = []

    def fake_get(url, params=None, headers=None, timeout=15):
        path = url.replace("https://mcp.dalalos.in/v1", "")
        http_calls.append(path)
        sym = path.split("/")[2]
        if path.endswith("/shareholding"):
            return _FakeResponse(200, {"status": "success", "data": {"periods": [{"period_end": "2026-09-30", "promoter_pct": 25.0}]}, "as_of": "2026-09-30"})
        if path.endswith("/pledge-trend"):
            return _FakeResponse(200, {"status": "success", "data": {"latest_pledged_pct": 1.2, "periods": [{"period_end": "2026-09-30", "pledged_pct": 1.2}]}, "as_of": "2026-09-30"})
        if path.endswith("/peers"):
            return _FakeResponse(200, {"status": "success", "data": {"peers": [{"nse_symbol": sym, "is_query": True, "company_type": "general", "roce": 0.22}]}, "as_of": "2026-11-27"})
        if path.endswith("/derivatives-positioning"):
            if sym == "PAYTM":
                return _FakeResponse(200, {"status": "success", "data": None, "reason_code": "no_data"}, headers={"X-DalalOS-Credits-Charged": "0"})
            return _FakeResponse(200, {"status": "success", "data": {"pcr": 0.85, "trade_date": "2026-11-27"}})
        if path.endswith("/quote"):
            return _FakeResponse(200, {"status": "success", "data": {"deliv_pct": 48.0}, "as_of": "2026-11-27"})
        return _FakeResponse(404, {"status": "error", "reason_code": "not_found"})

    cache = TTLCache()
    client = DalalOSClient(
        api_key="isk_test_key",
        cache=cache,
        rate_limiter=limiter,
        http_get=fake_get,
    )
    assert client.requests_per_min == 8.0
    assert client.max_concurrency == 2
    assert client.rate_limiter.capacity >= 7

    df = _make_sample_df(230)
    vix_df = pd.DataFrame({"Close": [14.0]}, index=pd.date_range("2026-11-26", periods=1, freq="B"))

    def fake_yf(sym):
        t = MagicMock()
        if sym == "^INDIAVIX":
            t.history.return_value = vix_df
        else:
            t.history.return_value = df
            t.info = {"longName": sym, "trailingPE": 25.0, "returnOnEquity": 0.20}
        return t

    repo = SnapshotRepository(database_url="sqlite:///:memory:")
    try:
        svc = StockIntelligenceService(
            price_provider=YFinancePriceProvider(cache=cache, ticker_factory=fake_yf),
            fundamentals_provider=CompositeFundamentalsProvider(
                primary=YFinanceFundamentalsProvider(cache=cache, ticker_factory=fake_yf),
                shareholding_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSFundamentalsProvider(client=client),
            ),
            derivatives_provider=CompositeDerivativesProvider(
                vix_provider=YFinanceIndiaVixProvider(cache=cache, ticker_factory=fake_yf),
                pcr_provider=UpstoxDerivativesProvider(access_token=""),
                delivery_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSDerivativesProvider(client=client),
            ),
            repository=repo,
            cache=cache,
            dalalos_client=client,
        )

        results = {sym: svc.analyze_stock(sym) for sym in tickers}
        # Limiter slept cleanly instead of dropping calls!
        assert len(sleeps) > 0
        for sym, res in results.items():
            assert res["fundamentals"]["roce_pct"] == 22.0
            assert res["fundamentals"]["promoter_pledge_pct"] == 1.2
            if sym != "PAYTM":
                assert res["derivatives_and_flows"]["pcr"] == 0.85
            else:
                assert "no_data" in (res["data_as_of"]["pcr"]["note"] or "")
            for meta in res["data_as_of"].values():
                assert "rate limit reached" not in (meta.get("note") or "").lower()
                assert "rate_limited_local" not in (meta.get("note") or "")
        # Verify X-DalalOS-Credits-Charged accumulation (5 tickers * 5 calls - 1 zero-credit PAYTM no_data = 24)
        assert client.credits_charged_total == 24
    finally:
        repo.close()


def test_rate_limit_skip_not_cached_and_second_itc_run_succeeds():
    now = [100.0]
    # Rate limiter initially empty with 0.01 tokens/s so wait (>30s) hits rate_limited_local; then topped up
    limiter = TokenBucketRateLimiter(
        rate_per_second=0.01,
        capacity=1,
        clock_fn=lambda: now[0],
        sleep_fn=lambda dt: now.__setitem__(0, now[0] + dt),
    )
    # Drain initial token
    assert limiter.acquire(max_wait=1.0) is True

    def fake_get(url, **kwargs):
        if "/shareholding" in url:
            return _FakeResponse(200, {"status": "success", "data": {"periods": [{"period_end": "2026-09-30", "promoter_pct": 29.1}]}, "as_of": "2026-09-30"})
        if "/pledge-trend" in url:
            return _FakeResponse(200, {"status": "success", "data": {"latest_pledged_pct": 0.0, "periods": [{"period_end": "2026-09-30", "pledged_pct": 0.0}]}, "as_of": "2026-09-30"})
        if "/peers" in url:
            return _FakeResponse(200, {"status": "success", "data": {"peers": [{"nse_symbol": "ITC", "is_query": True, "company_type": "general", "roce": 0.34}]}, "as_of": "2026-11-27"})
        if "/derivatives-positioning" in url:
            return _FakeResponse(200, {"status": "success", "data": {"pcr": 0.92}, "as_of": "2026-11-27"})
        if "/quote" in url:
            return _FakeResponse(200, {"status": "success", "data": {"deliv_pct": 61.5}, "as_of": "2026-11-27"})
        return _FakeResponse(404, {"status": "error"})

    cache = TTLCache()
    client = DalalOSClient(
        api_key="isk_test_key",
        cache=cache,
        rate_limiter=limiter,
        rate_limit_wait_seconds=30.0,
        http_get=fake_get,
    )
    df = _make_sample_df(230)
    vix_df = pd.DataFrame({"Close": [13.2]}, index=pd.date_range("2026-11-26", periods=1, freq="B"))

    def fake_yf(sym):
        t = MagicMock()
        if sym == "^INDIAVIX":
            t.history.return_value = vix_df
        else:
            t.history.return_value = df
            t.info = {"longName": "ITC Limited", "trailingPE": 27.0, "returnOnEquity": 0.28}
        return t

    repo = SnapshotRepository(database_url="sqlite:///:memory:")
    try:
        svc = StockIntelligenceService(
            price_provider=YFinancePriceProvider(cache=cache, ticker_factory=fake_yf),
            fundamentals_provider=CompositeFundamentalsProvider(
                primary=YFinanceFundamentalsProvider(cache=cache, ticker_factory=fake_yf),
                shareholding_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSFundamentalsProvider(client=client),
            ),
            derivatives_provider=CompositeDerivativesProvider(
                vix_provider=YFinanceIndiaVixProvider(cache=cache, ticker_factory=fake_yf),
                pcr_provider=UpstoxDerivativesProvider(access_token=""),
                delivery_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSDerivativesProvider(client=client),
            ),
            repository=repo,
            cache=cache,
            dalalos_client=client,
        )

        first = svc.analyze_stock("ITC", persist=True)
        assert first["fundamentals"]["roce_pct"] is None
        assert first["data_as_of"]["roce_pct"]["note"] == "rate_limited_local: waited 30s"
        assert first["snapshot"]["persisted"] is False  # Rate-limited run does NOT poison saved snapshots!
        assert len(repo.get_recent_snapshots("ITC")) == 0

        # Refill limiter tokens for second ITC run -> cache wasn't poisoned, so second run succeeds & persists!
        client.rate_limiter = TokenBucketRateLimiter(rate_per_second=50.0, capacity=20)
        second = svc.analyze_stock("ITC", persist=True)
        assert second["fundamentals"]["roce_pct"] == 34.0
        assert second["fundamentals"]["promoter_pledge_pct"] == 0.0
        assert second["derivatives_and_flows"]["pcr"] == 0.92
        assert second["snapshot"]["persisted"] is True
        assert len(repo.get_recent_snapshots("ITC")) == 1
    finally:
        repo.close()


def test_402_daily_circuit_breaker_and_sbin_not_applicable():
    from datetime import datetime, timezone

    current_day = [datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)]
    http_calls = []

    def fake_get(url, **kwargs):
        http_calls.append(url)
        if "INFY" in url:
            return _FakeResponse(402, {"status": "error", "reason_code": "quota_exceeded"})
        if "/peers" in url:
            return _FakeResponse(
                200,
                {
                    "status": "success",
                    "data": {
                        "peers": [
                            {
                                "nse_symbol": "SBIN",
                                "is_query": True,
                                "company_type": "bank",
                                "roce": None,
                                "null_reasons": {"roce": "not_applicable_company_type"},
                            }
                        ]
                    },
                },
            )
        return _FakeResponse(200, {"status": "success", "data": {"periods": []}, "reason_code": "no_data"})

    cache = TTLCache()
    client = DalalOSClient(
        api_key="isk_test_key",
        cache=cache,
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=fake_get,
        now_fn=lambda: current_day[0],
    )

    # First 402 trips breaker immediately; second call on same day makes ZERO HTTP requests
    r1 = client.fetch_shareholding("INFY")
    assert r1["reason_code"] == "quota_exhausted"
    assert len(http_calls) == 1

    r2 = client.fetch_pledge_trend("RELIANCE")
    assert r2["reason_code"] == "quota_exhausted"
    assert "quota_exhausted" in r2["error"]
    assert len(http_calls) == 1  # Instant return, zero outbound HTTP calls!

    # Next UTC day resets breaker cleanly, and SBIN returns ROCE not_applicable
    current_day[0] = datetime(2026, 12, 11, 0, 5, tzinfo=timezone.utc)
    sbin_fund = DalalOSFundamentalsProvider(client=client).fetch_fundamentals("SBIN")
    assert sbin_fund.fields["roce_pct"].value is None
    assert sbin_fund.fields["roce_pct"].status == "unavailable"
    assert "not_applicable" in (sbin_fund.fields["roce_pct"].note or "")
    # Also ensure /financials was NOT called for SBIN (bank)
    assert not any("/financials" in u for u in http_calls)


def test_renamed_symbol_resolution_via_dalalos_search_and_alias_fallback():
    df = _make_sample_df(230)
    vix_df = pd.DataFrame({"Close": [13.5]}, index=pd.date_range("2026-11-26", periods=1, freq="B"))
    search_calls = []
    yf_calls = []

    def fake_yf(sym):
        yf_calls.append(sym)
        t = MagicMock()
        if sym == "^INDIAVIX":
            t.history.return_value = vix_df
        elif sym in ("TATAMOTORS.NS", "TATAMOTORS.BO", "ZOMATO.NS", "ZOMATO.BO"):
            t.history.return_value = pd.DataFrame()
            t.info = {}
        elif sym in ("TMPV.NS", "ETERNAL.NS"):
            t.history.return_value = df
            t.info = {"longName": sym, "trailingPE": 22.0, "returnOnEquity": 0.16}
        else:
            t.history.return_value = pd.DataFrame()
            t.info = {}
        return t

    def fake_dalalos_get(url, params=None, **kwargs):
        if url.endswith("/search"):
            search_calls.append(params.get("q"))
            if params.get("q") == "TATAMOTORS":
                return _FakeResponse(
                    200,
                    {
                        "status": "success",
                        "resolved_via": "rename",
                        "data": {
                            "results": [
                                {
                                    "nse_symbol": "TMPV",
                                    "name": "Tata Motors Passenger Vehicles Limited",
                                    "resolved_via": "rename",
                                }
                            ]
                        },
                    },
                )
        if "/TMPV/" in url and url.endswith("/peers"):
            return _FakeResponse(200, {"status": "success", "data": {"peers": [{"nse_symbol": "TMPV", "is_query": True, "roce": 0.18}]}})
        if "/TMPV/" in url and url.endswith("/shareholding"):
            return _FakeResponse(200, {"status": "success", "data": {"periods": [{"period_end": "2026-09-30", "promoter_pct": 42.5}]}})
        if "/TMPV/" in url and url.endswith("/pledge-trend"):
            return _FakeResponse(200, {"status": "success", "data": {"latest_pledged_pct": 0.0, "periods": [{"period_end": "2026-09-30", "pledged_pct": 0.0}]}})
        if "/TMPV/" in url and url.endswith("/derivatives-positioning"):
            return _FakeResponse(200, {"status": "success", "data": {"pcr": 0.78}})
        if "/TMPV/" in url and url.endswith("/quote"):
            return _FakeResponse(200, {"status": "success", "data": {"deliv_pct": 49.0}})
        return _FakeResponse(200, {"status": "success", "data": None, "reason_code": "no_data"})

    # 1. With DalalOS configured: resolves TATAMOTORS -> TMPV via GET /search and caches 30d
    cache = TTLCache()
    client = DalalOSClient(
        api_key="isk_test_key",
        cache=cache,
        rate_limiter=TokenBucketRateLimiter(rate_per_second=50.0, capacity=20),
        http_get=fake_dalalos_get,
    )
    repo = SnapshotRepository(database_url="sqlite:///:memory:")
    try:
        svc = StockIntelligenceService(
            price_provider=YFinancePriceProvider(cache=cache, ticker_factory=fake_yf, sleep_fn=lambda _: None),
            fundamentals_provider=CompositeFundamentalsProvider(
                primary=YFinanceFundamentalsProvider(cache=cache, ticker_factory=fake_yf),
                shareholding_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSFundamentalsProvider(client=client),
            ),
            derivatives_provider=CompositeDerivativesProvider(
                vix_provider=YFinanceIndiaVixProvider(cache=cache, ticker_factory=fake_yf),
                pcr_provider=UpstoxDerivativesProvider(access_token=""),
                delivery_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSDerivativesProvider(client=client),
            ),
            repository=repo,
            cache=cache,
            dalalos_client=client,
        )
        res = svc.analyze_stock("TATAMOTORS")
        assert res["symbol"] == "TMPV.NS"
        assert res["resolution_note"] == "Resolved TATAMOTORS -> TMPV"
        assert "Resolved TATAMOTORS -> TMPV" in res["notes"]
        assert "Resolved TATAMOTORS -> TMPV" in res["derivatives_and_flows"]["notes"]
        assert res["fundamentals"]["roce_pct"] == 18.0
        assert search_calls == ["TATAMOTORS"]

        # Second call (with expired yf cache) reuses 30-day cached resolution -> 0 new /search calls!
        cache.delete("yf:ohlcv:TATAMOTORS:1y:1d")
        cache.delete("yf:ohlcv:TMPV:1y:1d")
        res2 = svc.analyze_stock("TATAMOTORS")
        assert res2["symbol"] == "TMPV.NS"
        assert len(search_calls) == 1

        # 2. Without DalalOS key: ZOMATO falls back cleanly to SYMBOL_ALIASES -> ETERNAL
        cache_no_key = TTLCache()
        unconf_client = DalalOSClient(api_key="", cache=cache_no_key)
        svc_unconf = StockIntelligenceService(
            price_provider=YFinancePriceProvider(cache=cache_no_key, ticker_factory=fake_yf, sleep_fn=lambda _: None),
            fundamentals_provider=CompositeFundamentalsProvider(
                primary=YFinanceFundamentalsProvider(cache=cache_no_key, ticker_factory=fake_yf),
                shareholding_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSFundamentalsProvider(client=unconf_client),
            ),
            derivatives_provider=CompositeDerivativesProvider(
                vix_provider=YFinanceIndiaVixProvider(cache=cache_no_key, ticker_factory=fake_yf),
                pcr_provider=UpstoxDerivativesProvider(access_token=""),
                delivery_provider=OfficialNseFileProvider(feed_dir=""),
                dalalos_provider=DalalOSDerivativesProvider(client=unconf_client),
            ),
            repository=repo,
            cache=cache_no_key,
            dalalos_client=unconf_client,
        )
        res_zom = svc_unconf.analyze_stock("ZOMATO")
        assert res_zom["symbol"] == "ETERNAL.NS"
        assert res_zom["resolution_note"] == "Resolved ZOMATO -> ETERNAL"
        assert "Resolved ZOMATO -> ETERNAL" in res_zom["notes"]
    finally:
        repo.close()
