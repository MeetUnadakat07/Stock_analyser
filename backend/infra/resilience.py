"""
Resilience Primitives: Exponential Backoff Retries and Token-Bucket Rate Limiting.
"""
import logging
import random
import threading
import time
from typing import Callable, Optional, Tuple, Type, TypeVar

logger = logging.getLogger(__name__)
T = TypeVar("T")


class RateLimitExceeded(Exception):
    """Raised when a rate limiter cannot acquire a token within max_wait."""


class TokenBucketRateLimiter:
    """Thread-safe token-bucket rate limiter per external data provider."""

    def __init__(
        self,
        rate_per_second: float,
        capacity: int = 5,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ):
        if rate_per_second <= 0:
            raise ValueError("rate_per_second must be positive.")
        if capacity <= 0:
            raise ValueError("capacity must be positive.")

        self.rate = float(rate_per_second)
        self.capacity = float(capacity)
        self._tokens = float(capacity)
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._last_refill = self._clock()
        self._lock = threading.Lock()

    def acquire(self, tokens: float = 1.0, max_wait: Optional[float] = 5.0) -> bool:
        """
        Acquire tokens, blocking up to max_wait total seconds if necessary.
        Returns True if acquired, False if max_wait would be exceeded or reached.
        """
        deadline = (self._clock() + max_wait) if max_wait is not None else None
        while True:
            wait_needed = 0.0
            with self._lock:
                now = self._clock()
                elapsed = max(0.0, now - self._last_refill)
                self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
                self._last_refill = now

                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return True

                deficit = tokens - self._tokens
                wait_needed = deficit / self.rate
                if deadline is not None:
                    remaining = deadline - now
                    if remaining <= 0 or wait_needed > remaining:
                        return False

            self._sleep(wait_needed)


def retry_with_backoff(
    fn: Callable[[], T],
    max_retries: int = 2,
    initial_delay: float = 0.5,
    backoff_factor: float = 2.0,
    jitter: bool = True,
    retry_exceptions: Tuple[Type[BaseException], ...] = (Exception,),
    non_retry_exceptions: Tuple[Type[BaseException], ...] = (),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """
    Execute fn with exponential backoff retries.
    Exceptions in non_retry_exceptions propagate immediately.
    """
    attempt = 0
    delay = initial_delay

    while True:
        try:
            return fn()
        except non_retry_exceptions:
            raise
        except retry_exceptions as exc:
            if attempt >= max_retries:
                raise
            sleep_for = delay * (0.75 + random.random() * 0.5) if jitter else delay
            logger.warning(
                "Attempt %d/%d failed (%s); retrying in %.2fs",
                attempt + 1,
                max_retries + 1,
                exc,
                sleep_for,
            )
            sleep_fn(sleep_for)
            delay *= backoff_factor
            attempt += 1
