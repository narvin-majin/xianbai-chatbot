"""Sliding-window in-memory rate limiter for owner login attempts."""

import math
import threading
import time
from collections import deque


class LoginRateLimiter:
    """Tracks failed login attempts per client key inside a rolling window."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = {}

    def _prune(self, key: str, now: float, window_seconds: int) -> deque[float]:
        bucket = self._attempts.setdefault(key, deque())
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def check_allowed(
        self,
        key: str,
        *,
        max_attempts: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Return (is_allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            bucket = self._prune(key, now, window_seconds)
            if len(bucket) >= max_attempts:
                retry_after = max(1, math.ceil((bucket[0] + window_seconds) - now))
                return False, retry_after
            return True, 0

    def record_failure(self, key: str, *, window_seconds: int) -> None:
        """Record a failed authentication attempt."""
        now = time.monotonic()
        with self._lock:
            bucket = self._prune(key, now, window_seconds)
            bucket.append(now)

    def reset(self, key: str | None = None) -> None:
        """Clear rate-limit history for a key (or all keys in tests)."""
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)


login_rate_limiter = LoginRateLimiter()
