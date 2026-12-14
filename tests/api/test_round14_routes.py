"""Round 14 API routes: per-scan cost, usage costs, privacy guard demo, agent memory."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agents.core.context import scan_scope
from apps.api.kavach_api.main import AppDeps, create_app
from tools import usage as ledger

from .conftest import build_registry

SCAN_ID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def client(settings, store, llm, fakes):
    deps = AppDeps(settings=settings, store=store, registry=build_registry(fakes, mode="red"), llm=llm,
                   browser_pool=None, scheduler=False)
    with TestClient(create_app(deps)) as c:
        yield c


def _seed_calls(settings) -> None:
    with scan_scope(SCAN_ID):
        ledger.record("groq", model="openai/gpt-oss-20b", kind="completion", ok=True, tokens_in=1000,
                      tokens_out=200, cost_usd=0.0002, scan_id=SCAN_ID, pii_redactions=2,
                      data_dir=settings.data_dir)
    ledger.record("gemini", model="gemini-3.5-flash", kind="completion", ok=True, tokens_in=500,
                  tokens_out=100, cost_usd=0.001, data_dir=settings.data_dir)


async def test_scan_cost_totals_only_that_scan(client, settings, store) -> None:
    await store.create_scan(scan_id=SCAN_ID, domain="a.ac.in", target="a.ac.in", kind="scan")
    _seed_calls(settings)
    r = client.get(f"/api/scans/{SCAN_ID}/cost")
    assert r.status_code == 200
    body = r.json()
    assert body["calls"] == 1
    assert body["tokens_in"] == 1000
    assert body["pii_redactions"] == 2
    assert body["cost_usd"] == pytest.approx(0.0002)
    assert body["cost_inr"] == pytest.approx(round(0.0002 * settings.usd_inr_rate, 2))


def test_scan_cost_unknown_scan_is_404(client) -> None:
    assert client.get(f"/api/scans/{SCAN_ID}/cost").status_code == 404
    assert client.get("/api/scans/not-a-uuid/cost").status_code == 404


def test_usage_has_costs_block(client, settings) -> None:
    _seed_calls(settings)
    costs = client.get("/api/usage").json()["costs"]
    assert costs["cost_usd"] == pytest.approx(0.0012)
    assert costs["pii_redactions"] == 2
    assert {p["provider"] for p in costs["by_provider"]} == {"groq", "gemini"}
    assert costs["by_provider"][0]["provider"] == "gemini"  # most expensive first
    assert "Free tiers bill nothing" in costs["note"]


def test_guard_masks_and_never_returns_the_mapping(client) -> None:
    text = "Call 9876543210 or mail head@college.ac.in about https://college.ac.in/page?id=9876543210"
    r = client.post("/api/guard/redact", json={"text": text})
    assert r.status_code == 200
    body = r.json()
    assert "9876543210 or" not in body["text"]
    assert "head@college.ac.in" not in body["text"]
    assert "https://college.ac.in/page?id=9876543210" in body["text"]  # URLs are evidence: never changed
    assert body["total"] == sum(body["counts"].values()) >= 2
    assert set(body) == {"text", "counts", "total"}


def test_guard_rejects_huge_text(client) -> None:
    assert client.post("/api/guard/redact", json={"text": "x" * 20001}).status_code == 422


def test_memory_search_and_stats_use_the_local_memory(client) -> None:
    stats = client.get("/api/memory/stats")
    assert stats.status_code == 200
    assert stats.json()["total"] == 0
    recent = client.get("/api/memory")
    assert recent.status_code == 200
    assert recent.json() == {"results": []}
    assert client.get("/api/memory", params={"q": "casino redirect", "k": 3}).json() == {"results": []}
