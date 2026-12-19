"""Audit trail of critical actions: who did what, when, from where, and with what result.

`record` never raises. An audit failure is logged (exception type only) and the request goes on.
Detail is scrubbed of secret-looking keys before it is stored.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from starlette.types import Scope

from .store import Store

log = logging.getLogger("kavach.audit")

SECRET_KEY_HINTS = ("password", "passwd", "token", "key", "secret", "hash", "ticket", "cookie", "authorization")
REDACTED = "[redacted]"
MAX_STR = 500
MAX_DEPTH = 4


def _is_secret_key(name: object) -> bool:
    low = str(name).lower()
    return any(hint in low for hint in SECRET_KEY_HINTS)


def scrub(value: Any, depth: int = 0) -> Any:
    """A JSON-ready copy of `value` with secret-looking keys replaced and long strings cut short."""
    if depth > MAX_DEPTH:
        return "[nested]"
    if isinstance(value, dict):
        return {str(k): (REDACTED if _is_secret_key(k) else scrub(v, depth + 1)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v, depth + 1) for v in value[:50]]
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    text = str(value)
    return text if len(text) <= MAX_STR else text[:MAX_STR] + "..."


def _scope_of(request_or_scope: Any) -> Scope:
    scope = getattr(request_or_scope, "scope", request_or_scope)
    return scope if isinstance(scope, dict) else {}


def client_ip(scope: Scope) -> str | None:
    client = scope.get("client")
    return str(client[0]) if client else None


async def record(
    store: Store | None,
    *,
    request_or_scope: Any,
    action: str,
    target: str | None = None,
    status: int | None = 200,
    detail: dict[str, Any] | None = None,
    username: str | None = None,
    role: str | None = None,
) -> None:
    """Writes one audit row. Who is taken from the request's session state unless given explicitly."""
    try:
        if store is None:
            return
        scope = _scope_of(request_or_scope)
        state = scope.get("state") or {}
        who = username or state.get("username") or "anonymous"
        await store.add_audit({
            "ts": datetime.now(UTC),
            "username": str(who)[:64],
            "role": role or state.get("role"),
            "action": action,
            "target": None if target is None else str(target)[:300],
            "ip": client_ip(scope),
            "status": status,
            "detail": scrub(detail or {}),
        })
    except Exception as e:  # noqa: BLE001 - auditing must never break the request
        log.warning("audit write failed for %s (%s)", action, type(e).__name__)
