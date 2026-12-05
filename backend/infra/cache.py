"""
Pluggable Caching Layer (In-Memory TTL + Optional Redis Backend).
"""
from abc import ABC, abstractmethod
from datetime import datetime, timezone
import json
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

logger = logging.getLogger(__name__)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class CacheBackend(ABC):
    """Abstract cache interface returning (value, cached_at_iso) tuples."""

    name: str = "abstract"

    @abstractmethod
    def get(self, key: str) -> Optional[Tuple[Any, str]]:
        raise NotImplementedError

    @abstractmethod
    def set(self, key: str, value: Any, ttl_seconds: int) -> str:
        """Store value with TTL and return ISO-8601 cached_at timestamp."""
        raise NotImplementedError

    @abstractmethod
    def delete(self, key: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def clear(self) -> None:
        raise NotImplementedError


class TTLCache(CacheBackend):
    """Thread-safe in-memory TTL cache."""

    name = "memory_ttl"

    def __init__(self, clock_fn: Callable[[], float] = time.monotonic):
        self._clock = clock_fn
        self._lock = threading.RLock()
        self._store: Dict[str, Tuple[Any, float, str]] = {}

    def get(self, key: str) -> Optional[Tuple[Any, str]]:
        now = self._clock()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expires_at, cached_at = entry
            if now >= expires_at:
                del self._store[key]
                return None
            return value, cached_at

    def set(self, key: str, value: Any, ttl_seconds: int) -> str:
        if ttl_seconds <= 0:
            return utc_now_iso()
        now = self._clock()
        cached_at = utc_now_iso()
        with self._lock:
            self._store[key] = (value, now + ttl_seconds, cached_at)
        return cached_at

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        now = self._clock()
        with self._lock:
            expired = [k for k, (_, exp, _) in self._store.items() if now >= exp]
            for k in expired:
                del self._store[k]
            return len(self._store)


class RedisCache(CacheBackend):
    """Optional JSON-backed Redis cache."""

    name = "redis"

    def __init__(self, client: Any):
        self._client = client

    def get(self, key: str) -> Optional[Tuple[Any, str]]:
        try:
            raw = self._client.get(key)
            if raw is None:
                return None
            payload = json.loads(raw)
            return payload.get("value"), payload.get("cached_at")
        except Exception as exc:
            logger.warning("Redis get failed for %s: %s", key, exc)
            return None

    def set(self, key: str, value: Any, ttl_seconds: int) -> str:
        cached_at = utc_now_iso()
        if ttl_seconds <= 0:
            return cached_at
        try:
            raw = json.dumps({"value": value, "cached_at": cached_at})
            self._client.setex(key, ttl_seconds, raw)
        except Exception as exc:
            logger.warning("Redis set failed for %s: %s", key, exc)
        return cached_at

    def delete(self, key: str) -> None:
        try:
            self._client.delete(key)
        except Exception:
            pass

    def clear(self) -> None:
        try:
            self._client.flushdb()
        except Exception:
            pass


def create_cache_backend(redis_url: Optional[str] = None) -> CacheBackend:
    """
    Create RedisCache if REDIS_URL is configured and reachable, otherwise fall back
    gracefully to in-memory TTLCache.
    """
    url = redis_url if redis_url is not None else os.getenv("REDIS_URL", "").strip()
    if url:
        try:
            import redis  # type: ignore

            client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2)
            client.ping()
            logger.info("Connected to Redis cache backend.")
            return RedisCache(client)
        except Exception as exc:
            logger.warning("Redis unavailable (%s); falling back to in-memory TTLCache.", exc)
    return TTLCache()
