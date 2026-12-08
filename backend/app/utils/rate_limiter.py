"""Thread-safe sliding-window in-memory rate limiter for public & auth abuse protection."""

from collections import defaultdict, deque
from functools import wraps
import threading
import time
from flask import current_app, request
from .validators import error_response

_LOCK = threading.Lock()
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def reset_rate_limiter() -> None:
    """Clear all rate-limit buckets (useful in isolated tests)."""
    with _LOCK:
        _BUCKETS.clear()


def _client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def rate_limit(scope: str, max_requests: int = 30, window_seconds: int = 60):
    """Apply a per-IP sliding-window rate limit when RATE_LIMIT_ENABLED is True."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_app.config.get("RATE_LIMIT_ENABLED", True):
                return fn(*args, **kwargs)

            now = time.monotonic()
            cutoff = now - window_seconds
            key = f"{scope}:{_client_ip()}"

            with _LOCK:
                bucket = _BUCKETS[key]
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if len(bucket) >= max_requests:
                    return error_response(
                        "Too many requests. Please wait a moment and try again.",
                        429,
                    )
                bucket.append(now)

            return fn(*args, **kwargs)

        return wrapper

    return decorator
