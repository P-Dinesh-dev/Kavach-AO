"""End-to-end: the main flow through the real FastAPI app, offline.

The flow: an analyst logs in, starts a scan of the lab site (agents/lab server, served in-process on a free
loopback port), the scan runs through the real LangGraph orchestrator, and the test checks the cloaking finding,
the verdict and the report. Then: an analyst is refused the audit log (403), and an admin finds the scan there.

Offline by design: no internet and no browser. Chameleon runs for real over HTTP against the loopback lab. The
checkers that need the network (Librarian: search, Locksmith: DNS and certificate logs) and Pathfinder (which
fetches the scanned site's home page) are replaced by stand-ins that report nothing. The model gateway is FakeLLM,
the store is MemoryStore, and the live desktop is absent, so Victim Simulator is skipped by the orchestrator.
"""

from __future__ import annotations

import importlib.util
import threading
import time
import uuid
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agents.core import FakeLLM
from agents.core.settings import Settings, get_settings
from apps.api.kavach_api import users as users_mod
from apps.api.kavach_api.auth import FORBIDDEN_ADMIN
from apps.api.kavach_api.main import AppDeps, create_app
from apps.api.kavach_api.registry import Registry
from apps.api.kavach_api.store import MemoryStore

LAB_FILE = Path(__file__).resolve().parents[2] / "lab" / "server.py"
ACCESS_KEY = "e2e-access-key-not-real"
ANALYST, ANALYST_PW = "e2e_analyst", "e2e-analyst-pass"
ADMIN, ADMIN_PW = "e2e_admin", "e2e-admin-pass"
SCAN_TIMEOUT_S = 25.0


@pytest.fixture(autouse=True)
def _offline_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Never read .env. Allow the loopback lab as a target. No politeness delay between requests to the lab."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("ALLOW_LAB_TARGETS", "true")
    monkeypatch.setenv("PER_DOMAIN_MIN_INTERVAL_S", "0")
    monkeypatch.setattr(users_mod, "BCRYPT_ROUNDS", 4)  # the lowest cost bcrypt accepts; production uses 12
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def lab_url() -> Iterator[str]:
    """lab/server.py, served in-process on a free loopback port. Returns the origin of the lab."""
    spec = importlib.util.spec_from_file_location("kavach_lab_server", LAB_FILE)
    assert spec is not None and spec.loader is not None
    lab = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    server = ThreadingHTTPServer(("127.0.0.1", 0), lab.LabHandler)
    thread = threading.Thread(target=server.serve_forever, name="lab", daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _offline_checker(agent: str) -> type:
    """Stands in for an agent that needs the network. It reports nothing, and says so in the scan steps."""

    class OfflineChecker:
        name = agent

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def scan(self, target: str, emit: Any) -> list[Any]:
            await emit.step(f"{self.name} skipped in the offline end-to-end test")
            return []

    return OfflineChecker


@pytest.fixture
def cfg(tmp_path: Path) -> Settings:
    return Settings(  # .env is switched off by _offline_env, so no _env_file argument is needed
        data_dir=tmp_path / "data",
        database_url="",
        telegram_bot_token="",
        telegram_chat_id="",
        agent_time_limit_s=20,
        api_cors_origins="http://localhost:3000",
        kavach_access_key=ACCESS_KEY,
        kavach_admin_user=ADMIN,
        kavach_admin_password=ADMIN_PW,
        kavach_analyst_user=ANALYST,
        kavach_analyst_password=ANALYST_PW,
    )


@pytest.fixture
def client(cfg: Settings) -> Iterator[TestClient]:
    registry = Registry(
        overrides={
            "librarian": _offline_checker("librarian"),
            "locksmith": _offline_checker("locksmith"),
            "pathfinder": _offline_checker("pathfinder"),
        }
    )
    deps = AppDeps(
        settings=cfg,
        store=MemoryStore(),
        registry=registry,
        llm=FakeLLM(),
        browser_pool=None,  # HTTP-only: no live desktop, so Victim Simulator is skipped
        scheduler=False,
    )
    with TestClient(create_app(deps)) as c:
        yield c


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _wait_done(client: TestClient, headers: dict[str, str], scan_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + SCAN_TIMEOUT_S
    while time.monotonic() < deadline:
        body = client.get(f"/api/scans/{scan_id}", headers=headers).json()
        if body["scan"]["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError(f"scan {scan_id} did not finish within {SCAN_TIMEOUT_S:.0f}s")


def test_analyst_scans_a_cloaked_site_and_admin_finds_it_in_the_audit_log(
    client: TestClient, cfg: Settings, lab_url: str
) -> None:
    analyst = _login(client, ANALYST, ANALYST_PW)

    started = client.post("/api/scans", json={"target": lab_url}, headers=analyst)
    assert started.status_code == 200, started.text
    scan_id = started.json()["scan_id"]
    assert uuid.UUID(scan_id)

    body = _wait_done(client, analyst, scan_id)
    assert body["scan"]["status"] == "done"
    assert body["scan"]["level"] == "red"

    # The cloaking finding: Googlebot gets the casino spam, a desktop visitor gets the clean homepage.
    cloaking = [f for f in body["findings"] if f["kind"] == "cloaking"]
    assert cloaking, [f["kind"] for f in body["findings"]]
    assert cloaking[0]["agent"] == "chameleon"
    profiles = cloaking[0]["data"]["profiles"]
    assert profiles["googlebot"]["spam_terms"]
    assert not profiles["desktop"]["spam_terms"]

    # The verdict and the report exist.
    assert body["verdict"] is not None and body["verdict"]["level"] == "red"
    assert any(f["kind"] == "report" for f in body["findings"])
    assert (cfg.data_dir / "reports" / scan_id).is_dir()

    # The event stream ends with the status "done", the same as the live socket sends it.
    events = client.get(f"/api/scans/{scan_id}/events", headers=analyst).json()
    assert any(e["type"] == "verdict" for e in events)
    assert events[-1]["type"] == "status" and events[-1]["data"]["state"] == "done"

    # The audit log is for admins only.
    refused = client.get("/api/audit", headers=analyst)
    assert refused.status_code == 403
    assert refused.json() == {"detail": FORBIDDEN_ADMIN}

    admin = _login(client, ADMIN, ADMIN_PW)
    entries = client.get("/api/audit?limit=200", headers=admin).json()["entries"]
    starts = [
        e
        for e in entries
        if e["action"] == "start_scan" and (e.get("detail") or {}).get("scan_id") == scan_id
    ]
    assert len(starts) == 1
    assert starts[0]["username"] == ANALYST
    assert starts[0]["target"] == "127.0.0.1"
