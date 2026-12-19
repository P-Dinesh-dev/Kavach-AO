"""Access control for the public Kavach API. Stdlib only.

Off when there is no access key and no user (local development): every route behaves as before, and the
requests act as user "local" with role "admin". Turned on by `kavach_access_key` or by any named user (see
users.py); `create_app` decides at startup. When on:
- a session token (12h) from POST /api/auth/login authorises every /api/ HTTP route except the public ones.
  It names the user and role, so admin-only routes can be refused with 403 (ADMIN_ROUTES below);
- a media ticket (1h) also authorises the GET evidence, report and STIX routes, so that <img>, <a> and
  Caddy forward_auth can use it through the `t` query parameter;
- the scan WebSocket takes `t=` as either token (checked inside the handler).

Tokens: base64url(payload) + "." + base64url(HMAC-SHA256(payload)).
  session payload: "session|exp_unix|nonce|username|role"
  media payload:   "media|exp_unix|nonce"
Nothing in this module logs tokens or keys.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
import time
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .users import ROLE_RANK

SESSION_TTL_S = 12 * 3600
MEDIA_TTL_S = 3600
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_S = 60.0
LOGIN_REQUIRED = "login required"
FORBIDDEN_ADMIN = "This action needs the admin role"
LOGIN_WRONG = "Wrong username or password"
LEGACY_OWNER = "owner"  # the user name of a login with the shared access key; always admin
LOCAL_USER = "local"  # the actor when auth is off

# Public (method, path) pairs. Everything else under /api/ needs a session token.
PUBLIC_ROUTES = frozenset({
    ("GET", "/api/health"),
    ("POST", "/api/check"),
    ("GET", "/api/stats/regions"),
    ("GET", "/api/stats/timeseries"),
    ("GET", "/api/auth/status"),
    ("POST", "/api/auth/login"),
    ("GET", "/api/auth/verify"),
})
# GET routes that also accept a media ticket in the `t` query parameter.
MEDIA_PREFIXES = ("/api/evidence/", "/api/reports/", "/api/stix/")

# Routes only admins may call (the contract's admin-only list). Every other /api/ route needs analyst or admin.
ADMIN_ROUTES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GET", re.compile(r"^/api/audit$")),
    ("GET", re.compile(r"^/api/users$")),
    ("POST", re.compile(r"^/api/users$")),
    ("POST", re.compile(r"^/api/users/[^/]+/disable$")),
    ("POST", re.compile(r"^/api/rootcause/backfill$")),
    ("POST", re.compile(r"^/api/watchlist/[^/]+/(reported|recheck)$")),
    ("POST", re.compile(r"^/api/domains/[^/]+/ownership(/.*)?$")),
    ("POST", re.compile(r"^/api/models/retrain$")),
)

ActiveCheck = Callable[[str], Awaitable[bool]]
EventHook = Callable[[Scope, str, int, dict[str, Any]], Awaitable[None]]


def _now() -> float:
    return time.time()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def iso_utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def ticket_from_uri(uri: str) -> str:
    """The `t` parameter of a request URI such as X-Forwarded-Uri: /api/evidence/a.png?t=..."""
    return (parse_qs(urlsplit(uri).query).get("t") or [""])[0]


def required_role(method: str, path: str) -> str | None:
    """'admin' for the admin-only routes, None when any signed-in user may call the route."""
    for route_method, pattern in ADMIN_ROUTES:
        if route_method == method and pattern.match(path):
            return "admin"
    return None


class LoginLimiter:
    """Counts failed logins per client IP. A blocked IP gets 429 even with the right key."""

    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES, window_s: float = LOGIN_WINDOW_S) -> None:
        self.max_failures = max_failures
        self.window_s = window_s
        self._failures: dict[str, deque[float]] = {}

    def _prune(self, ip: str) -> deque[float]:
        q = self._failures.get(ip, deque())
        cutoff = _now() - self.window_s
        while q and q[0] <= cutoff:
            q.popleft()
        if q:
            self._failures[ip] = q
        else:
            self._failures.pop(ip, None)
        return q

    def blocked(self, ip: str) -> bool:
        return len(self._prune(ip)) >= self.max_failures

    def record_failure(self, ip: str) -> None:
        self._prune(ip)
        self._failures.setdefault(ip, deque()).append(_now())


class Auth:
    def __init__(self, access_key: str, secret: str) -> None:
        self.access_key = access_key
        # create_app switches this on at startup when a named user exists too.
        self.enabled = bool(access_key)
        # Never an empty HMAC key: with no secret configured, use the access key, else a per-process random key.
        self._key = (secret or access_key or secrets.token_urlsafe(32)).encode("utf-8")
        self.login_limiter = LoginLimiter()

    def key_matches(self, key: str) -> bool:
        if not self.access_key:
            return False
        return hmac.compare_digest(key.encode("utf-8"), self.access_key.encode("utf-8"))

    def _sign(self, payload: bytes) -> str:
        return _b64e(hmac.new(self._key, payload, hashlib.sha256).digest())

    def _sealed(self, payload: str, ttl_s: float) -> tuple[str, str]:
        raw = payload.encode("ascii")
        return f"{_b64e(raw)}.{self._sign(raw)}", iso_utc(_now() + ttl_s)

    def issue(self, kind: str, ttl_s: float) -> tuple[str, str]:
        """A media ticket. Returns (token, expires_at ISO 8601 UTC)."""
        exp = int(_now() + ttl_s)
        return self._sealed(f"{kind}|{exp}|{secrets.token_urlsafe(16)}", ttl_s)

    def issue_session(self, username: str, role: str, ttl_s: float) -> tuple[str, str]:
        """A session token that names the user and role. Returns (token, expires_at ISO 8601 UTC)."""
        if "|" in username or role not in ROLE_RANK:
            raise ValueError("bad session identity")
        exp = int(_now() + ttl_s)
        return self._sealed(f"session|{exp}|{secrets.token_urlsafe(16)}|{username}|{role}", ttl_s)

    def _open(self, token: str) -> list[str] | None:
        """The fields of a token whose signature checks out, or None. The signature is checked first."""
        if not token or token.count(".") != 1:
            return None
        body, sig = token.split(".")
        try:
            payload = _b64d(body)
        except (ValueError, binascii.Error):
            return None
        if not hmac.compare_digest(sig.encode("ascii", "replace"), self._sign(payload).encode("ascii")):
            return None
        try:
            return payload.decode("ascii").split("|")
        except UnicodeDecodeError:
            return None

    def _fresh(self, fields: list[str]) -> bool:
        try:
            return int(fields[1]) > _now()
        except (ValueError, IndexError):
            return False

    def valid(self, token: str, kind: str) -> bool:
        fields = self._open(token)
        if not fields or fields[0] != kind:
            return False
        if kind == "session":
            return len(fields) == 5 and self._fresh(fields)
        return len(fields) == 3 and self._fresh(fields)

    def session_user(self, token: str) -> tuple[str, str] | None:
        """(username, role) of a valid session token, else None."""
        fields = self._open(token)
        if not fields or fields[0] != "session" or len(fields) != 5 or not self._fresh(fields):
            return None
        username, role = fields[3], fields[4]
        if role not in ROLE_RANK or not username:
            return None
        return username, role

    def valid_session(self, token: str) -> bool:
        return self.session_user(token) is not None

    def valid_media(self, token: str) -> bool:
        return self.valid(token, "media")

    def ws_allowed(self, token: str) -> bool:
        if not self.enabled:
            return True
        return self.valid_media(token) or self.valid_session(token)


def _bearer(scope: Scope) -> str:
    raw = dict(scope.get("headers", [])).get(b"authorization", b"").decode("latin-1").strip()
    scheme, _, token = raw.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def _query_t(scope: Scope) -> str:
    qs = parse_qs(scope.get("query_string", b"").decode("latin-1"))
    return (qs.get("t") or [""])[0]


def set_actor(scope: Scope, username: str | None, role: str | None) -> None:
    """Records who the request acts as, for the routes (request.state.username / .role) and the audit log."""
    state = scope.setdefault("state", {})
    state["username"] = username
    state["role"] = role


class AuthMiddleware:
    """Pure ASGI. Must be added before CORSMiddleware so that CORS wraps its 401 and 403 responses.

    `is_active(username)` says whether a signed-in user may still act (a disabled user's token stops working
    at once). `on_event(scope, action, status, detail)` is called for refused requests, to audit them.
    """

    def __init__(
        self,
        app: ASGIApp,
        auth: Auth,
        *,
        is_active: ActiveCheck | None = None,
        on_event: EventHook | None = None,
    ) -> None:
        self.app = app
        self.auth = auth
        self.is_active = is_active
        self.on_event = on_event

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if not self.auth.enabled:
            set_actor(scope, LOCAL_USER, "admin")
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        method: str = "GET" if scope["method"] == "HEAD" else scope["method"]
        if not path.startswith("/api/") or method == "OPTIONS" or (method, path) in PUBLIC_ROUTES:
            await self.app(scope, receive, send)
            return
        identity = self.auth.session_user(_bearer(scope))
        if identity is not None and self.is_active is not None and not await self.is_active(identity[0]):
            identity = None
        if identity is not None:
            username, role = identity
            set_actor(scope, username, role)
            needed = required_role(method, path)
            if needed is not None and ROLE_RANK.get(role, 0) < ROLE_RANK[needed]:
                if self.on_event is not None:
                    await self.on_event(scope, "forbidden", 403, {"required": needed})
                await JSONResponse({"detail": FORBIDDEN_ADMIN}, status_code=403)(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return
        if method == "GET" and path.startswith(MEDIA_PREFIXES) and self.auth.valid_media(_query_t(scope)):
            await self.app(scope, receive, send)
            return
        response = JSONResponse({"detail": LOGIN_REQUIRED}, status_code=401)
        await response(scope, receive, send)
