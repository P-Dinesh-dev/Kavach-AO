"""Access control for the public Kavach API. Stdlib only.

Off when `kavach_access_key` is empty (local development): every route behaves as before.
When on:
- a session token (12h) from POST /api/auth/login authorises every /api/ HTTP route except the public ones;
- a media ticket (1h) also authorises the GET evidence, report and STIX routes, so that <img>, <a> and
  Caddy forward_auth can use it through the `t` query parameter;
- the scan WebSocket takes `t=` as either token (checked inside the handler).

Tokens: base64url(payload) + "." + base64url(HMAC-SHA256(payload)), payload = "kind|exp_unix|nonce".
Nothing in this module logs tokens or keys.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import time
from collections import deque
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

SESSION_TTL_S = 12 * 3600
MEDIA_TTL_S = 3600
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_S = 60.0
LOGIN_DETAIL_BLOCKED = "Too many failed attempts. Wait a minute and try again."
LOGIN_REQUIRED = "login required"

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
        self.enabled = bool(access_key)
        # Never an empty HMAC key: with no secret configured, use the access key, else a per-process random key.
        self._key = (secret or access_key or secrets.token_urlsafe(32)).encode("utf-8")
        self.login_limiter = LoginLimiter()

    def key_matches(self, key: str) -> bool:
        return hmac.compare_digest(key.encode("utf-8"), self.access_key.encode("utf-8"))

    def _sign(self, payload: bytes) -> str:
        return _b64e(hmac.new(self._key, payload, hashlib.sha256).digest())

    def issue(self, kind: str, ttl_s: float) -> tuple[str, str]:
        """Returns (token, expires_at ISO 8601 UTC)."""
        exp = int(_now() + ttl_s)
        payload = f"{kind}|{exp}|{secrets.token_urlsafe(16)}".encode("ascii")
        return f"{_b64e(payload)}.{self._sign(payload)}", iso_utc(exp)

    def valid(self, token: str, kind: str) -> bool:
        if not token or token.count(".") != 1:
            return False
        body, sig = token.split(".")
        try:
            payload = _b64d(body)
        except (ValueError, binascii.Error):
            return False
        # Check the signature before reading anything inside the payload.
        if not hmac.compare_digest(sig.encode("ascii", "replace"), self._sign(payload).encode("ascii")):
            return False
        try:
            token_kind, exp_text, _nonce = payload.decode("ascii").split("|")
            exp = int(exp_text)
        except ValueError:
            return False
        return token_kind == kind and exp > _now()

    def valid_session(self, token: str) -> bool:
        return self.valid(token, "session")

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


class AuthMiddleware:
    """Pure ASGI. Must be added before CORSMiddleware so that CORS wraps its 401 responses."""

    def __init__(self, app: ASGIApp, auth: Auth) -> None:
        self.app = app
        self.auth = auth

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.auth.enabled:
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        method: str = "GET" if scope["method"] == "HEAD" else scope["method"]
        if not path.startswith("/api/") or method == "OPTIONS" or (method, path) in PUBLIC_ROUTES:
            await self.app(scope, receive, send)
            return
        allowed = self.auth.valid_session(_bearer(scope))
        if not allowed and method == "GET" and path.startswith(MEDIA_PREFIXES):
            allowed = self.auth.valid_media(_query_t(scope))
        if allowed:
            await self.app(scope, receive, send)
            return
        response = JSONResponse({"detail": LOGIN_REQUIRED}, status_code=401)
        await response(scope, receive, send)
