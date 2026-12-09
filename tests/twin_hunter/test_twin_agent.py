"""Twin Hunter agent: offline run with stubbed tools.* modules, respx for crt.sh and FakeLLM for the judge."""

from __future__ import annotations

import sys
import types

import httpx
import pytest
import respx

import agents.twin_hunter.crt as crt_module
from agents.core import AgentContext, Emitter, FakeLLM, LLMError, MemorySink
from agents.twin_hunter.agent import TwinHunterAgent
from agents.twin_hunter.rules import rule_verdict, severity_for
from tools.models import DnsInfo, FetchResult, RdapInfo

OFFICIAL = "incometax.gov.in"
LOOKALIKE = "incometax-refund.in"  # young, copies the official text, asks for a refund login
UNRELATED = "incometx.in"  # old, a different website (typo name, no credential word)
OFFICIAL_BODY = (
    "Welcome to the Income Tax Department. File your return, check refund status, download forms "
    "and find tax office addresses across India."
)
OFFICIAL_HTML = f"<html><head><title>Income Tax Department</title></head><body>{OFFICIAL_BODY}</body></html>"
LOOKALIKE_HTML = (
    "<html><head><title>Income Tax Refund</title></head><body>"
    f"{OFFICIAL_BODY} Login with PAN and OTP to claim your refund now.</body></html>"
)
UNRELATED_HTML = "<html><head><title>Cafe menu</title></head><body>Fresh coffee and sandwiches daily.</body></html>"
CRT_PAYLOAD = [
    {"common_name": "incometax-refund.in", "name_value": "incometax-refund.in\nwww.incometax-refund.in"},
    {"common_name": "incometax.gov.in", "name_value": "incometax.gov.in\n*.incometax.gov.in"},
]


def _install_fake_tools(monkeypatch, *, live: set[str], ages: dict[str, int]) -> list[str]:
    """Replace tools.http / tools.dns / tools.rdap with fakes (sys.modules, so the real package may be absent)."""
    fetched: list[str] = []

    http_mod = types.ModuleType("tools.http")

    async def fetch(url, profile="desktop", *, follow=True, limit_s=None):
        host = url.split("//", 1)[1].split("/", 1)[0]
        fetched.append(host)
        if host == OFFICIAL:
            return FetchResult(url=url, profile=profile, final_url=url, status=200, html=OFFICIAL_HTML,
                               title="Income Tax Department")
        if host == LOOKALIKE:
            return FetchResult(url=url, profile=profile, final_url=url, status=200, html=LOOKALIKE_HTML,
                               title="Income Tax Refund")
        if host == UNRELATED:
            return FetchResult(url=url, profile=profile, final_url=url, status=200, html=UNRELATED_HTML,
                               title="Cafe menu")
        return FetchResult(url=url, profile=profile, error="connection refused")

    http_mod.fetch = fetch

    dns_mod = types.ModuleType("tools.dns")

    async def resolve_many(names, concurrency=10):
        return [
            DnsInfo(name=n, a=["192.0.2.10"]) if n in live else DnsInfo(name=n, nxdomain=True)
            for n in names
        ]

    dns_mod.resolve_many = resolve_many

    rdap_mod = types.ModuleType("tools.rdap")

    async def rdap(domain):
        return RdapInfo(domain=domain, age_days=ages.get(domain))

    rdap_mod.rdap = rdap

    monkeypatch.setitem(sys.modules, "tools.http", http_mod)
    monkeypatch.setitem(sys.modules, "tools.dns", dns_mod)
    monkeypatch.setitem(sys.modules, "tools.rdap", rdap_mod)
    return fetched


class RaisingLLM(FakeLLM):
    async def judge(self, system, user, schema, **kw):  # type: ignore[override]
        raise LLMError("all models failed (test)")


@pytest.fixture
def ages() -> dict[str, int]:
    return {LOOKALIKE: 20, UNRELATED: 3000}


@pytest.fixture(autouse=True)
def no_crt_backoff(monkeypatch):
    monkeypatch.setattr(crt_module, "CRT_BACKOFF_S", 0.0)


