"""
Phase 5 Engineering Quality Tests (pytest):
- Explicit CORS (no wildcard with credentials)
- .env settings & no hardcoded secrets in production
- Input validation, structured error handling & X-Request-ID
- Structured JSON logging formatter
"""
import json
import logging
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from backend.infra.logging_config import JsonLogFormatter
from backend.server import app
from backend.settings import DEFAULT_DEV_CORS_ORIGINS, parse_cors_origins, resolve_jwt_secret


def test_cors_disallows_wildcard_and_enforces_explicit_origins():
    parsed = parse_cors_origins("*, https://app.example.com/")
    assert "*" not in parsed
    assert parsed == ["https://app.example.com"]

    assert parse_cors_origins("*") == DEFAULT_DEV_CORS_ORIGINS

    client = TestClient(app)
    allowed_resp = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert allowed_resp.status_code == 200
    assert allowed_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert allowed_resp.headers.get("access-control-allow-credentials") == "true"

    blocked_resp = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert blocked_resp.status_code == 200
    assert blocked_resp.headers.get("access-control-allow-origin") is None


def test_jwt_secret_requires_env_in_production_and_has_no_static_dev_secret():
    with pytest.raises(RuntimeError):
        resolve_jwt_secret("production", "")

    dev1 = resolve_jwt_secret("development", "")
    dev2 = resolve_jwt_secret("development", "")
    assert len(dev1) >= 32
    assert dev1 != dev2  # Ephemeral, not a static hardcoded string


def test_input_validation_and_structured_error_handling():
    client = TestClient(app, raise_server_exceptions=False)

    # Invalid ticker format rejected with clean 400 JSON + request_id
    r_bad_ticker = client.get("/api/stock/BAD$TICKER!@#")
    assert r_bad_ticker.status_code == 400
    body = r_bad_ticker.json()
    assert body["success"] is False
    assert "request_id" in body
    assert r_bad_ticker.headers.get("X-Request-ID") == body["request_id"]

    # Invalid email rejected with structured 422 JSON
    r_bad_email = client.post(
        "/api/auth/signup",
        json={"email": "not-an-email", "password": "secret123", "full_name": "Tester"},
    )
    assert r_bad_email.status_code == 422
    assert r_bad_email.json()["success"] is False
    assert r_bad_email.json()["detail"] == "Request validation failed."

    # Unhandled exception returns safe 500 JSON without leaking stack trace
    with patch("backend.server.fetch_live_stock_analysis", side_effect=RuntimeError("db password leak")):
        r_err = client.get("/api/stock/RELIANCE")
        assert r_err.status_code == 500
        err_json = r_err.json()
        assert err_json["detail"] == "Internal server error."
        assert "db password leak" not in r_err.text


def test_structured_json_log_formatter():
    fmt = JsonLogFormatter()
    record = logging.LogRecord(
        name="stock_intelligence.api",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="HTTP request completed",
        args=(),
        exc_info=None,
    )
    record.request_id = "req123"
    record.method = "GET"
    record.path = "/api/health"
    record.status_code = 200
    record.duration_ms = 4.25

    parsed = json.loads(fmt.format(record))
    assert parsed["level"] == "INFO"
    assert parsed["request_id"] == "req123"
    assert parsed["status_code"] == 200
    assert parsed["duration_ms"] == 4.25


def test_dalalos_api_key_never_exposed_in_public_endpoints(monkeypatch):
    monkeypatch.setenv("DALALOS_API_KEY", "isk_live_super_secret_should_never_leak")
    client = TestClient(app)
    for endpoint in ("/api/health", "/api/methodology"):
        resp = client.get(endpoint)
        assert resp.status_code == 200
        assert "isk_live_super_secret_should_never_leak" not in resp.text
        assert "DALALOS_API_KEY" in resp.text if endpoint == "/api/methodology" else True
