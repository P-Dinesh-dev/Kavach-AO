"""Per-user (or per-IP when nobody is signed in) rate limits for the /api/ routes. Pure ASGI, stdlib only.

Buckets (requests per window):
- heavy:   POST /api/scans, /api/hunts, /api/sweeps, /api/twins, /api/rootcause*  (10 per minute)
- check:   POST /api/check, per IP                                                 (20 per minute)
- login:   POST /api/auth/login, per IP                                            (20 per minute)
- default: every other /api/ request                                               (300 per minute)

Over the limit: 429 {"detail": "Too many requests. Try again in N seconds."} with a Retry-After header.
Memory is per process, which is fine for this single-instance API.
"""

from __future__ import annotations

import math
import re
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .auth import Auth

MAX_TRACKED_KEYS = 10_000
HEAVY_PATHS = re.compile(r"^/api/(scans|hunts|sweeps|twins)$|^/api/rootcause(/.*)?$")


@dataclass(frozen=True)
class RateLimits:
    heavy_per_min: int = 10
    check_per_min: int = 20
    login_per_min: int = 20
    default_per_min: int = 300
    window_s: float = 60.0


class SlidingWindow:
    """At most `limit` hits per key in any `window_s` seconds."""

    def __init__(self, limit: int, window_s: float, clock: Callable[[], float] | None = None) -> None:
        self.limit = limit
        self.window_s = window_s
        self._clock = clock or time.monotonic
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str) -> int:
        """0 when the hit is allowed. Otherwise the whole seconds to wait before the next one is allowed."""
        now = self._clock()
        if len(self._hits) > MAX_TRACKED_KEYS:
            self._hits = {k: q for k, q in self._hits.items() if q and now - q[-1] < self.window_s}
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] >= self.window_s:
            q.popleft()
        if len(q) >= self.limit:
            return max(1, math.ceil(self.window_s - (now - q[0])))
        q.append(now)
        return 0


def classify(method: str, path: str, limits: RateLimits) -> tuple[str, int] | None:
    """(bucket name, limit per window) for a request, or None when it is not rate limited."""
    if not path.startswith("/api/") or method == "OPTIONS":
        return None
    if method == "POST":
        if HEAVY_PATHS.match(path):
            return "heavy", limits.heavy_per_min
        if path == "/api/check":
            return "check", limits.check_per_min
        if path == "/api/auth/login":
            return "login", limits.login_per_min
    return "default", limits.default_per_min


class RateLimitMiddleware:
    """Must sit inside AuthMiddleware, so that the signed-in user is known when the limit is checked."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        limits: RateLimits,
        auth: Auth,
        on_event: Callable[[Scope, str, int, dict[str, Any]], Any] | None = None,
    ) -> None:
        self.app = app
        self.limits = limits
        self.auth = auth
        self.on_event = on_event
        self._windows = {
            "heavy": SlidingWindow(limits.heavy_per_min, limits.window_s),
            "check": SlidingWindow(limits.check_per_min, limits.window_s),
            "login": SlidingWindow(limits.login_per_min, limits.window_s),
            "default": SlidingWindow(limits.default_per_min, limits.window_s),
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = "GET" if scope["method"] == "HEAD" else scope["method"]
        spec = classify(method, scope["path"], self.limits)
        if spec is None:
            await self.app(scope, receive, send)
            return
        bucket, _ = spec
        client = scope.get("client")
        ip = str(client[0]) if client else "unknown"
        username = (scope.get("state") or {}).get("username")
        identity = f"user:{username}" if self.auth.enabled and username else f"ip:{ip}"
        wait = self._windows[bucket].hit(f"{bucket}|{identity}")
        if wait == 0:
            await self.app(scope, receive, send)
            return
        if self.on_event is not None:
            await self.on_event(scope, "rate_limited", 429, {"bucket": bucket})
        response = JSONResponse(
            {"detail": f"Too many requests. Try again in {wait} seconds."},
            status_code=429,
            headers={"Retry-After": str(wait)},
        )
        await response(scope, receive, send)
