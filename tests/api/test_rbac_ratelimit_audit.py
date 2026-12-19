"""R4: roles (analyst, admin), rate limits, audit log, password hashing and error handling. Offline, MemoryStore."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agents.core.settings import Settings
from apps.api.kavach_api import audit as audit_mod
from apps.api.kavach_api import users as users_mod
from apps.api.kavach_api.auth import FORBIDDEN_ADMIN, LEGACY_OWNER, LOGIN_WRONG, Auth
from apps.api.kavach_api.main import AppDeps, create_app
from apps.api.kavach_api.ratelimit import RateLimits, classify
from apps.api.kavach_api.store import MemoryStore

from .conftest import build_registry

KEY = "test-access-key-not-real"
ADMIN, ADMIN_PW = "admin_user", "admin-pass-test-1"
ANALYST, ANALYST_PW = "analyst_user", "analyst-pass-test-1"
SCAN_BODY = {"target": "https://site.gov.in/page"}


@pytest.fixture(autouse=True)
def _cheap_bcrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production uses cost 12. Tests use the lowest cost bcrypt accepts so the suite stays fast."""
    monkeypatch.setattr(users_mod, "BCRYPT_ROUNDS", 4)


@pytest.fixture
def cfg(settings: Settings) -> Settings:
    return settings.model_copy(update={
        "kavach_access_key": KEY,
        "kavach_admin_user": ADMIN,
        "kavach_admin_password": ADMIN_PW,
        "kavach_analyst_user": ANALYST,
        "kavach_analyst_password": ANALYST_PW,
    })


@contextmanager
def open_app(cfg: Settings, store: MemoryStore, llm: Any, fakes: Any,
             rate_limits: RateLimits | None = None) -> Iterator[TestClient]:
    deps = AppDeps(settings=cfg, store=store, registry=build_registry(fakes), llm=llm,
                   browser_pool=None, scheduler=False, rate_limits=rate_limits)
    with TestClient(create_app(deps)) as client:
        yield client


@pytest.fixture
def client(cfg, store, llm, fakes) -> Iterator[TestClient]:
    with open_app(cfg, store, llm, fakes) as c:
        yield c


