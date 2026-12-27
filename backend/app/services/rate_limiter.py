"""Bounded sliding-window IP rate limiter middleware (Phase 8 hardened)."""

from collections import defaultdict, deque
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from ..config import get_settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._last_prune: float = time.monotonic()

    def _prune(self, now: float) -> None:
        if now - self._last_prune < 120.0:
            return
        self._last_prune = now
        stale_ips = [ip for ip, q in self._hits.items() if not q or now - q[-1] > 60.0]
        for ip in stale_ips:
            self._hits.pop(ip, None)

    async def dispatch(self, request: Request, call_next):
        if request.url.path in {"/api/health", "/ws/live", "/docs", "/openapi.json"}:
            return await call_next(request)

        settings = get_settings()
        limit = max(30, settings.rate_limit_requests_per_minute)
        now = time.monotonic()
        self._prune(now)

        client_ip = request.client.host if request.client else "unknown"
        bucket = self._hits[client_ip]

        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()

        if len(bucket) >= limit:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry in a moment."},
                headers={"Retry-After": "60"},
            )

        bucket.append(now)
        return await call_next(request)
