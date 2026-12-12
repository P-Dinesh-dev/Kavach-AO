"""Hunter frontier tests: grid rotation, result paging, time filter, brand pivots, novelty. Offline."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

import tools.search as search_tool
from agents.core import FakeLLM, Settings, null_emitter
from agents.core.base import AgentContext
from agents.hunter.agent import HunterAgent, _Frontier, extract_brands
from agents.hunter.seeds import KEYWORD_GROUPS, build_grid
from tools.models import SearchResult, SweepResult

real_search = search_tool.search  # captured before the autouse fixture stubs tools.search.search

SPAM = "https://sujogportal.odisha.gov.in/banpur"
SPAM_B = "https://klscollege.ac.in/kls_admin/studymaterial/caritogel/"
NEW = "https://new.gov.in/x"
BRAND_SITES = "site:ac.in OR site:edu.in OR site:gov.in OR site:nic.in OR site:res.in"
BUSTOGEL_QUERY = f'"BUSTOGEL" ({BRAND_SITES})'
GRID = build_grid()


def result(url: str, title: str, snippet: str = "", query: str = "q") -> SearchResult:
    return SearchResult(query=query, title=title, url=url, snippet=snippet, source="serpapi")


def make_agent(tmp_path, answers=None) -> HunterAgent:
    ctx = AgentContext(settings=Settings(data_dir=tmp_path), llm=FakeLLM(answers or {}))
    return HunterAgent(ctx)


def judge_answers(*items: tuple[str, bool, float, str | None]) -> dict:
    return {
        "HuntJudgement": {
            "items": [
                {"url": u, "is_spam": s, "confidence": c, "pivot_phrase": p} for u, s, c, p in items
            ]
        }
    }


def frontier_file(tmp_path):
    return tmp_path / "cache" / "hunter" / "frontier.json"


def write_frontier(tmp_path, payload: dict) -> None:
    path = frontier_file(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def read_frontier(tmp_path) -> dict:
    return json.loads(frontier_file(tmp_path).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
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


def recorder(monkeypatch, respond):
    """Install a fake tools.search.search that logs (query, kwargs) and returns respond(query)."""
    calls: list[tuple[str, dict]] = []

    async def fake(query, num=10, **kwargs):
        calls.append((query, kwargs))
        return respond(query)

    monkeypatch.setattr("tools.search.search", fake)
    return calls


# Brand extraction -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("BUSTOGEL Link Resmi Situs Togel Online", ["BUSTOGEL"]),
        ("JABARTOTO Link Alternatif Togel Online", ["JABARTOTO"]),
        ("OMACUAN » Situs Toto Togel", ["OMACUAN"]),
        ("ROKOKBET : Link Resmi", ["ROKOKBET"]),
        ("SULTANWIN $ Panduan", ["SULTANWIN"]),
        ("Daftar Slot Maxwin Langkah Login Situs Toto AGUSTOTO", ["AGUSTOTO"]),
        ("Admission notice 2026 | ANITS", []),
    ],
)
def test_extract_brands_from_spam_titles(title, expected):
    assert extract_brands(title) == expected


def test_extract_brands_dedupes_case_insensitively_and_keeps_order():
    assert extract_brands("BUSTOGEL » bustogel JABARTOTO BUSTOGEL") == ["BUSTOGEL", "JABARTOTO"]


# Frontier file ---------------------------------------------------------------------------------


def test_corrupt_frontier_file_loads_defaults(tmp_path):
    write_frontier(tmp_path, {})
    frontier_file(tmp_path).write_text("{not json", encoding="utf-8")
    frontier = _Frontier.load(frontier_file(tmp_path))
    assert frontier.cursor == 0 and frontier.pages == {} and frontier.known_hosts == set()
    assert frontier.brands_done == {}


def test_frontier_ignores_wrongly_typed_fields(tmp_path):
    write_frontier(tmp_path, {"cursor": "7", "pages": ["x"], "known_hosts": "a.gov.in", "brands_done": 3})
    frontier = _Frontier.load(frontier_file(tmp_path))
    assert frontier.cursor == 0 and frontier.pages == {} and frontier.known_hosts == set()
    assert frontier.brands_done == {}


async def test_corrupt_frontier_hunt_starts_from_the_top_of_the_grid(tmp_path, monkeypatch):
    frontier_file(tmp_path).parent.mkdir(parents=True)
    frontier_file(tmp_path).write_text("garbage", encoding="utf-8")
    calls = recorder(monkeypatch, lambda q: [])
    await make_agent(tmp_path).hunt(None, null_emitter(), max_queries=8)
    assert [q for q, _ in calls] == GRID[:6]
    assert read_frontier(tmp_path)["cursor"] == 6  # the corrupt file was replaced by a valid one


# Grid rotation ---------------------------------------------------------------------------------


def test_grid_is_full_size_and_interleaved():
    assert len(GRID) == 5 * len(KEYWORD_GROUPS) == len(set(GRID))
    assert all(a.split()[0] != b.split()[0] for a, b in zip(GRID, GRID[1:], strict=False))
    assert GRID[0] == 'site:gov.in "slot gacor"'  # the original keyword groups still lead the grid
    assert any('"situs toto"' in q for q in GRID)


async def test_cursor_advances_between_hunts(tmp_path, monkeypatch):
    calls = recorder(monkeypatch, lambda q: [])
    agent = make_agent(tmp_path)

    await agent.hunt(None, null_emitter(), max_queries=8)
    first = [q for q, _ in calls]
    calls.clear()
    await agent.hunt(None, null_emitter(), max_queries=8)
    second = [q for q, _ in calls]

    assert first == GRID[:6]
    assert second == GRID[6:12]
    assert not set(first) & set(second)


async def test_cursor_wraps_past_the_end_of_the_grid(tmp_path, monkeypatch):
    write_frontier(tmp_path, {"cursor": len(GRID) - 2})
    calls = recorder(monkeypatch, lambda q: [])
    await make_agent(tmp_path).hunt(None, null_emitter(), max_queries=8)
    assert [q for q, _ in calls] == [GRID[-2], GRID[-1], GRID[0], GRID[1], GRID[2], GRID[3]]
    assert read_frontier(tmp_path)["cursor"] == 4


async def test_explicit_seeds_bypass_rotation(tmp_path, monkeypatch):
    calls = recorder(monkeypatch, lambda q: [])
    await make_agent(tmp_path).hunt(["site:gov.in custom query"], null_emitter(), max_queries=8)
    assert calls == [("site:gov.in custom query", {})]  # no page, no time filter, as before
    saved = read_frontier(tmp_path)
    assert saved["cursor"] == 0 and saved["pages"] == {}


# Paging and time filter ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start_page", "returned", "expected_next"),
    [
        (0, SPAM, 1),  # every official result already known: go one page deeper
        (4, SPAM, 0),  # cap reached: back to page 0
        (0, NEW, 0),  # a new host surfaced: stay on this page
    ],
)
async def test_page_advances_when_results_are_known(tmp_path, monkeypatch, start_page, returned, expected_next):
    write_frontier(
        tmp_path,
        {"cursor": 0, "pages": {GRID[0]: start_page}, "known_hosts": ["sujogportal.odisha.gov.in"]},
    )
    calls = recorder(monkeypatch, lambda q: [result(returned, "Slot gacor", "togel")])
    agent = make_agent(tmp_path, answers=judge_answers((returned, True, 0.8, None)))

    await agent.hunt(None, null_emitter(), max_queries=3)

    first_kwargs = next(kw for q, kw in calls if q == GRID[0])
    assert first_kwargs["page"] == start_page
    assert read_frontier(tmp_path)["pages"][GRID[0]] == expected_next


async def test_every_third_grid_query_uses_the_recent_time_filter(tmp_path, monkeypatch):
    calls = recorder(monkeypatch, lambda q: [result(SPAM, "Slot gacor", "togel")])
    agent = make_agent(tmp_path, answers=judge_answers((SPAM, True, 0.8, None)))

    await agent.hunt(None, null_emitter(), max_queries=8)

    tbs = [kw.get("tbs") for q, kw in calls if q in GRID]
    assert tbs == [None, None, "qdr:m", None, None, "qdr:m"]


def test_search_forwards_page_and_tbs_to_serpapi_only(monkeypatch):
    seen: dict = {}

    async def fake_serp(query, num=10, *, page=0, tbs=None):
        seen["serp"] = (page, tbs)
        return []

    async def fake_brave(query, num=10):
        seen["brave"] = query
        return []

    monkeypatch.setattr(search_tool, "serp_search", fake_serp)
    monkeypatch.setattr(search_tool, "brave_search", fake_brave)

    asyncio.run(real_search("q", 10, page=2, tbs="qdr:m"))
    assert seen == {"serp": (2, "qdr:m"), "brave": "q"}


def test_search_cache_key_unchanged_by_default():
    assert search_tool._cache_key("site:gov.in x", 0, 10) == hashlib.sha1(b"site:gov.in x|0|10").hexdigest()
    assert search_tool._cache_key("q", 0, 10, "qdr:m") != search_tool._cache_key("q", 0, 10)


# Brand snowball --------------------------------------------------------------------------------


async def test_brand_pivot_is_issued_recorded_and_not_repeated_within_14_days(tmp_path, monkeypatch):
    title = "BUSTOGEL Link Resmi Situs Togel"

    def respond(query):
        if query == BUSTOGEL_QUERY:
            return [result(SPAM_B, "KLS study material", "caritogel")]
        return [result(SPAM, title, "slot gacor")]

    calls = recorder(monkeypatch, respond)
    agent = make_agent(tmp_path, answers=judge_answers((SPAM, True, 0.9, None)))

    await agent.hunt(None, null_emitter(), max_queries=8)
    assert [q for q, _ in calls].count(BUSTOGEL_QUERY) == 1
    assert "bustogel" in read_frontier(tmp_path)["brands_done"]

    calls.clear()
    await agent.hunt(None, null_emitter(), max_queries=8)
    assert BUSTOGEL_QUERY not in [q for q, _ in calls]  # searched within 14 days: skipped

    old = (datetime.now(UTC) - timedelta(days=20)).isoformat()
    saved = read_frontier(tmp_path)
    saved["brands_done"]["bustogel"] = old
    write_frontier(tmp_path, saved)
    calls.clear()
    await agent.hunt(None, null_emitter(), max_queries=8)
    assert BUSTOGEL_QUERY in [q for q, _ in calls]  # older than 14 days: searched again


# Novelty ---------------------------------------------------------------------------------------


async def test_new_site_flag_true_first_run_false_second(tmp_path, monkeypatch):
    recorder(monkeypatch, lambda q: [result(SPAM, "Slot gacor", "togel")])
    agent = make_agent(tmp_path, answers=judge_answers((SPAM, True, 0.9, None)))
    seeds = ["site:gov.in slot gacor"]

    first = await agent.hunt(seeds, null_emitter(), max_queries=3)
    second = await agent.hunt(seeds, null_emitter(), max_queries=3)

    assert [f.data["new_site"] for f in first] == [True]
    assert [f.data["new_site"] for f in second] == [False]
    assert "sujogportal.odisha.gov.in" in read_frontier(tmp_path)["known_hosts"]


async def test_new_sites_sort_before_known_ones(tmp_path, monkeypatch):
    write_frontier(tmp_path, {"known_hosts": ["sujogportal.odisha.gov.in"]})
    recorder(monkeypatch, lambda q: [result(SPAM, "Slot gacor", "togel"), result(SPAM_B, "Slot gacor", "togel")])
    agent = make_agent(tmp_path, answers=judge_answers((SPAM, True, 0.95, None), (SPAM_B, True, 0.5, None)))

    findings = await agent.hunt(["site:gov.in slot gacor"], null_emitter(), max_queries=3)

    assert [f.url for f in findings] == [SPAM_B, SPAM]  # the new site outranks the higher severity
    assert [f.data["new_site"] for f in findings] == [True, False]


async def test_clean_sites_google_keeps_returning_still_move_the_query_deeper(tmp_path, monkeypatch):
    """A query whose results are clean official sites seen before must not stay on page 0 forever."""
    clean = "https://admissions.example.ac.in/notice"
    write_frontier(tmp_path, {"cursor": 0, "pages": {}, "known_hosts": [], "seen_hosts": ["admissions.example.ac.in"]})
    recorder(monkeypatch, lambda q: [result(clean, "Admission notice", "last date")])
    await make_agent(tmp_path, answers=judge_answers((clean, False, 0.1, None))).hunt(None, null_emitter(), max_queries=3)
    saved = read_frontier(tmp_path)
    assert saved["pages"][GRID[0]] == 1
    assert saved["seen_hosts"] == ["admissions.example.ac.in"]


async def test_first_sight_of_a_host_is_remembered_and_keeps_the_page(tmp_path, monkeypatch):
    clean = "https://admissions.example.ac.in/notice"
    recorder(monkeypatch, lambda q: [result(clean, "Admission notice", "last date")])
    await make_agent(tmp_path, answers=judge_answers((clean, False, 0.1, None))).hunt(None, null_emitter(), max_queries=3)
    saved = read_frontier(tmp_path)
    assert GRID[0] not in saved["pages"] and saved["seen_hosts"] == ["admissions.example.ac.in"]
