"""Scan, hunt and twins graphs, plus target normalisation and the watchlist re-check. Offline."""

from __future__ import annotations

import dataclasses

import pytest

from agents.core import AgentContext
from apps.api.kavach_api import alerts
from apps.api.kavach_api.orchestrator import (
    create_scan_row,
    normalize_target,
    run_hunt,
    run_scan,
    run_twins,
)
from apps.api.kavach_api.scheduler import recheck_watchlist
from apps.api.kavach_api.store import MemoryStore

from .conftest import build_registry


@pytest.mark.parametrize(
    ("raw", "url", "domain"),
    [
        ("site.gov.in", "https://site.gov.in/", "site.gov.in"),
        ("  SITE.gov.in  ", "https://site.gov.in/", "site.gov.in"),
        ("https://site.gov.in/page?x=1", "https://site.gov.in/page?x=1", "site.gov.in"),
        ("http://site.gov.in", "http://site.gov.in", "site.gov.in"),
        ("site.gov.in/news", "https://site.gov.in/news", "site.gov.in"),
    ],
)
def test_normalize_target_accepts_urls_and_domains(raw: str, url: str, domain: str) -> None:
    assert normalize_target(raw) == (url, domain)


@pytest.mark.parametrize("raw", ["", "localhost", "127.0.0.1", "ftp://site.gov.in", "not a domain", "a..b.in"])
def test_normalize_target_rejects_bad_input(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_target(raw)


async def test_scan_runs_checkers_in_parallel_then_translator(store, ctx, fakes) -> None:
    registry = build_registry(fakes, mode="red")
    sid = await run_scan("https://site.gov.in/page", store=store, sinks=[], ctx=ctx, registry=registry)

    chameleon = fakes.window("chameleon")
    librarian = fakes.window("librarian")
    locksmith = fakes.window("locksmith")
    assert chameleon and librarian and locksmith
    # Overlapping: every checker starts before any of them finishes.
    latest_start = max(w[0] for w in (*chameleon, *librarian, *locksmith))
    earliest_end = min(w[1] for w in (*chameleon, *librarian, *locksmith))
    assert latest_start < earliest_end

    # The translator starts only after all three checkers have finished.
    translator_start = next(t for name, edge, t, _ in fakes.timeline if name == "translator" and edge == "start")
    assert translator_start >= max(w[1] for w in (*chameleon, *librarian, *locksmith))

    scan = await store.get_scan(sid)
    assert scan["status"] == "done"
    assert scan["level"] == "red"
    assert fakes.payloads[0]["target"] == "site.gov.in"
    assert {f["kind"] for f in fakes.payloads[0]["findings"]} >= {"cloaking", "indexed_spam"}


async def test_crashing_checker_yields_retry_later_and_scan_still_finishes(store, ctx, fakes) -> None:
    registry = build_registry(fakes, mode="red", crash=("librarian",))
    sid = await run_scan("site.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)

    findings = await store.get_findings(sid)
    librarian = [f for f in findings if f["agent"] == "librarian"]
    assert [f["kind"] for f in librarian] == ["retry_later"]
    assert (await store.get_scan(sid))["status"] == "done"
    assert (await store.get_scan(sid))["level"] == "red"  # the other agents still count


async def test_missing_agent_module_is_retry_later_not_a_crash(store, ctx, fakes) -> None:
    registry = build_registry(fakes, mode="red", omit=("chameleon",))
    sid = await run_scan("site.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)

    findings = await store.get_findings(sid)
    chameleon = [f for f in findings if f["agent"] == "chameleon"]
    assert [f["kind"] for f in chameleon] == ["retry_later"]
    assert "not available" in chameleon[0]["summary"]
    assert (await store.get_scan(sid))["status"] == "done"


async def test_red_verdict_upserts_watchlist_and_alerts_only_once(store, ctx, fakes, monkeypatch) -> None:
    sent: list[tuple[dict, dict]] = []

    async def fake_notify(verdict, scan, *, settings=None):
        sent.append((verdict, scan))
        return True

    monkeypatch.setattr(alerts, "notify", fake_notify)
    registry = build_registry(fakes, mode="red")

    await run_scan("site.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)
    watch = await store.get_watch("site.gov.in")
    assert watch is not None and watch["still_compromised"] is True
    assert len(sent) == 1
    assert sent[0][1]["domain"] == "site.gov.in"

    await run_scan("site.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)
    assert len(sent) == 1  # still compromised: no repeat alert


async def test_hunt_confirms_top_three_official_suspects_one_at_a_time(store, ctx, fakes) -> None:
    ctx = dataclasses.replace(ctx, settings=ctx.settings.model_copy(update={"hunt_confirm_limit": 3}))
    registry = build_registry(fakes, mode="red")
    sid = await run_hunt(["satta gov.in"], store=store, sinks=[], ctx=ctx, max_queries=5, registry=registry)

    assert fakes.hunt_args == [(["satta gov.in"], 5)]
    confirmed = [target for _, _, target in fakes.window("chameleon")]
    assert confirmed == ["https://a.gov.in/x", "https://b.nic.in/", "https://c.ac.in/"]
    windows = fakes.window("chameleon")
    for (_, end, _), (start, _, _) in zip(windows, windows[1:], strict=False):
        assert end <= start  # sequential, not parallel: saves RAM on the browser host

    scan = await store.get_scan(sid)
    assert scan["kind"] == "hunt"
    assert scan["status"] == "done"
    assert scan["headline"].startswith("Hunt: 5 suspect(s) found, 3 site(s) confirmed")


async def test_hunt_confirms_new_sites_first_and_queues_full_scans_for_them(store, ctx, fakes) -> None:
    fakes.new_sites = {"d.gov.in", "spam.com"}
    queued: list[list[str]] = []

    async def follow_up(hosts: list[str]) -> None:
        queued.append(hosts)

    registry = build_registry(fakes, mode="red")
    await run_hunt(["x"], store=store, sinks=[], ctx=ctx, max_queries=5, registry=registry, follow_up=follow_up)

    confirmed = [target for _, _, target in fakes.window("chameleon")]
    assert confirmed[0] == "https://d.gov.in/"  # new site first, despite the lowest severity
    # The full scan starts from the page Chameleon confirmed; spam.com is new but not official, so
    # it is never confirmed or scanned.
    assert queued == [["https://d.gov.in/"]]


async def test_hunt_without_new_sites_queues_nothing(store, ctx, fakes) -> None:
    queued: list[list[str]] = []

    async def follow_up(hosts: list[str]) -> None:
        queued.append(hosts)

    registry = build_registry(fakes, mode="red")
    await run_hunt(["x"], store=store, sinks=[], ctx=ctx, max_queries=5, registry=registry, follow_up=follow_up)
    assert queued == []


async def test_twins_runs_when_available(store, ctx, fakes) -> None:
    registry = build_registry(fakes, mode="red")
    sid = await run_twins("example.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)
    findings = await store.get_findings(sid)
    assert [f["kind"] for f in findings] == ["lookalike_domain"]
    assert (await store.get_scan(sid))["kind"] == "twins"


async def test_twins_is_skipped_when_agent_missing(store, ctx, fakes) -> None:
    registry = build_registry(fakes, mode="red", omit=("twin_hunter",))
    sid = await run_twins("example.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)
    assert await store.get_findings(sid) == []
    assert (await store.get_scan(sid))["status"] == "done"


async def test_scan_with_no_browser_still_runs_http_only(store, fakes, settings, llm) -> None:
    registry = build_registry(fakes, mode="green")
    ctx = AgentContext(settings=settings, llm=llm, extra={"browser_pool": None})
    sid = await run_scan("site.gov.in", store=store, sinks=[store.add_event], ctx=ctx, registry=registry)
    events = await store.get_events(sid)
    assert any("HTTP-only" in e["message"] for e in events)
    assert (await store.get_scan(sid))["level"] == "green"


async def test_recheck_clears_a_site_that_is_now_green(store: MemoryStore, ctx, fakes, monkeypatch) -> None:
    cleared: list[dict] = []

    async def fake_notify(verdict, scan, *, settings=None):
        cleared.append(dict(verdict))
        return True

    monkeypatch.setattr(alerts, "notify", fake_notify)
    await store.upsert_watchlist("old.gov.in", still_compromised=True)
    registry = build_registry(fakes, mode="green")

    checked = await recheck_watchlist(store, 0, ctx=ctx, registry=registry, iterations=1, sleep=_no_sleep)

    assert checked == 1
    assert (await store.get_watch("old.gov.in"))["still_compromised"] is False
    assert len(cleared) == 1
    assert "no longer flagged" in cleared[0]["headline"]


async def test_recheck_keeps_inconclusive_sites_unchanged(store: MemoryStore, ctx, fakes, monkeypatch) -> None:
    async def fake_notify(verdict, scan, *, settings=None):  # pragma: no cover - must not be called
        raise AssertionError("no alert expected for an inconclusive re-check")

    monkeypatch.setattr(alerts, "notify", fake_notify)
    await store.upsert_watchlist("old.gov.in", still_compromised=True)
    registry = build_registry(fakes, mode="green", omit=("chameleon", "librarian", "locksmith"))

    await recheck_watchlist(store, 0, ctx=ctx, registry=registry, iterations=1, sleep=_no_sleep)
    assert (await store.get_watch("old.gov.in"))["still_compromised"] is True


async def test_create_scan_row_registers_domain_and_suffix(store: MemoryStore) -> None:
    sid = await create_scan_row(store, target="x.gov.in", domain="x.gov.in", kind="scan")
    assert (await store.get_scan(sid))["status"] == "running"
    assert store._domains["x.gov.in"]["suffix"] == "gov.in"


async def _no_sleep(_seconds: float) -> None:
    return None


async def test_red_verdict_on_non_official_host_skips_watchlist(store, ctx, fakes, monkeypatch) -> None:
    async def fake_notify(verdict, scan, *, settings=None):
        raise AssertionError("no alert for non-official hosts")

    monkeypatch.setattr(alerts, "notify", fake_notify)
    await run_scan("example.com", store=store, sinks=[], ctx=ctx, registry=build_registry(fakes, mode="red"))
    assert await store.get_watch("example.com") is None
