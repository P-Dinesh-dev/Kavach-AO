"""Hunter's crt.sh step runs concurrently under a time budget. Offline: crt.sh is faked, budgets are tiny."""

from __future__ import annotations

import asyncio
import re
import time

import pytest

from agents.core import FakeLLM, Settings
from agents.core.base import AgentContext
from agents.core.events import Emitter, MemorySink
from agents.hunter import agent as hunter
from agents.hunter.agent import HunterAgent
from tools.models import CertName, SearchResult, SweepResult

SPAM = "https://sujogportal.odisha.gov.in/banpur"  # parent: odisha.gov.in (also a state portal)
SPAM_TITLE = "Slot Gacor Maxwin Daftar Situs Slot Terpercaya"
SPAM_SNIPPET = "slot gacor togel maxwin"


def make_agent(tmp_path) -> HunterAgent:
    ctx = AgentContext(settings=Settings(data_dir=tmp_path), llm=FakeLLM({}))
    return HunterAgent(ctx)


def recorder() -> tuple[Emitter, MemorySink]:
    sink = MemorySink()
    return Emitter("test", "hunter", [sink]), sink


def step_messages(sink: MemorySink) -> list[str]:
    return [e.message for e in sink.events if e.type == "step"]


async def search_hit(query, num=10, **kwargs):
    return [SearchResult(query=query, title=SPAM_TITLE, url=SPAM, snippet=SPAM_SNIPPET, source="serpapi")]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No search, sitemap or Common Crawl. crt.sh answers nothing unless a test replaces it."""

    async def no_search(query, num=10, **kwargs):
        return []

    async def no_sweep(domain, max_urls=500):
        return SweepResult(domain=domain)

    async def no_cc(pattern, limit=200):
        return []

    async def no_certs(domain):
        return []

    monkeypatch.setattr("tools.search.search", no_search)
    monkeypatch.setattr("tools.search.site_search", no_search)
    monkeypatch.setattr("tools.sitemap.sweep", no_sweep)
    monkeypatch.setattr("tools.commoncrawl.cc_search", no_cc)
    monkeypatch.setattr("tools.crtsh.cert_names", no_certs)


async def test_cert_lookups_keep_parent_order_when_answers_arrive_out_of_order(monkeypatch):
    delays = {"a.gov.in": 0.12, "b.gov.in": 0.0, "c.gov.in": 0.06}

    async def slow_certs(domain):
        await asyncio.sleep(delays[domain])
        return [CertName(name=f"x.{domain}")]

    monkeypatch.setattr("tools.crtsh.cert_names", slow_certs)
    out = await hunter._cert_lookups(["a.gov.in", "b.gov.in", "c.gov.in"], budget_s=5)

    assert [parent for parent, _ in out] == ["a.gov.in", "b.gov.in", "c.gov.in"]
    assert [names[0].name for _, names in out] == ["x.a.gov.in", "x.b.gov.in", "x.c.gov.in"]


async def test_cert_lookups_never_run_more_than_the_concurrency_limit(monkeypatch):
    in_flight = 0
    peak = 0

    async def counting_certs(domain):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.02)
        in_flight -= 1
        return []

    monkeypatch.setattr("tools.crtsh.cert_names", counting_certs)
    parents = [f"d{i}.gov.in" for i in range(10)]
    out = await hunter._cert_lookups(parents, budget_s=5)

    assert len(out) == 10 and all(names == [] for _, names in out)
    assert peak == hunter.CRT_CONCURRENCY == 4


async def test_hanging_parent_is_skipped_when_the_step_budget_runs_out(monkeypatch):
    async def certs(domain):
        if domain == "hang.gov.in":
            await asyncio.sleep(30)  # would take far longer than the test allows
        return [CertName(name=f"ok.{domain}")]

    monkeypatch.setattr("tools.crtsh.cert_names", certs)
    started = time.monotonic()
    out = dict(await hunter._cert_lookups(["ok1.gov.in", "hang.gov.in", "ok2.gov.in"], budget_s=0.2))
    elapsed = time.monotonic() - started

    assert elapsed < 2.0
    assert out["hang.gov.in"] is None
    assert out["ok1.gov.in"][0].name == "ok.ok1.gov.in"
    assert out["ok2.gov.in"][0].name == "ok.ok2.gov.in"


async def test_a_failing_lookup_counts_as_skipped_not_as_a_crash(monkeypatch):
    async def certs(domain):
        if domain == "boom.gov.in":
            raise RuntimeError("unexpected")
        return []

    monkeypatch.setattr("tools.crtsh.cert_names", certs)
    out = await hunter._cert_lookups(["boom.gov.in", "fine.gov.in"], budget_s=5)
    assert out == [("boom.gov.in", None), ("fine.gov.in", [])]


async def test_hunt_finishes_inside_the_budget_with_one_parent_hanging_and_reports_the_skip(tmp_path, monkeypatch):
    monkeypatch.setattr(hunter, "CRT_STEP_BUDGET_S", 0.3)

    async def certs(domain):
        if domain == "odisha.gov.in":
            await asyncio.sleep(30)
        return []

    monkeypatch.setattr("tools.search.search", search_hit)
    monkeypatch.setattr("tools.crtsh.cert_names", certs)
    emit, sink = recorder()

    started = time.monotonic()
    findings = await make_agent(tmp_path).hunt(["site:gov.in slot gacor"], emit, max_queries=3)
    elapsed = time.monotonic() - started

    assert elapsed < 3.0
    assert [f.url for f in findings] == [SPAM]  # the search lead is kept
    skipped = [m for m in step_messages(sink) if m.startswith("crt.sh:")]
    assert len(skipped) == 1
    assert re.fullmatch(r"crt\.sh: 1 of \d+ domains did not answer in time; skipped", skipped[0])


async def test_hunt_with_no_hang_reports_no_skip(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.search.search", search_hit)
    emit, sink = recorder()
    await make_agent(tmp_path).hunt(["site:gov.in slot gacor"], emit, max_queries=3)
    assert not [m for m in step_messages(sink) if m.startswith("crt.sh:")]


async def test_validate_sources_looks_up_each_parent_once(tmp_path, monkeypatch):
    calls: list[str] = []

    async def certs(domain):
        calls.append(domain)
        return [CertName(name="a.gov.in")] if domain == "a.gov.in" else []

    async def site(domain, terms, num=20):
        return []

    monkeypatch.setattr("tools.crtsh.cert_names", certs)
    monkeypatch.setattr("tools.search.site_search", site)
    known = ["https://a.gov.in/x", "https://x.a.gov.in/z", "https://b.gov.in/y"]

    rates = await make_agent(tmp_path).validate_sources(known, None)

    assert calls.count("a.gov.in") == 1  # x.a.gov.in shares the parent a.gov.in
    assert sorted(calls) == ["a.gov.in", "b.gov.in"]
    assert rates["crtsh"] == pytest.approx(1 / 3)  # only the apex host a.gov.in is in its names
