"""Pathfinder agent end to end with the forensic tools faked (no network)."""

import json

import pytest

from agents.core import AgentContext, MemorySink, Settings, null_emitter
from agents.pathfinder import agent as pf
from tests.pathfinder.test_pathfinder_reasoning import CLOAK, INDEXED, SITE


class _FakeLLM:
    async def complete(self, *a, **k):
        return "ciet.ncert.gov.in was most likely hacked through an old plugin."


@pytest.fixture
def fake_tools(monkeypatch):
    from tools.forensics import infra, software, timeline
    from tools.models import FetchResult

    async def fetch(url, profile="desktop", **k):
        return FetchResult(url=url, profile=profile, final_url=url, status=200, html="<footer>Designed by Acme Infotech</footer>")

    async def assess(url, html, headers, **k):
        return software.SoftwareReport(url=url, components=[], exposures=[], errors=[])

    async def history(host, urls, spam_hosts, pages, **k):
        return timeline.Timeline(host=host, first_seen="2026-03-01", days_hidden=290, sightings=[], errors=[])

    async def hosting(host):
        return infra.Hosting(host=host, ips=["1.2.3.4"], cname=[], asn="AS1", asn_org="NIC", country="IN",
                             prefix=None, error=None)

    monkeypatch.setattr("tools.http.fetch", fetch)
    monkeypatch.setattr(software, "assess", assess)
    monkeypatch.setattr(timeline, "history", history)
    monkeypatch.setattr(infra, "hosting", hosting)


async def test_agent_explains_a_hacked_site_and_links_peers(fake_tools):
    ctx = AgentContext(settings=Settings())
    ctx.llm = _FakeLLM()  # type: ignore[assignment]
    agent = pf.PathfinderAgent(ctx)
    payload = json.dumps({
        "target": SITE, "scan_id": "s1", "findings": [CLOAK, INDEXED], "history": [],
        "peers": [{"site": "other.gov.in", "keys": {"ip": ["1.2.3.4"]}}],
    })
    sink = MemorySink()
    found = await agent.scan(payload, null_emitter())
    assert len(found) == 1
    rc = found[0]
    assert rc.kind == "root_cause" and rc.agent == "pathfinder"
    assert rc.data["compromise_type"] == "server_compromise"
    assert rc.data["days_hidden"] == 290
    assert rc.data["narrative"].startswith("ciet.ncert.gov.in was most likely")
    assert any(c["vector"].startswith("Shared server with 1 other") for c in rc.data["entry"])
    assert rc.data["systemic_keys"]["vendor"] == ["Acme Infotech"]
    assert sink is not None


async def test_agent_on_a_clean_site_traces_nothing(fake_tools):
    agent = pf.PathfinderAgent(AgentContext(settings=Settings()))
    found = await agent.scan(json.dumps({"target": "clean.gov.in", "findings": []}), null_emitter())
    assert found[0].kind == "clean"


async def test_lab_targets_are_not_traced(fake_tools):
    agent = pf.PathfinderAgent(AgentContext(settings=Settings()))
    found = await agent.scan(json.dumps({"target": "127.0.0.1", "findings": [CLOAK]}), null_emitter())
    assert found[0].kind == "clean" and "lab target" in found[0].summary
    assert pf._lab_host("lab.kavach.test") and not pf._lab_host("ciet.ncert.gov.in")
