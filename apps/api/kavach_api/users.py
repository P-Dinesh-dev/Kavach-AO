"""Named users and password hashing. Hashes are bcrypt; plain passwords and hashes are never logged or returned.

Roles: "analyst" can run scans and read results; "admin" also manages users, the audit log and the
admin-only actions (see auth.ADMIN_ROUTES).
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import TYPE_CHECKING, Any

import bcrypt

if TYPE_CHECKING:
    from agents.core.settings import Settings

    from .store import Store

log = logging.getLogger("kavach.users")

# Cost 12 in production. Tests lower it through monkeypatch (module attribute read at call time).
BCRYPT_ROUNDS = 12
ROLES: tuple[str, ...] = ("analyst", "admin")
ROLE_RANK: dict[str, int] = {"analyst": 1, "admin": 2}
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD_LEN = 10
# bcrypt uses only the first 72 bytes and the library refuses longer input, so passwords are capped at 72 bytes.
MAX_PASSWORD_BYTES = 72
# "owner" is the user name of the shared access-key login; "local" is the actor when auth is off.
RESERVED_USERNAMES = frozenset({"owner", "local"})


def valid_username(name: str) -> bool:
    return bool(USERNAME_RE.match(name)) and name not in RESERVED_USERNAMES


def validate_password(password: str) -> None:
    """Raises ValueError with a message that never contains the password."""
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LEN} characters")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(f"password must be at most {MAX_PASSWORD_BYTES} bytes")


def hash_password(password: str) -> str:
    validate_password(password)
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_ROUNDS))
    return hashed.decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time comparison (bcrypt). Malformed input is a plain False, never an exception."""
    try:
        return bool(bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii")))
    except (ValueError, TypeError, UnicodeError):
        return False


@lru_cache(maxsize=4)
def _dummy_hash(rounds: int) -> str:
    return bcrypt.hashpw(b"kavach-timing-filler", bcrypt.gensalt(rounds=rounds)).decode("ascii")


def check_login(password: str, password_hash: str | None) -> bool:
    """Login check that costs the same time whether or not the user exists (no username probing)."""
    if password_hash is None:
        verify_password(password, _dummy_hash(BCRYPT_ROUNDS))
        return False
    return verify_password(password, password_hash)


async def seed_users(store: Store, settings: Settings) -> list[str]:
    """Create the users named in settings that do not exist yet. Never overwrites an existing user.
    Returns the usernames created. Bad seed config is logged (without the password) and skipped."""
    created: list[str] = []
    seeds: list[tuple[str, str, str]] = [
        (settings.kavach_admin_user, settings.kavach_admin_password, "admin"),
        (settings.kavach_analyst_user, settings.kavach_analyst_password, "analyst"),
    ]
    for raw_name, password, role in seeds:
        name = raw_name.strip().lower()
        if not name or not password:
            continue
        if not valid_username(name):
            log.warning("seed user for role %s skipped: the username is not allowed", role)
            continue
        if await store.get_user(name) is not None:
            continue
        try:
            hashed = hash_password(password)
        except ValueError as e:
            log.warning("seed user for role %s skipped: %s", role, e)
            continue
        if await store.create_user(name, hashed, role):
            created.append(name)
            log.info("created %s user %s from settings", role, name)
    return created


def public_user(row: dict[str, Any]) -> dict[str, Any]:
    """The fields of a user that an API response may show. Never the password hash."""
    return {
        "username": row["username"],
        "role": row["role"],
        "disabled": bool(row.get("disabled", False)),
        "created_at": row.get("created_at"),
    }
