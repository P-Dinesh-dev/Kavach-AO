"""Access control, offline. Same fakes as the rest of tests/api; auth is on only where a test sets the key."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from agents.core.settings import Settings
from apps.api.kavach_api import auth as auth_mod
from apps.api.kavach_api.main import AppDeps, create_app

from .conftest import build_registry

KEY = "test-access-key-not-real"
ORIGIN = "http://localhost:3000"
SCAN_BODY = {"target": "https://site.gov.in/page"}


@pytest.fixture
def auth_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"kavach_access_key": KEY})


@pytest.fixture
def make_client(store, llm, fakes):
    def _make(cfg: Settings) -> TestClient:
        deps = AppDeps(settings=cfg, store=store, registry=build_registry(fakes), llm=llm,
                       browser_pool=None, scheduler=False)
        return TestClient(create_app(deps))

    return _make


@pytest.fixture
def client(make_client, auth_settings):
    with make_client(auth_settings) as c:
        yield c


@pytest.fixture
def session(client) -> dict[str, str]:
    body = client.post("/api/auth/login", json={"key": KEY}).json()
    return {"Authorization": f"Bearer {body['token']}"}


@pytest.fixture
def ticket(client, session) -> str:
    return client.get("/api/auth/media-ticket", headers=session).json()["ticket"]


@pytest.fixture
def probe_file(auth_settings) -> str:
    (auth_settings.evidence_dir / "probe.txt").write_text("evidence", encoding="utf-8")
    return "/api/evidence/probe.txt"


# --- disabled mode -----------------------------------------------------------------------------


def test_disabled_mode_leaves_every_route_open(make_client, settings) -> None:
    with make_client(settings) as client:
        assert client.get("/api/auth/status").json() == {"auth_required": False}
        assert client.get("/api/scans").status_code == 200
        assert client.get("/api/stats").status_code == 200
        assert client.get("/api/auth/verify").status_code == 200
        login = client.post("/api/auth/login", json={"key": "anything"})
        assert login.status_code == 200
        assert {"token", "expires_at", "media_ticket", "media_expires_at"} <= login.json().keys()


# --- login and rate limit ------------------------------------------------------------------------


def test_login_ok_returns_both_tokens_with_utc_expiry(client) -> None:
    resp = client.post("/api/auth/login", json={"key": KEY})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token"].count(".") == 1 and body["media_ticket"].count(".") == 1
    assert body["expires_at"].endswith("Z") and body["media_expires_at"].endswith("Z")
    assert body["token"] != body["media_ticket"]


def test_login_wrong_key_is_401(client) -> None:
    resp = client.post("/api/auth/login", json={"key": "wrong"})
    assert resp.status_code == 401
    assert KEY not in resp.text


def test_login_rate_limit_blocks_after_five_failures(client) -> None:
    for _ in range(5):
        assert client.post("/api/auth/login", json={"key": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"key": "wrong"}).status_code == 429
    # A blocked client is refused even with the right key.
    assert client.post("/api/auth/login", json={"key": KEY}).status_code == 429


# --- protection ----------------------------------------------------------------------------------


def test_protected_route_needs_bearer_token(client, session) -> None:
    resp = client.get("/api/scans")
    assert resp.status_code == 401
    assert resp.json() == {"detail": "login required"}
    assert client.get("/api/scans", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.get("/api/scans", headers=session).status_code == 200


def test_public_routes_stay_open(client) -> None:
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/stats/regions").status_code == 200
    assert client.get("/api/stats/timeseries").status_code == 200
    assert client.get("/api/auth/status").json() == {"auth_required": True}
    # Empty url fails validation (422) before the handler runs, so no network call is made.
    assert client.post("/api/check", json={"url": ""}).status_code == 422
    preflight = client.options("/api/scans", headers={
        "Origin": ORIGIN, "Access-Control-Request-Method": "POST"})
    assert preflight.status_code != 401


def test_media_ticket_endpoint_requires_session(client, session) -> None:
    assert client.get("/api/auth/media-ticket").status_code == 401
    body = client.get("/api/auth/media-ticket", headers=session).json()
    assert body["ticket"].count(".") == 1 and body["expires_at"].endswith("Z")


# --- media tickets ---------------------------------------------------------------------------------


def test_media_ticket_opens_evidence_but_not_scans(client, ticket, probe_file) -> None:
    assert client.get(probe_file).status_code == 401
    assert client.get(f"{probe_file}?t={ticket}").status_code == 200
    assert client.get(f"/api/scans?t={ticket}").status_code == 401


def test_session_token_is_not_accepted_as_media_ticket(client, session, probe_file) -> None:
    token = session["Authorization"].removeprefix("Bearer ")
    assert client.get(f"{probe_file}?t={token}").status_code == 401


def test_tampered_token_rejected(client, ticket, probe_file) -> None:
    body, sig = ticket.split(".")
    flipped = ("A" if sig[0] != "A" else "B") + sig[1:]
    assert client.get(f"{probe_file}?t={body}.{flipped}").status_code == 401


def test_expired_tokens_rejected(client, session, ticket, probe_file, monkeypatch) -> None:
    real_now = time.time()
    # Two hours on: the media ticket (1h) is dead, the session (12h) is still good.
    monkeypatch.setattr(auth_mod, "_now", lambda: real_now + 2 * 3600)
    assert client.get(f"{probe_file}?t={ticket}").status_code == 401
    assert client.get("/api/scans", headers=session).status_code == 200
    # Thirteen hours on: both are dead.
    monkeypatch.setattr(auth_mod, "_now", lambda: real_now + 13 * 3600)
    assert client.get("/api/scans", headers=session).status_code == 401


# --- forward_auth verify ---------------------------------------------------------------------------


def test_verify_reads_ticket_from_query_or_forwarded_uri(client, ticket, probe_file) -> None:
    assert client.get(f"/api/auth/verify?t={ticket}").json() == {"ok": True}
    forwarded = client.get("/api/auth/verify", headers={"X-Forwarded-Uri": f"{probe_file}?t={ticket}"})
    assert forwarded.status_code == 200
    assert client.get("/api/auth/verify").status_code == 401
    assert client.get("/api/auth/verify", headers={"X-Forwarded-Uri": probe_file}).status_code == 401


# --- websocket -------------------------------------------------------------------------------------


def _scan_id(client, session) -> str:
    return client.post("/api/scans", json=SCAN_BODY, headers=session).json()["scan_id"]


def _close_code(client, path: str) -> int | None:
    """Drain the socket. Returns the close code, or None when it closed cleanly (1000)."""
    try:
        with client.websocket_connect(path) as ws:
            while True:
                ws.receive_text()
    except WebSocketDisconnect as e:
        return None if e.code == 1000 else e.code
    return None


def test_websocket_without_t_closes_1008(client, session) -> None:
    sid = _scan_id(client, session)
    assert _close_code(client, f"/api/ws/scans/{sid}") == 1008


def test_websocket_with_media_ticket_or_session_streams(client, session, ticket) -> None:
    sid = _scan_id(client, session)
    assert _close_code(client, f"/api/ws/scans/{sid}?t={ticket}") is None
    token = session["Authorization"].removeprefix("Bearer ")
    assert _close_code(client, f"/api/ws/scans/{sid}?t={token}") is None


# --- CORS on 401 -----------------------------------------------------------------------------------


def test_cors_header_present_on_401(client) -> None:
    resp = client.get("/api/scans", headers={"Origin": ORIGIN})
    assert resp.status_code == 401
    assert resp.headers.get("access-control-allow-origin") == ORIGIN