@respx.mock
async def test_rule_fallback_flags_young_copycat_and_clears_old_unrelated_site(monkeypatch, ages):
    respx.route(host="crt.sh").mock(return_value=httpx.Response(200, json=CRT_PAYLOAD))
    _install_fake_tools(monkeypatch, live={LOOKALIKE, UNRELATED}, ages=ages)
    sink = MemorySink()
    agent = TwinHunterAgent(AgentContext(llm=RaisingLLM(), browser=None))

    findings = await agent.scan(OFFICIAL, Emitter("scan-1", "twin_hunter", [sink]))

    lookalikes = [f for f in findings if f.kind == "lookalike_domain"]
    assert [f.data["domain"] for f in lookalikes] == [LOOKALIKE]
    finding = lookalikes[0]
    assert 60 <= finding.severity <= 95
    assert finding.data["resembles"] == OFFICIAL
    assert finding.data["age_days"] == 20
    assert finding.data["similarity"] > 0.6
    assert finding.data["judged_by"] == "rules"
    assert finding.data["phash_distance"] is None  # no browser: text only
    assert finding.url == f"https://{LOOKALIKE}/"
    # no retry_later: every check completed
    assert not [f for f in findings if f.kind == "retry_later"]
    steps = [e.message for e in sink.events if e.type == "step"]
    assert any("No live desktop configured" in s for s in steps)
    assert any("AI judge unavailable" in s for s in steps)


@respx.mock
async def test_ai_judge_verdict_is_used_when_available(monkeypatch, ages):
    respx.route(host="crt.sh").mock(return_value=httpx.Response(200, json=CRT_PAYLOAD))
    _install_fake_tools(monkeypatch, live={LOOKALIKE}, ages=ages)
    llm = FakeLLM(answers={"TwinVerdict": {"is_impersonation": True, "confidence": 0.9,
                                           "reason": "Copies the official homepage and asks for a PAN login."}})
    agent = TwinHunterAgent(AgentContext(llm=llm, browser=None))

    findings = await agent.scan(OFFICIAL, Emitter("scan-2", "twin_hunter", []))

    finding = next(f for f in findings if f.kind == "lookalike_domain")
    assert finding.data["judged_by"] == "ai"
    assert finding.severity == severity_for(0.9) == 92
    assert any(name == "TwinVerdict" for name, _ in llm.calls)
    assert finding.data["domain"] == LOOKALIKE  # first candidate judged (certificate names come first)


@respx.mock
async def test_crt_outage_is_retry_later_not_clean(monkeypatch, ages):
    respx.route(host="crt.sh").mock(side_effect=httpx.ConnectError("crt.sh down"))
    _install_fake_tools(monkeypatch, live=set(), ages=ages)
    sink = MemorySink()
    agent = TwinHunterAgent(AgentContext(llm=RaisingLLM(), browser=None))

    findings = await agent.scan(OFFICIAL, Emitter("scan-3", "twin_hunter", [sink]))

    retry = [f for f in findings if f.kind == "retry_later"]
    assert len(retry) == 1
    assert "crt.sh unreachable" in retry[0].summary
    assert "not a clean result" in retry[0].summary
    assert not [f for f in findings if f.kind == "lookalike_domain"]


@respx.mock
async def test_non_domain_target_does_nothing(monkeypatch):
    _install_fake_tools(monkeypatch, live=set(), ages={})
    agent = TwinHunterAgent(AgentContext(llm=RaisingLLM(), browser=None))
    assert await agent.scan("not-a-domain", Emitter("scan-4", "twin_hunter", [])) == []


def test_rule_verdict_young_similar_domain_is_impersonation():
    v = rule_verdict(domain="incometax-xyz.in", brand="incometax", age_days=20, similarity=0.7)
    assert v.is_impersonation
    assert "20 days" in v.reason


def test_rule_verdict_brand_plus_credential_word_is_impersonation_even_when_old():
    v = rule_verdict(domain="incometax-refund.com", brand="incometax", age_days=4000, similarity=0.1)
    assert v.is_impersonation
    assert "refund" in v.reason


def test_rule_verdict_clears_old_unrelated_site():
    v = rule_verdict(domain="incometax-cafe.in", brand="incometax", age_days=4000, similarity=0.2)
    assert not v.is_impersonation


def test_rule_verdict_unknown_age_needs_the_brand_rule():
    v = rule_verdict(domain="indiapost-track.in", brand="indiapost", age_days=None, similarity=0.9)
    assert not v.is_impersonation


def test_severity_band():
    assert severity_for(0.0) == 60
    assert severity_for(1.0) == 95
    assert severity_for(5.0) == 95
