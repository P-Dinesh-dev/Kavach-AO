"""Round 13 routes: watchlist reporting and re-check, DNS ownership, Twin Hunter, campaigns and sweeps.
Offline: fake agents, MemoryStore, FakeLLM, and the DNS lookup is replaced by a fake."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from agents.core import Finding
from apps.api.kavach_api import main
from apps.api.kavach_api.main import AppDeps, create_app
from apps.api.kavach_api.store import MemoryStore
from tools import dns as dns_tools
from tools.models import DnsInfo

from .conftest import build_registry

SITE = "site.gov.in"


@pytest.fixture
def make_client(settings, store, llm, fakes):
    def _make(mode: str = "red"):
        deps = AppDeps(
            settings=settings,
            store=store,
            registry=build_registry(fakes, mode=mode),
            llm=llm,
            browser_pool=None,
            scheduler=False,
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


def _seed_watch(store: MemoryStore, domain: str = SITE, notes: str | None = None) -> None:
    asyncio.run(store.upsert_watchlist(domain, still_compromised=True, notes=notes))


def _dns(txt: list[str] | None = None, error: str | None = None) -> DnsInfo:
    return DnsInfo(name="_kavach-verify.x", txt=txt or [], error=error)


# --- watchlist: reported to CERT-In ----------------------------------------------------------------


def test_reported_sets_the_date_and_note(make_client, store) -> None:
    _seed_watch(store, notes="old note")
    with make_client() as client:
        resp = client.post(f"/api/watchlist/{SITE}/reported",
                           json={"reported": True, "date": "2026-12-01", "note": "sent to CERT-In"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["domain"] == SITE
        assert body["reported_to_certin"] == "2026-12-01"
        assert body["notes"] == "sent to CERT-In"
        assert body["verified_owner"] is False

        rows = client.get("/api/watchlist").json()
        assert rows[0]["reported_to_certin"] == "2026-12-01"


def test_reported_without_a_date_uses_today_utc(make_client, store) -> None:
    _seed_watch(store)
    with make_client() as client:
        resp = client.post(f"/api/watchlist/{SITE}/reported", json={"reported": True})
    assert resp.status_code == 200
    assert resp.json()["reported_to_certin"] == datetime.now(UTC).date().isoformat()
    assert resp.json()["notes"] is None


def test_reported_false_clears_the_date_and_keeps_notes_when_no_note_given(make_client, store) -> None:
    _seed_watch(store, notes="keep me")
    with make_client() as client:
        client.post(f"/api/watchlist/{SITE}/reported", json={"reported": True, "date": "2026-12-02"})
        resp = client.post(f"/api/watchlist/{SITE}/reported", json={"reported": False, "note": None})
    assert resp.status_code == 200
    assert resp.json()["reported_to_certin"] is None
    assert resp.json()["notes"] == "keep me"


def test_reported_unknown_domain_is_404(make_client) -> None:
    with make_client() as client:
        resp = client.post("/api/watchlist/nobody.gov.in/reported", json={"reported": True})
    assert resp.status_code == 404


@pytest.mark.parametrize("path", ["/api/watchlist/localhost/reported", "/api/watchlist/bad..name/reported",
                                  "/api/watchlist/site.gov.in:443/reported"])
def test_reported_bad_domain_is_400(make_client, store, path: str) -> None:
    _seed_watch(store)
    with make_client() as client:
        assert client.post(path, json={"reported": True}).status_code == 400


def test_reported_bad_date_is_422(make_client, store) -> None:
    _seed_watch(store)
    with make_client() as client:
        resp = client.post(f"/api/watchlist/{SITE}/reported", json={"reported": True, "date": "2026-13-40"})
    assert resp.status_code == 422


def test_domain_path_is_lower_cased(make_client, store) -> None:
    _seed_watch(store)
    with make_client() as client:
        resp = client.post("/api/watchlist/SITE.GOV.IN/reported", json={"reported": True, "date": "2026-12-03"})
    assert resp.status_code == 200
    assert resp.json()["domain"] == SITE


# --- watchlist: re-check ---------------------------------------------------------------------------


def test_recheck_starts_a_full_scan_of_a_watched_domain(make_client, store) -> None:
    _seed_watch(store)
    with make_client(mode="red") as client:
        resp = client.post(f"/api/watchlist/{SITE}/recheck")
        assert resp.status_code == 200
        sid = resp.json()["scan_id"]
        body = _wait_done(client, sid)
    assert body["scan"]["kind"] == "scan"
    assert body["scan"]["domain"] == SITE
    assert body["scan"]["target"] == SITE


def test_recheck_unknown_domain_is_404_and_creates_no_scan(make_client, store) -> None:
    with make_client() as client:
        resp = client.post("/api/watchlist/nobody.gov.in/recheck")
        assert resp.status_code == 404
        assert client.get("/api/scans").json() == []


def test_recheck_bad_domain_is_400(make_client) -> None:
    with make_client() as client:
        assert client.post("/api/watchlist/localhost/recheck").status_code == 400


# --- ownership (DNS TXT) ---------------------------------------------------------------------------


def test_ownership_creates_one_stable_token_and_the_record_names(make_client, store) -> None:
    with make_client() as client:
        first = client.get("/api/domains/Example.GOV.in/ownership")
        second = client.get("/api/domains/example.gov.in/ownership")
    assert first.status_code == 200 and second.status_code == 200
    body = first.json()
    assert body["domain"] == "example.gov.in"
    assert body["verified"] is False
    assert body["record_name"] == "_kavach-verify.example.gov.in"
    assert body["token"] and body["record_value"] == f"kavach-verify={body['token']}"
    assert second.json()["token"] == body["token"]
    assert asyncio.run(store.get_ownership("example.gov.in"))["ownership_token"] == body["token"]


def test_ownership_bad_domain_is_400(make_client) -> None:
    with make_client() as client:
        assert client.get("/api/domains/localhost/ownership").status_code == 400
        assert client.get("/api/domains/not_a_domain/ownership").status_code == 400


def test_verify_without_a_token_is_400(make_client) -> None:
    with make_client() as client:
        resp = client.post("/api/domains/fresh.gov.in/ownership/verify")
    assert resp.status_code == 400


def test_verify_passes_when_the_txt_record_matches(make_client, store, monkeypatch) -> None:
    _seed_watch(store)
    lookups: list[str] = []

    async def fake_resolve(name: str) -> DnsInfo:
        lookups.append(name)
        return _dns(txt=["spf-something", "kavach-verify=" + token])

    with make_client() as client:
        token = client.get(f"/api/domains/{SITE}/ownership").json()["token"]
        monkeypatch.setattr(dns_tools, "resolve", fake_resolve)
        resp = client.post(f"/api/domains/{SITE}/ownership/verify")
        assert resp.status_code == 200
        body = resp.json()
        assert body["verified"] is True
        assert body["domain"] == SITE
        assert "kavach-verify=" + token in body["found"]
        assert isinstance(body["detail"], str) and body["detail"]
        assert lookups == [f"_kavach-verify.{SITE}"]

        assert client.get(f"/api/domains/{SITE}/ownership").json()["verified"] is True
        watch = client.get("/api/watchlist").json()
        assert watch[0]["verified_owner"] is True


def test_verify_fails_on_a_wrong_value_and_creates_the_domain_row(make_client, store, monkeypatch) -> None:
    async def fake_resolve(name: str) -> DnsInfo:
        return _dns(txt=["kavach-verify=wrong"])

    with make_client() as client:
        client.get("/api/domains/new-site.gov.in/ownership")
        monkeypatch.setattr(dns_tools, "resolve", fake_resolve)
        body = client.post("/api/domains/new-site.gov.in/ownership/verify").json()
    assert body["verified"] is False
    assert body["found"] == ["kavach-verify=wrong"]
    assert asyncio.run(store.get_ownership("new-site.gov.in"))["verified_owner"] is False


def test_failed_lookup_is_not_verified_and_never_clears_the_flag(make_client, store, monkeypatch) -> None:
    _seed_watch(store)

    async def good(name: str) -> DnsInfo:
        return _dns(txt=[f"kavach-verify={token}"])

    async def broken(name: str) -> DnsInfo:
        return _dns(error="TXT: lookup refused")

    async def crash(name: str) -> DnsInfo:
        raise RuntimeError("resolver exploded")

    with make_client() as client:
        token = client.get(f"/api/domains/{SITE}/ownership").json()["token"]
        monkeypatch.setattr(dns_tools, "resolve", good)
        assert client.post(f"/api/domains/{SITE}/ownership/verify").json()["verified"] is True

        monkeypatch.setattr(dns_tools, "resolve", broken)
        resp = client.post(f"/api/domains/{SITE}/ownership/verify")
        assert resp.status_code == 200 and resp.json()["verified"] is False
        assert "failed" in resp.json()["detail"]

        monkeypatch.setattr(dns_tools, "resolve", crash)
        resp = client.post(f"/api/domains/{SITE}/ownership/verify")
        assert resp.status_code == 200 and resp.json()["verified"] is False

    assert asyncio.run(store.get_ownership(SITE))["verified_owner"] is True


def test_slow_lookup_times_out_as_not_verified(make_client, store, monkeypatch) -> None:
    async def slow(name: str) -> DnsInfo:
        await asyncio.sleep(5)
        return _dns()

    monkeypatch.setattr(main, "DNS_TIMEOUT_S", 0.05)
    monkeypatch.setattr(dns_tools, "resolve", slow)
    with make_client() as client:
        client.get(f"/api/domains/{SITE}/ownership")
        resp = client.post(f"/api/domains/{SITE}/ownership/verify")
    assert resp.status_code == 200
    assert resp.json()["verified"] is False
    assert "timed out" in resp.json()["detail"]


# --- Twin Hunter -----------------------------------------------------------------------------------


def test_twins_runs_a_twins_scan(make_client) -> None:
    with make_client() as client:
        resp = client.post("/api/twins", json={"domain": "Site.GOV.in"})
        assert resp.status_code == 200
        sid = resp.json()["scan_id"]
        body = _wait_done(client, sid)
    assert body["scan"]["kind"] == "twins"
    assert body["scan"]["domain"] == SITE
    assert body["scan"]["status"] == "done"
    assert any(f["kind"] == "lookalike_domain" for f in body["findings"])


@pytest.mark.parametrize("payload", [{"domain": "localhost"}, {"domain": "bad..name"}])
def test_twins_bad_domain_is_400(make_client, payload) -> None:
    with make_client() as client:
        assert client.post("/api/twins", json=payload).status_code == 400


def test_twins_empty_or_missing_body_is_422(make_client) -> None:
    with make_client() as client:
        assert client.post("/api/twins", json={}).status_code == 422
        assert client.post("/api/twins", json={"domain": ""}).status_code == 422


# --- campaigns -------------------------------------------------------------------------------------


def _victim_finding(url: str, kind: str = "redirect_hijack") -> Finding:
    return Finding(
        agent="chameleon",
        kind=kind,
        severity=90,
        summary="Visitors from Google are sent to a casino site",
        url=url,
        evidence=[],
        data={"profiles": {"mobile_google": {"redirect_chain": [
            {"url": url}, {"url": "https://dh91t.inonline.games/"}, {"url": "https://rs9-in.rs9uniors.com/en/casino"},
        ]}}},
    )


def test_campaigns_empty_store(make_client) -> None:
    with make_client() as client:
        body = client.get("/api/campaigns").json()
    assert body["campaigns"] == [] and body["graph"] == {"nodes": [], "edges": []}
    assert "generated_at" in body


def test_campaigns_group_confirmed_findings_only(make_client, store) -> None:
    async def seed() -> None:
        sid = str(uuid.uuid4())
        await store.create_scan(scan_id=sid, domain="sweep", target="seed", kind="scan")
        await store.add_findings(sid, [
            _victim_finding("https://library.kohinoor.edu.in/"),
            _victim_finding("https://uniteduniversity.edu.in/"),
            _victim_finding("https://www.pupexamination.ac.in/"),
            _victim_finding("https://quiet.gov.in/", kind="indexed_spam"),  # not a confirmed kind
        ])

    asyncio.run(seed())
    with make_client() as client:
        body = client.get("/api/campaigns").json()
    assert len(body["campaigns"]) == 1
    campaign = body["campaigns"][0]
    assert campaign["label"] == "dh91t.inonline.games network"
    assert campaign["victims"] == sorted([
        "library.kohinoor.edu.in", "uniteduniversity.edu.in", "www.pupexamination.ac.in",
    ])
    assert campaign["findings"] == 3
    assert "quiet.gov.in" not in str(body)


def test_store_confirmed_findings_limit_and_order(store) -> None:
    async def run() -> list[dict]:
        sid = str(uuid.uuid4())
        await store.create_scan(scan_id=sid, domain="x.gov.in", target="x.gov.in", kind="scan")
        await store.add_findings(sid, [
            _victim_finding("https://a.gov.in/"),
            Finding(agent="librarian", kind="indexed_spam", severity=60, summary="s", url="https://b.gov.in/"),
            _victim_finding("https://c.gov.in/", kind="cloaking"),
        ])
        return await store.confirmed_findings(limit=1)

    rows = asyncio.run(run())
    assert len(rows) == 1
    assert rows[0]["kind"] == "cloaking" and rows[0]["url"] == "https://c.gov.in/"
    assert set(rows[0]) == {"id", "scan_id", "agent", "kind", "severity", "summary", "url", "data", "created_at"}


# --- sitemap sweeps --------------------------------------------------------------------------------


@pytest.fixture
def fake_sweep(monkeypatch):
    calls: list[dict] = []

    async def run_sweep(domains, *, store, sinks, ctx, limit=40, scan_id=None, registry=None, follow_up=None):
        calls.append({"domains": list(domains), "limit": limit, "scan_id": scan_id,
                      "follow_up": follow_up})
        await store.finish_scan(scan_id, risk_score=None, level="unknown", headline="sweep done")
        return scan_id

    import apps.api.kavach_api.orchestrator as orchestrator

    monkeypatch.setattr(orchestrator, "run_sweep", run_sweep, raising=False)
    return calls


def test_sweep_with_domains_runs_run_sweep(make_client, fake_sweep) -> None:
    with make_client() as client:
        resp = client.post("/api/sweeps", json={"domains": ["a.gov.in", " B.nic.in ", "a.gov.in"], "limit": 7})
        assert resp.status_code == 200
        sid = resp.json()["scan_id"]
        body = _wait_done(client, sid)
    assert body["scan"]["kind"] == "sweep"
    assert body["scan"]["domain"] == "sweep"
    assert body["scan"]["target"] == "sweep: 2 domains"
    assert len(fake_sweep) == 1
    assert fake_sweep[0]["domains"] == ["a.gov.in", "b.nic.in"]
    assert fake_sweep[0]["limit"] == 7
    assert fake_sweep[0]["scan_id"] == sid
    assert callable(fake_sweep[0]["follow_up"])


def test_sweep_without_domains_uses_the_official_list(make_client, fake_sweep) -> None:
    with make_client() as client:
        sid = client.post("/api/sweeps", json={}).json()["scan_id"]
        body = _wait_done(client, sid)
    assert body["scan"]["target"] == "sweep: known official domains"
    assert fake_sweep[0]["domains"] == [] and fake_sweep[0]["limit"] == 40


@pytest.mark.parametrize("payload", [
    {"domains": ["localhost"]},
    {"domains": ["https://a.gov.in/x"]},
    {"domains": ["a.gov.in"], "limit": 0},
    {"domains": ["a.gov.in"], "limit": 501},
    {"domains": ["x.gov.in"] * 201},
])
def test_sweep_bad_input_is_400_or_422(make_client, fake_sweep, payload) -> None:
    with make_client() as client:
        resp = client.post("/api/sweeps", json=payload)
    assert resp.status_code in (400, 422)
    assert fake_sweep == []


def test_sweep_bad_domain_is_400(make_client, fake_sweep) -> None:
    with make_client() as client:
        assert client.post("/api/sweeps", json={"domains": ["localhost"]}).status_code == 400
    assert fake_sweep == []


async def test_watchlist_rows_carry_latest_full_scan_level() -> None:
    from apps.api.kavach_api.store import MemoryStore

    store = MemoryStore()
    await store.create_scan(scan_id="s1", domain="a.ac.in", target="a.ac.in", kind="scan")
    await store.finish_scan("s1", risk_score=85, level="red", headline="a.ac.in shows spam")
    await store.create_scan(scan_id="h1", domain="hunt", target="hunt", kind="hunt")
    await store.upsert_watchlist("a.ac.in", still_compromised=True, last_scan_id="h1")
    await store.upsert_watchlist("b.ac.in", still_compromised=True)  # confirmed by a hunt only
    rows = {r["domain"]: r for r in await store.list_watchlist()}
    assert (rows["a.ac.in"]["level"], rows["a.ac.in"]["risk_score"]) == ("red", 85)
    assert rows["a.ac.in"]["headline"] == "a.ac.in shows spam"
    assert rows["a.ac.in"]["scan_id"] == "s1" and rows["a.ac.in"]["last_scan"] is not None
    assert (rows["b.ac.in"]["level"], rows["b.ac.in"]["risk_score"]) == ("red", None)
    await store.upsert_watchlist("b.ac.in", still_compromised=False)
    assert (await store.get_watch("b.ac.in"))["level"] is None
