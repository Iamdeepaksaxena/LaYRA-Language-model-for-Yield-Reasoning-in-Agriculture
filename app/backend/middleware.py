"""Cross-cutting HTTP concerns: request ids, access logging, rate limiting."""
from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

log = logging.getLogger("layra.http")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Adds X-Request-ID and X-Process-Time headers and writes one access-log line per request."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.1f}"
        if request.url.path.startswith("/api"):
            log.info("%s %s -> %s %.0fms rid=%s", request.method, request.url.path,
                     response.status_code, elapsed_ms, request_id)
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window limiter per client IP, applied to POST /api/* (the expensive calls).

    In-memory, so it is per-process. For several workers/replicas swap the store for Redis.
    """

    def __init__(self, app, limit_per_minute: int, window_seconds: float = 60.0):
        super().__init__(app)
        self._limit = limit_per_minute
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        if self._limit <= 0 or request.method != "POST" or not request.url.path.startswith("/api"):
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        now = time.monotonic()
        hits = self._hits[client]
        while hits and now - hits[0] > self._window:
            hits.popleft()
        if len(hits) >= self._limit:
            retry_after = max(1, int(self._window - (now - hits[0])))
            return JSONResponse(
                {"detail": f"Rate limit exceeded: {self._limit} requests/minute. Retry in {retry_after}s."},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        hits.append(now)
        return await call_next(request)
