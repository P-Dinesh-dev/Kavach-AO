"""Round 13 orchestrator: victim_sim in scans, the clean re-check, the hunt confirm limit, and sweeps. Offline."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime
from typing import Any

import pytest

from agents.core import Finding, Verdict
from agents.core.settings import Settings
from apps.api.kavach_api import alerts
from apps.api.kavach_api.orchestrator import run_hunt, run_scan, run_sweep
from apps.api.kavach_api.registry import DEFAULT_PATHS, Registry

from .conftest import build_registry


class _Extra(Registry):
    """A registry that serves `extra` fakes first and falls back to the conftest fakes."""

    def __init__(self, base: Registry, extra: dict[str, type]) -> None:
        super().__init__()
        self._base = base
        self._extra = extra

    def get(self, name: str) -> type | None:
        if name in self._extra:
            return self._extra[name]
        return self._base.get(name)


def _victim_class(calls: list[str]) -> type:
    class VictimSim:
        name = "victim_sim"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def scan(self, target: str, emit: Any) -> list[Finding]:
            calls.append(target)
            return [Finding(agent="victim_sim", kind="victim_redirect", severity=40,
                            summary="Phone visitors are sent to a casino page", url=target)]

    return VictimSim


def _translator_class(level: str, payloads: list[dict[str, Any]]) -> type:
    """A translator fake that returns the given verdict level for every scan."""

    class Translator:
        name = "translator"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def scan(self, target: str, emit: Any) -> list[Finding]:
            payload = json.loads(target)
            payloads.append(payload)
            verdict = Verdict(target=payload["target"], risk_score=0, level=level,
                              headline=f"{level}: test headline", findings=[])
            return [Finding(agent="translator", kind="report", severity=0, summary="Report ready",
                            data={"verdict": verdict})]

    return Translator


def _hunter_class(count: int) -> type:
    """A Hunter fake that reports `count` distinct official suspects, all already known sites."""

    class Hunter:
        name = "hunter"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def hunt(self, seeds: list[str], emit: Any, max_queries: int) -> list[Finding]:
            return [
                Finding(agent="hunter", kind="suspect_url", severity=100 - i, url=f"https://s{i}.gov.in/",
                        summary=f"suspect s{i}", data={"source": "test", "new_site": False})
                for i in range(count)
            ]

    return Hunter


def _sweeper_class(calls: list[tuple[list[str], int]]) -> type:
    class Sweeper:
        name = "sweeper"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def sweep(self, domains: list[str], emit: Any, limit: int) -> list[Finding]:
            calls.append((list(domains), limit))
            await emit.step("sweeping sitemaps")
            return [
                Finding(agent="sweeper", kind="suspect_url", severity=60, url="https://d.gov.in/page",
                        summary="suspect page", data={"source": "sitemap", "new_site": True,
                                                      "host": "d.gov.in", "reason": "test"}),
                Finding(agent="sweeper", kind="suspect_url", severity=90, url="https://a.gov.in/x",
                        summary="suspect page", data={"source": "sitemap", "new_site": False,
                                                      "host": "a.gov.in", "reason": "test"}),
                Finding(agent="sweeper", kind="suspect_url", severity=99, url="https://spam.com/",
                        summary="suspect page", data={"source": "sitemap", "new_site": True,
                                                      "host": "spam.com", "reason": "test"}),
            ]

    return Sweeper


def _no_alerts(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_notify(verdict, scan, *, settings=None):
        return True

    monkeypatch.setattr(alerts, "notify", fake_notify)


# --- settings and registry ---------------------------------------------------------------------


def test_hunt_confirm_limit_defaults_to_six_and_reads_its_env_name(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings(_env_file=None).hunt_confirm_limit == 6
    monkeypatch.setenv("KAVACH_HUNT_CONFIRM_LIMIT", "4")
    assert Settings(_env_file=None).hunt_confirm_limit == 4


def test_registry_lists_victim_sim_and_sweeper() -> None:
    assert DEFAULT_PATHS["victim_sim"] == "agents.victim_sim.agent:VictimSimAgent"
    assert DEFAULT_PATHS["sweeper"] == "agents.sweeper.agent:SweeperAgent"


# --- victim_sim in scans -----------------------------------------------------------------------


async def test_victim_sim_runs_when_a_live_desktop_is_present(store, ctx, fakes) -> None:
    calls: list[str] = []
    registry = _Extra(build_registry(fakes, mode="green"), {"victim_sim": _victim_class(calls)})
    live = dataclasses.replace(ctx, browser=object())  # any non-None browser counts as a live desktop

    sid = await run_scan("site.gov.in/page", store=store, sinks=[], ctx=live, registry=registry)

    assert calls == ["https://site.gov.in/page"]
    findings = await store.get_findings(sid)
    assert "victim_sim" in {f["agent"] for f in findings}
    # The translator waits for the Victim Simulator too, and receives its finding.
    assert any(f["agent"] == "victim_sim" for f in fakes.payloads[0]["findings"])


async def test_victim_sim_is_skipped_without_a_live_desktop(store, ctx, fakes) -> None:
    calls: list[str] = []
    registry = _Extra(build_registry(fakes, mode="green"), {"victim_sim": _victim_class(calls)})

    sid = await run_scan("site.gov.in", store=store, sinks=[store.add_event], ctx=ctx, registry=registry)

    assert calls == []
    events = await store.get_events(sid)
    assert any(e["message"] == "Victim Simulator skipped: no live desktop" for e in events)
    assert "victim_sim" not in {f["agent"] for f in await store.get_findings(sid)}
    assert (await store.get_scan(sid))["status"] == "done"


# --- clean re-check ----------------------------------------------------------------------------


async def test_green_rescan_clears_the_compromised_flag_with_a_dated_note(store, ctx, fakes) -> None:
    await store.upsert_watchlist("old.gov.in", still_compromised=True)
    payloads: list[dict[str, Any]] = []
    registry = _Extra(build_registry(fakes, mode="green"),
                      {"translator": _translator_class("green", payloads)})

    sid = await run_scan("old.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)

    watch = await store.get_watch("old.gov.in")
    assert watch is not None and watch["still_compromised"] is False
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    assert watch["notes"] == f"Clean on re-check {today} (scan {sid[:8]})"


async def test_amber_rescan_keeps_the_compromised_flag(store, ctx, fakes) -> None:
    await store.upsert_watchlist("old.gov.in", still_compromised=True)
    payloads: list[dict[str, Any]] = []
    registry = _Extra(build_registry(fakes, mode="green"),
                      {"translator": _translator_class("amber", payloads)})

    await run_scan("old.gov.in", store=store, sinks=[], ctx=ctx, registry=registry)

    watch = await store.get_watch("old.gov.in")
    assert watch is not None and watch["still_compromised"] is True


# --- hunt confirm limit ------------------------------------------------------------------------


@pytest.mark.parametrize("limit", [6, 2])
async def test_hunt_confirms_as_many_distinct_suspects_as_the_setting_allows(store, ctx, fakes, limit) -> None:
    settings = ctx.settings.model_copy(update={"hunt_confirm_limit": limit})
    live_ctx = dataclasses.replace(ctx, settings=settings)
    registry = _Extra(build_registry(fakes, mode="green"), {"hunter": _hunter_class(7)})

    sid = await run_hunt(["x"], store=store, sinks=[], ctx=live_ctx, max_queries=5, registry=registry)

    confirmed = [target for _, _, target in fakes.window("chameleon")]
    assert confirmed == [f"https://s{i}.gov.in/" for i in range(limit)]
    assert (await store.get_scan(sid))["headline"] == (
        "Hunt: 7 suspect(s) found, 0 site(s) confirmed as compromised"
    )


# --- sweeps ------------------------------------------------------------------------------------


async def test_sweep_runs_end_to_end_with_summary_watchlist_and_follow_up(store, ctx, fakes, monkeypatch) -> None:
    _no_alerts(monkeypatch)
    sweeps: list[tuple[list[str], int]] = []
    queued: list[list[str]] = []

    async def follow_up(hosts: list[str]) -> None:
        queued.append(hosts)

    registry = _Extra(build_registry(fakes, mode="red"), {"sweeper": _sweeper_class(sweeps)})

    sid = await run_sweep(
        ["a.gov.in", "d.gov.in"], store=store, sinks=[], ctx=ctx, limit=12,
        registry=registry, follow_up=follow_up,
    )

    assert sweeps == [(["a.gov.in", "d.gov.in"], 12)]
    scan = await store.get_scan(sid)
    assert scan["kind"] == "sweep"
    assert scan["status"] == "done"
    assert scan["headline"] == "Sweep: 3 suspect(s) found, 2 site(s) confirmed as compromised"
    # Confirmed official hosts go on the watchlist; the non-official spam host does not.
    assert (await store.get_watch("d.gov.in"))["still_compromised"] is True
    assert (await store.get_watch("a.gov.in"))["still_compromised"] is True
    assert await store.get_watch("spam.com") is None
    # New confirmed hosts get a full scan queued, starting from the page Chameleon confirmed;
    # the new-but-not-official host is never confirmed.
    assert queued == [["https://d.gov.in/page"]]
    # The new site was confirmed first, despite its lower severity.
    assert [t for _, _, t in fakes.window("chameleon")] == ["https://d.gov.in/page", "https://a.gov.in/x"]


async def test_sweep_without_a_sweeper_module_is_retry_later(store, ctx, fakes) -> None:
    registry = build_registry(fakes, mode="red")  # no "sweeper" in the registry at all

    sid = await run_sweep([], store=store, sinks=[], ctx=ctx, registry=registry)

    findings = await store.get_findings(sid)
    sweeper = [f for f in findings if f["agent"] == "sweeper"]
    assert [f["kind"] for f in sweeper] == ["retry_later"]
    assert "not available" in sweeper[0]["summary"]
    scan = await store.get_scan(sid)
    assert scan["status"] == "done"
    assert scan["headline"] == "Sweep: 0 suspect(s) found, 0 site(s) confirmed as compromised"


async def test_sweep_with_no_domains_lets_the_sweeper_pick_them(store, ctx, fakes) -> None:
    sweeps: list[tuple[list[str], int]] = []
    registry = _Extra(build_registry(fakes, mode="green"), {"sweeper": _sweeper_class(sweeps)})

    sid = await run_sweep([], store=store, sinks=[], ctx=ctx, registry=registry)

    assert sweeps == [([], 40)]
    assert (await store.get_scan(sid))["target"] == "sweep: known official domains"
