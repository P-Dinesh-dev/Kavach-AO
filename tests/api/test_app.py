"""HTTP and WebSocket surface, through fastapi.testclient. Offline: fake agents, MemoryStore, FakeLLM."""

from __future__ import annotations

import json
import time
import uuid
from urllib.parse import quote

import pytest
import stix2
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from apps.api.kavach_api.main import AppDeps, create_app
from apps.api.kavach_api.store import MemoryStore

from .conftest import build_registry

BAD_TARGET = "localhost"


@pytest.fixture
def make_client(settings, store, llm, fakes):
    """Build a client for a given mode. Returns a context manager factory."""

    def _make(mode: str = "red", browser_pool=None, scheduler: bool = False, store_obj=None):
        deps = AppDeps(
            settings=settings,
            store=store_obj or store,
            registry=build_registry(fakes, mode=mode),
            llm=llm,
            browser_pool=browser_pool,
            scheduler=scheduler,
        )
        return TestClient(create_app(deps))

    return _make


def _wait_done(client: TestClient, scan_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/api/scans/{scan_id}").json()
        if body["scan"]["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("scan did not finish in time")


def _read_ws(client: TestClient, scan_id: str) -> list[dict]:
    messages: list[dict] = []
    with client.websocket_connect(f"/api/ws/scans/{scan_id}") as ws:
        try:
            while True:
                messages.append(json.loads(ws.receive_text()))
        except WebSocketDisconnect as e:
            assert e.code == 1000
    return messages


def test_scan_then_backlog_over_websocket_matches_replay_file(make_client, settings) -> None:
    with make_client(mode="red") as client:
        resp = client.post("/api/scans", json={"target": "https://site.gov.in/page"})
        assert resp.status_code == 200
        sid = resp.json()["scan_id"]
        body = _wait_done(client, sid)

        assert body["scan"]["level"] == "red"
        assert body["verdict"] == {
            "target": "site.gov.in",
            "risk_score": 90,
            "level": "red",
            "headline": "red: test headline",
        }
        kinds = [f["kind"] for f in body["findings"]]
        assert "cloaking" in kinds and "report" in kinds

        # Finished scan: the socket sends the whole backlog, one event per message, then closes.
        ws_events = _read_ws(client, sid)
        rest_events = client.get(f"/api/scans/{sid}/events").json()
        assert [e["id"] for e in ws_events] == [e["id"] for e in rest_events]
        assert len({e["id"] for e in ws_events}) == len(ws_events)  # no duplicates
        types = [e["type"] for e in ws_events]
        assert "verdict" in types and types[-1] == "status"

        replay = settings.replay_dir / f"{sid}.jsonl"
        assert replay.is_file()
        assert len(replay.read_text(encoding="utf-8").splitlines()) == len(ws_events)


def test_websocket_live_subscription_sees_every_event_once(make_client) -> None:
    with make_client(mode="red") as client:
        sid = client.post("/api/scans", json={"target": "site.gov.in"}).json()["scan_id"]
        # Connect straight away, so most events arrive live rather than from the backlog.
        live = _read_ws(client, sid)
        rest = client.get(f"/api/scans/{sid}/events").json()
        assert [e["id"] for e in live] == [e["id"] for e in rest]


def test_websocket_unknown_scan_is_closed_with_policy_error(make_client) -> None:
    with make_client() as client, pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/api/ws/scans/{uuid.uuid4()}") as ws:
            ws.receive_text()
    assert exc.value.code == 1008


def test_bad_target_is_400_and_unknown_scan_is_404(make_client) -> None:
    with make_client() as client:
        assert client.post("/api/scans", json={"target": BAD_TARGET}).status_code == 400
        assert client.post("/api/scans", json={"target": "http://"}).status_code == 400
        assert client.get(f"/api/scans/{uuid.uuid4()}").status_code == 404
        assert client.get("/api/scans/not-a-uuid").status_code == 404
        assert client.get(f"/api/scans/{uuid.uuid4()}/events").status_code == 404


def test_scan_list_watchlist_and_stats_shapes(make_client) -> None:
    with make_client(mode="red") as client:
        sid = client.post("/api/scans", json={"target": "https://site.gov.in/"}).json()["scan_id"]
        _wait_done(client, sid)

        scans = client.get("/api/scans").json()
        assert isinstance(scans, list) and scans[0]["id"] == sid
        assert {"id", "domain", "target", "kind", "started", "finished", "risk_score", "level",
                "headline", "status"} <= set(scans[0])

        watch = client.get("/api/watchlist").json()
        assert isinstance(watch, list) and watch[0]["domain"] == "site.gov.in"
        assert watch[0]["still_compromised"] is True

        stats = client.get("/api/stats").json()
        assert stats == {
            "total_scans": 1,
            "by_level": {"red": 1, "amber": 0, "green": 0, "unknown": 0},
            "by_suffix": {"gov.in": 1},
            "watchlist_count": 1,
        }
        assert "site.gov.in" not in json.dumps(stats)


def test_hunt_endpoint_returns_scan_id_and_finishes(make_client, fakes) -> None:
    with make_client(mode="red") as client:
        resp = client.post("/api/hunts", json={"seeds": ["satta gov.in"], "max_queries": 7})
        assert resp.status_code == 200
        sid = resp.json()["scan_id"]
        body = _wait_done(client, sid)
        assert body["scan"]["kind"] == "hunt"
        assert fakes.hunt_args == [(["satta gov.in"], 7)]


def test_health_reports_booleans_and_never_secret_values(settings, fakes) -> None:
    secret = "SECRET-GROQ-VALUE-123"
    settings_with_key = settings.model_copy(update={"groq_api_key": secret})
    deps = AppDeps(
        settings=settings_with_key,
        store=MemoryStore(),
        registry=build_registry(fakes, mode="red"),
        browser_pool=None,
        scheduler=False,
    )
    with TestClient(create_app(deps)) as client:
        resp = client.get("/api/health")
    assert resp.status_code == 200
    assert secret not in resp.text
    body = resp.json()
    assert body["model_keys"]["groq"] is True
    assert body["model_keys"]["paid_model"] is False
    assert body["db"] is False and body["store"] == "memory"
    assert body["desktops"]["reachable"] is False
    assert set(body["agents"]) >= {"chameleon", "librarian", "locksmith", "translator", "hunter"}
    assert all(isinstance(v, bool) for v in body["model_keys"].values())


def test_evidence_serves_files_inside_the_folder_only(make_client, settings, tmp_path) -> None:
    evidence = settings.evidence_dir
    (evidence / "scan1").mkdir(parents=True, exist_ok=True)
    (evidence / "scan1" / "shot.png").write_bytes(b"\x89PNG-fake")
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-CONTENT", encoding="utf-8")

    with make_client() as client:
        ok = client.get("/api/evidence/scan1/shot.png")
        assert ok.status_code == 200 and ok.content == b"\x89PNG-fake"

        traversal = [
            "/api/evidence/..%2F..%2Fsecret.txt",
            "/api/evidence/scan1/..%2F..%2F..%2Fsecret.txt",
            "/api/evidence/" + quote(str(secret), safe=""),
            "/api/evidence/" + quote(str(secret).replace("\\", "/"), safe=""),
        ]
        for url in traversal:
            resp = client.get(url)
            assert resp.status_code == 404, url
            assert "TOP-SECRET-CONTENT" not in resp.text


def test_active_content_is_served_as_text_from_evidence(make_client, settings) -> None:
    (settings.evidence_dir / "page.html").write_text("<script>alert(1)</script>", encoding="utf-8")
    with make_client() as client:
        resp = client.get("/api/evidence/page.html")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    assert resp.headers["x-content-type-options"] == "nosniff"


def test_reports_are_sandboxed_and_404_until_ready(make_client, settings) -> None:
    sid = str(uuid.uuid4())
    with make_client() as client:
        assert client.get(f"/api/reports/{sid}.html").status_code == 404
        folder = settings.data_dir / "reports" / sid
        folder.mkdir(parents=True)
        (folder / "report.html").write_text("<h1>Report</h1>", encoding="utf-8")
        resp = client.get(f"/api/reports/{sid}.html")
        assert resp.status_code == 200
        assert resp.headers["content-security-policy"] == "sandbox"
        assert client.get(f"/api/reports/{sid}.exe").status_code == 404
        assert client.get("/api/reports/..%2Fsecret.html").status_code == 404
        assert client.get(f"/api/reports/{sid}.zip").status_code == 404
        (folder / f"kavach-evidence-{sid}.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
        resp = client.get(f"/api/reports/{sid}.zip")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/zip"
        assert "attachment" in resp.headers["content-disposition"]


def test_stix_bundle_validates_with_stix2(make_client) -> None:
    with make_client(mode="red") as client:
        sid = client.post("/api/scans", json={"target": "https://site.gov.in/page"}).json()["scan_id"]
        _wait_done(client, sid)
        resp = client.get(f"/api/stix/{sid}")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/stix+json")
        bundle = stix2.parse(resp.text, allow_custom=False)
        assert bundle.type == "bundle"
        types = {obj["type"] for obj in json.loads(resp.text)["objects"]}
        assert {"identity", "indicator", "observed-data", "report"} <= types
        patterns = [obj["pattern"] for obj in json.loads(resp.text)["objects"] if obj["type"] == "indicator"]
        assert "[url:value = 'https://site.gov.in/page']" in patterns


def test_cors_allows_the_dashboard_origin(make_client) -> None:
    with make_client() as client:
        resp = client.options(
            "/api/scans",
            headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
        )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_desktops_shape_without_a_browser_pool(make_client) -> None:
    with make_client() as client:
        desktops = client.get("/api/desktops").json()
    assert len(desktops) == 3
    assert set(desktops[0]) == {"id", "novnc_url", "busy", "agent"}
    assert desktops[0]["id"] == "desktop1" and desktops[0]["busy"] is False


def test_scan_with_no_live_desktop_still_completes(make_client) -> None:
    with make_client(mode="green", browser_pool=None) as client:
        sid = client.post("/api/scans", json={"target": "site.gov.in"}).json()["scan_id"]
        body = _wait_done(client, sid)
    assert body["scan"]["status"] == "done"
    assert body["scan"]["level"] == "green"


@pytest.mark.parametrize("path", ["/api/health", "/api/stats", "/api/watchlist", "/api/scans"])
def test_read_endpoints_answer_200(make_client, path: str) -> None:
    with make_client() as client:
        assert client.get(path).status_code == 200
