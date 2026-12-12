"""Hunter tests. Offline: tools are monkeypatched, the LLM is FakeLLM."""

from __future__ import annotations

import json

import pytest

from agents.core import FakeLLM, LLMError, Settings, null_emitter
from agents.core.base import AgentContext
from agents.hunter.agent import HunterAgent
from agents.hunter.seeds import KEYWORD_GROUPS, KNOWN_CASES, OFFICIAL_SUFFIXES, build_seeds
from tools.models import CertName, SearchResult, SweepResult

SPAM = "https://sujogportal.odisha.gov.in/banpur"
SPAM_B = "https://klscollege.ac.in/kls_admin/studymaterial/caritogel/"
BENIGN = "https://www.odisha.gov.in/notice"
NON_OFFICIAL = "https://slot-gacor-deposit.example.com/daftar"


def result(url: str, title: str, snippet: str = "", query: str = "q") -> SearchResult:
    return SearchResult(query=query, title=title, url=url, snippet=snippet, source="serpapi")


def make_agent(tmp_path, llm=None, answers=None) -> HunterAgent:
    ctx = AgentContext(settings=Settings(data_dir=tmp_path), llm=llm or FakeLLM(answers or {}))
    return HunterAgent(ctx)


def judge_answers(*items: tuple[str, bool, float, str | None]) -> dict:
    return {
        "HuntJudgement": {
            "items": [
                {"url": u, "is_spam": s, "confidence": c, "pivot_phrase": p} for u, s, c, p in items
            ]
        }
    }


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Default stubs so no test touches the network. Tests override what they need."""

    async def no_certs(domain):
        return []

    async def no_sweep(domain, max_urls=500):
        return SweepResult(domain=domain)

    async def no_cc(pattern, limit=200):
        return []

    async def no_search(query, num=10, **kwargs):
        return []

    monkeypatch.setattr("tools.crtsh.cert_names", no_certs)
    monkeypatch.setattr("tools.sitemap.sweep", no_sweep)
    monkeypatch.setattr("tools.commoncrawl.cc_search", no_cc)
    monkeypatch.setattr("tools.search.search", no_search)
    monkeypatch.setattr("tools.search.site_search", no_search)


def test_seeds_cover_suffixes_and_keywords():
    seeds = build_seeds()
    assert len(seeds) == len(OFFICIAL_SUFFIXES) * len(KEYWORD_GROUPS)
    assert len(set(seeds)) == len(seeds)
    first_eight = seeds[:8]
    assert {s.split()[0] for s in first_eight} == {f"site:{s}" for s in OFFICIAL_SUFFIXES}
    assert any('"slot gacor"' in s for s in seeds)


def test_known_cases_are_not_default_seeds():
    assert all("odisha" not in s for s in build_seeds())
    assert len(KNOWN_CASES) >= 4


async def test_ranks_dedupes_and_drops_non_official(tmp_path, monkeypatch):
    results = [
        result(SPAM, "Slot Gacor Maxwin Daftar Situs Slot Terpercaya", "slot gacor togel"),
        result(SPAM + "/", "duplicate of the same page", "slot gacor togel"),  # same URL after normalising
        result(NON_OFFICIAL, "Slot gacor deposit pulsa", "slot gacor"),  # not an official domain
        result(BENIGN, "Notice for students", "Exam schedule"),
        result(SPAM_B, "KLS study material", "togel slot maxwin"),
    ]

    async def fake_search(query, num=10):
        return results

    monkeypatch.setattr("tools.search.search", fake_search)
    llm = FakeLLM(judge_answers((SPAM, True, 0.9, None), (SPAM_B, True, 0.6, None)))
    agent = make_agent(tmp_path, llm=llm)

    findings = await agent.hunt(["site:gov.in slot gacor"], null_emitter(), max_queries=3)

    urls = [f.url for f in findings]
    assert urls == [SPAM, SPAM_B]  # sorted by severity, one entry per URL, no non-official hosts
    assert findings[0].severity == 90 and findings[1].severity == 60
    assert all(f.kind == "suspect_url" and f.agent == "hunter" for f in findings)
    assert findings[0].data["domain"] == "sujogportal.odisha.gov.in"
    assert findings[0].data["source"] == "search"
    assert findings[0].data["query"] == "site:gov.in slot gacor"
    assert "pivot_from" in findings[0].data and findings[0].data["pivot_from"] is None


async def test_search_quota_is_respected(tmp_path, monkeypatch):
    calls: list[str] = []

    async def counting_search(query, num=10, **kwargs):
        calls.append(query)
        return [result(SPAM, "Slot gacor", "togel", query=query)]

    monkeypatch.setattr("tools.search.search", counting_search)
    agent = make_agent(tmp_path, llm=FakeLLM(judge_answers((SPAM, True, 0.8, None))))

    await agent.hunt(None, null_emitter(), max_queries=3)
    assert len(calls) == 3

    calls.clear()
    await agent.hunt(None, null_emitter(), max_queries=8)
    assert len(calls) <= 8


async def test_pivot_search_is_issued_and_counted(tmp_path, monkeypatch):
    phrase = "Daftar Situs Slot Gacor Terpercaya"
    calls: list[str] = []
    pivot_url = "https://klscollege.ac.in/kls_admin/studymaterial/caritogel/"

    async def fake_search(query, num=10):
        calls.append(query)
        if query.startswith('"'):
            return [result(pivot_url, "Caritogel", phrase)]
        return [result(SPAM, "Slot gacor", phrase)]

    monkeypatch.setattr("tools.search.search", fake_search)
    llm = FakeLLM(judge_answers((SPAM, True, 0.9, phrase), (pivot_url, True, 0.7, None)))
    agent = make_agent(tmp_path, llm=llm)

    findings = await agent.hunt(["site:gov.in slot gacor"], null_emitter(), max_queries=8)

    assert f'"{phrase}"' in calls
    assert len(calls) <= 8
    pivoted = [f for f in findings if f.url == pivot_url]
    assert pivoted and pivoted[0].data["pivot_from"] == SPAM
    assert pivoted[0].data["source"] == "pivot"


async def test_validate_sources_hit_rates_and_weights_file(tmp_path, monkeypatch):
    known = ["https://a.gov.in/x", "https://b.gov.in/y"]

    async def site(domain, terms, num=20):
        return [result("https://a.gov.in/x", "a")] if domain == "a.gov.in" else []

    async def certs(domain):
        return [CertName(name="a.gov.in"), CertName(name="b.gov.in")]

    async def sweep(domain, max_urls=500):
        return SweepResult(domain=domain, urls=[])

    async def cc(pattern, limit=200):
        return []

    monkeypatch.setattr("tools.search.site_search", site)
    monkeypatch.setattr("tools.crtsh.cert_names", certs)
    monkeypatch.setattr("tools.sitemap.sweep", sweep)
    monkeypatch.setattr("tools.commoncrawl.cc_search", cc)
    agent = make_agent(tmp_path)

    rates = await agent.validate_sources(known, null_emitter())

    assert rates == {"search": 0.5, "crtsh": 1.0, "sitemap": 0.0, "commoncrawl": 0.0}
    saved = json.loads((tmp_path / "cache" / "hunter" / "source_weights.json").read_text(encoding="utf-8"))
    assert saved["known_urls"] == 2
    assert saved["weights"] == {"search": 0.5, "crtsh": 1.0, "sitemap": 0.2, "commoncrawl": 0.2}


async def test_saved_weights_scale_hunt_scores(tmp_path, monkeypatch):
    weights_dir = tmp_path / "cache" / "hunter"
    weights_dir.mkdir(parents=True)
    (weights_dir / "source_weights.json").write_text(
        json.dumps({"weights": {"search": 0.5}}), encoding="utf-8"
    )

    async def fake_search(query, num=10):
        return [result(SPAM, "Slot gacor", "togel")]

    monkeypatch.setattr("tools.search.search", fake_search)
    agent = make_agent(tmp_path, llm=FakeLLM(judge_answers((SPAM, True, 0.9, None))))

    findings = await agent.hunt(["site:gov.in slot gacor"], null_emitter(), max_queries=3)

    assert findings[0].severity == 45  # 0.9 * 100 * 0.5


async def test_llm_failure_falls_back_to_rule_scores(tmp_path, monkeypatch):
    class DownLLM(FakeLLM):
        async def judge(self, *a, **kw):  # type: ignore[override]
            raise LLMError("all models failed")

    async def fake_search(query, num=10):
        return [
            result(SPAM, "Slot Gacor Maxwin Daftar Situs Slot Terpercaya", "slot gacor togel maxwin"),
            result(BENIGN, "Notice for students", "Exam schedule"),
        ]

    monkeypatch.setattr("tools.search.search", fake_search)
    agent = make_agent(tmp_path, llm=DownLLM())

    findings = await agent.hunt(["site:gov.in slot gacor"], null_emitter(), max_queries=3)

    assert [f.url for f in findings] == [SPAM]
    assert findings[0].severity >= 60
    assert findings[0].data["judged_by"] == "rules"
    assert any("rule score" in r for r in findings[0].data["reasons"])
