"""Fixed-window rate limiter. Uses Redis when REDIS_URL is set, otherwise in-process memory."""
import threading
import time

from fastapi import Request

from .config import settings
from .errors import AppError

_lock = threading.Lock()
_buckets: dict[str, tuple[int, float]] = {}
_redis = None
if settings.redis_url:
    try:  # pragma: no cover - requires redis
        import redis

        _redis = redis.Redis.from_url(settings.redis_url)
    except Exception:
        _redis = None


def hit(key: str, limit: int, window: int) -> bool:
    """Record a hit; return True if within limit."""
    if _redis is not None:  # pragma: no cover
        try:
            n = _redis.incr(f"rl:{key}")
            if n == 1:
                _redis.expire(f"rl:{key}", window)
            return n <= limit
        except Exception:
            pass
    now = time.monotonic()
    with _lock:
        count, reset = _buckets.get(key, (0, now + window))
        if now > reset:
            count, reset = 0, now + window
        count += 1
        _buckets[key] = (count, reset)
        return count <= limit


def reset_all() -> None:
    with _lock:
        _buckets.clear()


def rate_limit(name: str, limit: int, window: int = 60):
    def dep(request: Request):
        ip = request.client.host if request.client else "unknown"
        if not hit(f"{name}:{ip}", limit, window):
            raise AppError("Too many attempts. Please wait a minute and try again.", "rate_limited", 429)
    return dep