def _login(client: TestClient, username: str, password: str) -> Any:
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _auth(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = _login(client, username, password)
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture
def admin(client: TestClient) -> dict[str, str]:
    return _auth(client, ADMIN, ADMIN_PW)


@pytest.fixture
def analyst(client: TestClient) -> dict[str, str]:
    return _auth(client, ANALYST, ANALYST_PW)


# --- login and roles ------------------------------------------------------------------------------


def test_analyst_and_admin_log_in_with_their_role(client: TestClient) -> None:
    analyst = _login(client, ANALYST, ANALYST_PW)
    assert analyst.status_code == 200
    assert analyst.json()["username"] == ANALYST and analyst.json()["role"] == "analyst"
    admin = _login(client, ADMIN, ADMIN_PW)
    assert admin.json()["username"] == ADMIN and admin.json()["role"] == "admin"


def test_wrong_password_and_unknown_user_are_401_with_the_same_message(client: TestClient) -> None:
    wrong = _login(client, ADMIN, "not-the-password")
    unknown = _login(client, "nobody_here", ADMIN_PW)
    assert wrong.status_code == 401 and unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": LOGIN_WRONG}
    assert ADMIN_PW not in wrong.text


def test_analyst_is_refused_admin_routes(client: TestClient, analyst: dict[str, str]) -> None:
    cases: list[tuple[str, str, Any]] = [
        ("GET", "/api/audit", None),
        ("GET", "/api/users", None),
        ("POST", "/api/users", {"username": "new_user", "password": "long-enough-pass", "role": "analyst"}),
        ("POST", "/api/users/someone/disable", None),
        ("POST", "/api/rootcause/backfill", {}),
        ("POST", "/api/watchlist/site.gov.in/reported", {"reported": True}),
        ("POST", "/api/watchlist/site.gov.in/recheck", None),
        ("POST", "/api/domains/site.gov.in/ownership/verify", None),
    ]
    for method, path, body in cases:
        resp = client.request(method, path, json=body, headers=analyst)
        assert resp.status_code == 403, (method, path)
        assert resp.json() == {"detail": FORBIDDEN_ADMIN}


def test_analyst_is_admitted_to_normal_routes(client: TestClient, analyst: dict[str, str]) -> None:
    assert client.get("/api/scans", headers=analyst).status_code == 200
    assert client.get("/api/stats", headers=analyst).status_code == 200
    assert client.post("/api/scans", json=SCAN_BODY, headers=analyst).status_code == 200
    me = client.get("/api/auth/me", headers=analyst)
    assert me.json() == {"username": ANALYST, "role": "analyst"}


def test_admin_passes_admin_routes(client: TestClient, admin: dict[str, str]) -> None:
    assert client.get("/api/audit", headers=admin).json()["entries"] is not None
    assert client.get("/api/users", headers=admin).status_code == 200
    assert client.post("/api/rootcause/backfill", json={}, headers=admin).status_code == 200
    assert client.get("/api/auth/me", headers=admin).json() == {"username": ADMIN, "role": "admin"}


# --- users -----------------------------------------------------------------------------------------


def test_users_list_never_contains_a_password_hash(client: TestClient, admin: dict[str, str]) -> None:
    created = client.post("/api/users", json={"username": "new.user", "password": "long-enough-pass",
                                              "role": "analyst"}, headers=admin)
    assert created.status_code == 201
    assert created.json() == {"username": "new.user", "role": "analyst"}
    listing = client.get("/api/users", headers=admin)
    assert listing.status_code == 200
    names = {u["username"] for u in listing.json()["users"]}
    assert {ADMIN, ANALYST, "new.user"} <= names
    assert all(set(u) == {"username", "role", "disabled", "created_at"} for u in listing.json()["users"])
    assert "password_hash" not in listing.text and "$2b$" not in listing.text


def test_duplicate_user_is_409_and_nothing_is_overwritten(client: TestClient, admin: dict[str, str]) -> None:
    resp = client.post("/api/users", json={"username": ANALYST, "password": "another-long-pass",
                                           "role": "admin"}, headers=admin)
    assert resp.status_code == 409
    assert _login(client, ANALYST, ANALYST_PW).json()["role"] == "analyst"


def test_created_user_logs_in_and_disabled_user_cannot(client: TestClient, admin: dict[str, str]) -> None:
    client.post("/api/users", json={"username": "temp.user", "password": "temporary-pass-1",
                                    "role": "analyst"}, headers=admin)
    temp = _auth(client, "temp.user", "temporary-pass-1")
    assert client.get("/api/scans", headers=temp).status_code == 200
    assert client.post("/api/users/temp.user/disable", headers=admin).status_code == 200
    # The token issued before the disable stops working at once, and a new login is refused.
    assert client.get("/api/scans", headers=temp).status_code == 401
    assert _login(client, "temp.user", "temporary-pass-1").status_code == 401


def test_admin_cannot_disable_self_and_unknown_user_is_404(client: TestClient, admin: dict[str, str]) -> None:
    assert client.post(f"/api/users/{ADMIN}/disable", headers=admin).status_code == 400
    assert client.post("/api/users/ghost_user/disable", headers=admin).status_code == 404


def test_bad_input_is_rejected_and_secrets_are_not_echoed(client: TestClient, admin: dict[str, str]) -> None:
    bad_names = ["AB", "owner", "has space", "UPPER"]
    for name in bad_names:
        resp = client.post("/api/users", json={"username": name, "password": "long-enough-pass",
                                               "role": "analyst"}, headers=admin)
        assert resp.status_code == 422, name
    short = client.post("/api/users", json={"username": "short.pw", "password": "short",
                                            "role": "analyst"}, headers=admin)
    assert short.status_code == 422
    assert '"input"' not in short.text  # the password is not echoed back in the 422
    bad_role = client.post("/api/users", json={"username": "bad.role", "password": "long-enough-pass",
                                               "role": "root"}, headers=admin)
    assert bad_role.status_code == 422
    neither = client.post("/api/auth/login", json={"username": ADMIN})
    assert neither.status_code == 422


# --- rate limits -----------------------------------------------------------------------------------


def test_heavy_route_returns_429_with_retry_after(cfg, store, llm, fakes) -> None:
    with open_app(cfg, store, llm, fakes, RateLimits(heavy_per_min=2)) as client:
        headers = _auth(client, ANALYST, ANALYST_PW)
        assert client.post("/api/scans", json=SCAN_BODY, headers=headers).status_code == 200
        assert client.post("/api/scans", json=SCAN_BODY, headers=headers).status_code == 200
        blocked = client.post("/api/scans", json=SCAN_BODY, headers=headers)
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) >= 1
        assert blocked.json()["detail"].startswith("Too many requests. Try again in ")
        # The limit is per user: the admin is not affected by the analyst's count.
        admin = _auth(client, ADMIN, ADMIN_PW)
        assert client.post("/api/scans", json=SCAN_BODY, headers=admin).status_code == 200


