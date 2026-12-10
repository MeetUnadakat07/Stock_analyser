"""
Environment-Driven Application Settings (.env).

No secrets or credentials are hardcoded in source. In production (APP_ENV=production),
JWT_SECRET_KEY must be explicitly provided via environment variables.
"""
import logging
import os
import secrets
from typing import List
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_DEV_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]


def parse_cors_origins(raw_origins: str) -> List[str]:
    """Parse comma-separated CORS origins and disallow wildcard '*'."""
    if not raw_origins or not raw_origins.strip():
        return list(DEFAULT_DEV_CORS_ORIGINS)
    origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]
    filtered = [o for o in origins if o != "*"]
    if "*" in origins:
        logger.warning("Wildcard '*' CORS origin ignored because credentials are enabled.")
    return filtered or list(DEFAULT_DEV_CORS_ORIGINS)


def resolve_jwt_secret(app_env: str, raw_secret: str) -> str:
    """Load JWT secret from env; generate ephemeral dev secret only outside production."""
    secret = (raw_secret or "").strip()
    if secret:
        return secret
    if app_env.lower() == "production":
        raise RuntimeError("JWT_SECRET_KEY environment variable is required in production.")
    logger.warning(
        "JWT_SECRET_KEY not set; generated an ephemeral per-process development secret."
    )
    return secrets.token_urlsafe(32)


class AppSettings:
    def __init__(self) -> None:
        self.app_env: str = os.getenv("APP_ENV", "development").strip().lower()
        self.log_level: str = os.getenv("LOG_LEVEL", "INFO").strip().upper()
        self.cors_origins: List[str] = parse_cors_origins(os.getenv("CORS_ORIGINS", ""))
        self.jwt_secret_key: str = resolve_jwt_secret(
            self.app_env, os.getenv("JWT_SECRET_KEY", "")
        )
        self.jwt_expiry_hours: int = int(os.getenv("JWT_EXPIRY_HOURS", "24"))
        self.database_url: str = os.getenv("DATABASE_URL", "").strip()
        self.redis_url: str = os.getenv("REDIS_URL", "").strip()
        self.groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
        self.dalalos_api_key: str = os.getenv("DALALOS_API_KEY", "").strip()
        self.dalalos_requests_per_min: float = float(
            os.getenv("DALALOS_REQUESTS_PER_MIN", "8") or 8
        )
        self.dalalos_max_concurrency: int = max(
            1, int(os.getenv("DALALOS_MAX_CONCURRENCY", "2") or 2)
        )


settings = AppSettings()
