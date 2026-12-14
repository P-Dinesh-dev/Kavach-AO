"""Long-term memory hooks in the orchestrator. Offline: fake agents from conftest, a recording memory in ctx.extra."""

from __future__ import annotations

from typing import Any

import pytest

from agents.core.context import scan_id_now
from agents.core.memory import NullMemory
from apps.api.kavach_api import orchestrator as orch
from apps.api.kavach_api.registry import Registry
from tests.api.conftest import build_registry

TARGET = "https://sujog.gov.in/"


class RecordingMemory:
    def __init__(self) -> None:
        self.remembered: list[dict[str, Any]] = []

    async def remember(self, kind: str, subject: str, content: str, *, agent: str,
                       data: dict[str, Any] | None = None) -> None:
        self.remembered.append({"kind": kind, "subject": subject, "content": content, "agent": agent,
                                "data": data or {}})


class RaisingMemory(RecordingMemory):
    async def remember(self, kind: str, subject: str, content: str, *, agent: str,
                       data: dict[str, Any] | None = None) -> None:
        raise RuntimeError("database is down")


class OverrideRegistry:
    """Serves `extra` agent classes first, then the base registry."""

    def __init__(self, base: Registry, extra: dict[str, type]) -> None:
        self._base = base
        self._extra = extra

    def get(self, name: str) -> type | None:
        return self._extra.get(name) or self._base.get(name)


@pytest.fixture(autouse=True)
def _no_alerts(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_notify(verdict: Any, scan: Any, *, settings: Any = None) -> bool:
        return False

    monkeypatch.setattr("apps.api.kavach_api.alerts.notify", fake_notify)


async def test_confirmed_findings_and_the_site_history_are_remembered(store, ctx, fakes) -> None:
    memory = RecordingMemory()
    ctx.extra["memory"] = memory

    sid = await orch.run_scan(TARGET, store=store, sinks=[], ctx=ctx,
                              registry=build_registry(fakes, mode="red"))

    spam = [m for m in memory.remembered if m["kind"] == "spam_page"]
    assert len(spam) == 1
    assert spam[0]["subject"] == "sujog.gov.in"
    assert spam[0]["agent"] == "chameleon"
    assert "casino" in spam[0]["content"]
    assert spam[0]["data"]["scan_id"] == sid
    assert spam[0]["data"]["url"] == TARGET
    assert spam[0]["data"]["kind"] == "cloaking"

    history = [m for m in memory.remembered if m["kind"] == "site_history"]
    assert len(history) == 1
    assert history[0]["subject"] == "sujog.gov.in"
    assert "verdict red" in history[0]["content"]
    assert history[0]["data"]["level"] == "red"


async def test_green_scan_remembers_history_but_no_spam_page(store, ctx, fakes) -> None:
    memory = RecordingMemory()
    ctx.extra["memory"] = memory

    await orch.run_scan(TARGET, store=store, sinks=[], ctx=ctx, registry=build_registry(fakes, mode="green"))

    assert [m["kind"] for m in memory.remembered] == ["site_history"]
    assert "verdict green" in memory.remembered[0]["content"]


async def test_a_memory_that_raises_never_fails_the_scan(store, ctx, fakes) -> None:
    ctx.extra["memory"] = RaisingMemory()

    sid = await orch.run_scan(TARGET, store=store, sinks=[], ctx=ctx,
                              registry=build_registry(fakes, mode="red"))

    scan = await store.get_scan(sid)
    assert scan["status"] == "done"
    assert scan["level"] == "red"


async def test_hunt_remembers_the_confirmed_suspects(store, ctx, fakes) -> None:
    memory = RecordingMemory()
    ctx.extra["memory"] = memory

    await orch.run_hunt(["gambling"], store=store, sinks=[], ctx=ctx, registry=build_registry(fakes, mode="red"))

    subjects = {m["subject"] for m in memory.remembered if m["kind"] == "spam_page"}
    assert "a.gov.in" in subjects


async def test_agents_see_the_scan_id_through_scan_scope(store, ctx, fakes) -> None:
    seen: list[str | None] = []

    class ScanIdProbe:
        name = "chameleon"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def scan(self, target: str, emit: Any) -> list[Any]:
            seen.append(scan_id_now())
            return []

    registry = OverrideRegistry(build_registry(fakes, mode="green"), {"chameleon": ScanIdProbe})
    sid = await orch.run_scan(TARGET, store=store, sinks=[], ctx=ctx, registry=registry)  # type: ignore[arg-type]

    assert seen == [sid]
    assert scan_id_now() is None  # the scope ends with the run


async def test_get_memory_opens_once_and_never_raises(ctx, monkeypatch) -> None:
    ctx.extra.pop("memory", None)
    first = await orch.get_memory(ctx)
    second = await orch.get_memory(ctx)
    assert first is second
    assert ctx.extra["memory"] is first

    def broken(settings, llm):  # noqa: ANN001
        raise RuntimeError("cannot open")

    ctx.extra.pop("memory", None)
    monkeypatch.setattr(orch, "open_memory", broken)
    fallback = await orch.get_memory(ctx)
    assert isinstance(fallback, NullMemory)


def test_spam_memory_text_is_a_short_plain_summary() -> None:
    from agents.core import Finding

    finding = Finding(
        agent="chameleon",
        kind="cloaking",
        severity=90,
        summary="Googlebot sees casino links",
        url=TARGET,
        data={"profiles": {
            "googlebot": {"title": "Best casino bonus", "spam_terms": ["casino", "rummy"],
                          "final_url": "https://spam.example/x"},
            "desktop": {"title": "Portal", "spam_terms": [], "final_url": TARGET},
        }},
    )
    text = orch._spam_memory_text(finding, "sujog.gov.in")
    assert text == ("Googlebot sees casino links. Googlebot title: Best casino bonus. "
                    "Spam terms: casino, rummy. Redirects to spam.example")