def test_login_attempts_are_limited_per_ip(cfg, store, llm, fakes) -> None:
    with open_app(cfg, store, llm, fakes, RateLimits(login_per_min=2)) as client:
        assert _login(client, "nobody_here", "wrong-password-1").status_code == 401
        assert _login(client, "nobody_here", "wrong-password-1").status_code == 401
        third = _login(client, ADMIN, ADMIN_PW)
        assert third.status_code == 429
        assert "Retry-After" in third.headers


def test_classify_buckets() -> None:
    limits = RateLimits()
    assert classify("POST", "/api/scans", limits) == ("heavy", 10)
    assert classify("POST", "/api/rootcause/backfill", limits) == ("heavy", 10)
    assert classify("POST", "/api/check", limits) == ("check", 20)
    assert classify("POST", "/api/auth/login", limits) == ("login", 20)
    assert classify("GET", "/api/scans", limits) == ("default", 300)
    assert classify("OPTIONS", "/api/scans", limits) is None
    assert classify("GET", "/health", limits) is None


# --- audit -----------------------------------------------------------------------------------------


def test_audit_records_logins_refusals_and_actions_and_is_admin_only(
    client: TestClient, admin: dict[str, str], analyst: dict[str, str], store: MemoryStore,
) -> None:
    _login(client, ADMIN, "wrong-password-here")
    client.get("/api/audit", headers=analyst)  # refused: 403
    client.post("/api/scans", json=SCAN_BODY, headers=analyst)
    asyncio.run(store.upsert_watchlist("site.gov.in", still_compromised=True))
    client.post("/api/watchlist/site.gov.in/reported", json={"reported": True}, headers=admin)

    assert client.get("/api/audit", headers=analyst).status_code == 403
    resp = client.get("/api/audit?limit=200", headers=admin)
    assert resp.status_code == 200
    entries = resp.json()["entries"]
    by_action = {e["action"]: e for e in entries}
    for key in ("id", "ts", "username", "role", "action", "target", "ip", "status", "detail"):
        assert key in entries[0]

    failure = next(e for e in entries if e["action"] == "login_failure" and e["username"] == ADMIN)
    assert failure["status"] == 401 and failure["detail"] == {"reason": "wrong username or password"}
    assert "wrong-password-here" not in resp.text

    forbidden = next(e for e in entries if e["action"] == "forbidden")
    assert forbidden["status"] == 403 and forbidden["username"] == ANALYST and forbidden["role"] == "analyst"
    assert forbidden["target"] == "GET /api/audit"

    start = by_action["start_scan"]
    assert start["username"] == ANALYST and start["role"] == "analyst" and start["status"] == 200
    assert by_action["mark_reported"]["target"] == "site.gov.in"
    assert any(e["action"] == "login_success" and e["username"] == ANALYST for e in entries)


def test_audit_is_newest_first(client: TestClient, admin: dict[str, str]) -> None:
    _login(client, ANALYST, ANALYST_PW)
    entries = client.get("/api/audit", headers=admin).json()["entries"]
    ids = [e["id"] for e in entries]
    assert ids == sorted(ids, reverse=True)


def test_audit_scrub_removes_secret_looking_keys_and_limits_length() -> None:
    cleaned = audit_mod.scrub({
        "password": "hunter2-hunter2",
        "nested": {"api_key": "sk-test", "ok": 1, "Token": "t"},
        "note": "x" * 2000,
    })
    assert cleaned["password"] == audit_mod.REDACTED
    assert cleaned["nested"] == {"api_key": audit_mod.REDACTED, "ok": 1, "Token": audit_mod.REDACTED}
    assert len(cleaned["note"]) <= audit_mod.MAX_STR + 3


class _BrokenStore:
    async def add_audit(self, entry: dict[str, Any]) -> None:
        raise RuntimeError("database is down")


def test_audit_failure_never_raises() -> None:
    asyncio.run(audit_mod.record(_BrokenStore(), request_or_scope={}, action="start_scan"))  # type: ignore[arg-type]


# --- legacy key, disabled mode, errors ----------------------------------------------------------------


def test_legacy_access_key_login_still_works_as_owner_admin(client: TestClient) -> None:
    resp = client.post("/api/auth/login", json={"key": KEY})
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == LEGACY_OWNER and body["role"] == "admin"
    headers = {"Authorization": f"Bearer {body['token']}"}
    assert client.get("/api/users", headers=headers).status_code == 200
    wrong = client.post("/api/auth/login", json={"key": "wrong"})
    assert wrong.status_code == 401 and KEY not in wrong.text


def test_disabled_mode_acts_as_local_admin(settings: Settings, store: MemoryStore, llm: Any, fakes: Any) -> None:
    with open_app(settings, store, llm, fakes) as client:
        assert client.get("/api/auth/status").json() == {"auth_required": False}
        assert client.get("/api/auth/me").json() == {"username": "local", "role": "admin"}
        assert client.get("/api/audit").status_code == 200


def test_unexpected_error_is_500_json_and_the_app_survives(
    client: TestClient, admin: dict[str, str], store: MemoryStore, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom() -> dict[str, Any]:
        raise RuntimeError("secret-internal-detail")

    monkeypatch.setattr(store, "stats", boom)
    resp = client.get("/api/stats", headers=admin)
    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal error"}
    assert "secret-internal-detail" not in resp.text
    assert client.get("/api/health").status_code == 200


# --- seeding and hashing ------------------------------------------------------------------------------


def test_seeding_creates_missing_users_and_never_overwrites(cfg: Settings, store: MemoryStore) -> None:
    assert asyncio.run(users_mod.seed_users(store, cfg)) == [ADMIN, ANALYST]
    changed = cfg.model_copy(update={"kavach_admin_password": "a-different-pass-9"})
    assert asyncio.run(users_mod.seed_users(store, changed)) == []
    row = asyncio.run(store.get_user(ADMIN))
    assert row is not None and users_mod.verify_password(ADMIN_PW, row["password_hash"])
    assert not users_mod.verify_password("a-different-pass-9", row["password_hash"])


def test_password_hashing_and_verification() -> None:
    hashed = users_mod.hash_password("correct horse battery")
    assert hashed.startswith("$2b$") and "correct horse" not in hashed
    assert users_mod.verify_password("correct horse battery", hashed)
    assert not users_mod.verify_password("correct horse", hashed)
    assert not users_mod.verify_password("x" * 100, hashed)  # over 72 bytes: False, never an exception
    assert not users_mod.verify_password("anything", "not-a-hash")
    with pytest.raises(ValueError):
        users_mod.hash_password("short")
    with pytest.raises(ValueError):
        users_mod.hash_password("é" * 40)  # 80 bytes


def test_username_rule() -> None:
    assert users_mod.valid_username("analyst.one-2")
    for bad in ("AB", "owner", "local", "has space", "UPPER", "a" * 33):
        assert not users_mod.valid_username(bad), bad


def test_session_tokens_carry_the_user_and_media_tickets_are_not_sessions() -> None:
    auth = Auth("key-not-real", "secret-not-real")
    token, _ = auth.issue_session("someone.here", "analyst", 60)
    assert auth.session_user(token) == ("someone.here", "analyst")
    assert auth.valid_session(token)
    media, _ = auth.issue("media", 60)
    assert auth.session_user(media) is None
    assert auth.valid_media(media) and not auth.valid_session(media)



def test_scan_of_a_name_that_resolves_to_a_private_address_is_refused(
    client: TestClient, admin: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """SSRF guard: a domain pointing at an internal address must not be fetched by the scanners."""
    import tools.http as http_tool

    async def private(url: str) -> bool:
        return True

    monkeypatch.setattr(http_tool, "_resolves_private", private)
    r = client.post("/api/scans", json={"target": "internal.example.gov.in"}, headers=admin)
    assert r.status_code == 400 and "private" in r.json()["detail"]


def test_every_admin_route_pattern_matches_a_real_route(client: TestClient) -> None:
    """The admin list is hand-kept: each pattern must match a route the app really serves, so it cannot drift."""
    import re as _re

    from apps.api.kavach_api.auth import ADMIN_ROUTES

    routes = [(m, getattr(r, "path", "")) for r in client.app.routes for m in (getattr(r, "methods", None) or [])]
    for method, pattern in ADMIN_ROUTES:
        sample = {(m, _re.sub(r"\{[^}]+\}", "x.gov.in", path)) for m, path in routes}
        assert any(m == method and pattern.match(path) for m, path in sample), (method, pattern.pattern)
