"""Shared fakes for the API tests. Everything here is offline: fake agents are injected through the real
Registry, FakeLLM replaces the model gateway, and MemoryStore replaces Postgres."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

import pytest

from agents.core import AgentContext, FakeLLM, Finding, Verdict
from agents.core.settings import Settings
from apps.api.kavach_api.registry import Registry
from apps.api.kavach_api.store import MemoryStore

DELAY = 0.15  # seconds each fake checker "works" for; long enough to see overlap
BAD_KINDS = ("cloaking", "injected_spam", "redirect_hijack")


@pytest.fixture(autouse=True)
def _never_read_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings() reads .env by default. Tests must not touch it, even through FakeLLM()."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        database_url="",
        telegram_bot_token="",
        telegram_chat_id="",
        agent_time_limit_s=20,
        api_cors_origins="http://localhost:3000",
    )


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@dataclass
class Fakes:
    """Records what the fake agents did, so tests can assert on order, overlap and payloads."""

    timeline: list[tuple[str, str, float, str]] = field(default_factory=list)  # (agent, edge, t, target)
    payloads: list[dict[str, Any]] = field(default_factory=list)
    hunt_args: list[tuple[list[str], int]] = field(default_factory=list)
    notifications: list[tuple[dict[str, Any], dict[str, Any]]] = field(default_factory=list)

    def window(self, agent: str) -> list[tuple[float, float, str]]:
        """(start, end, target) for each run of `agent`, in order."""
        out: list[tuple[float, float, str]] = []
        open_runs: dict[str, tuple[float, str]] = {}
        for name, edge, t, target in self.timeline:
            if name != agent:
                continue
            if edge == "start":
                open_runs[target] = (t, target)
            elif target in open_runs:
                start, _ = open_runs.pop(target)
                out.append((start, t, target))
        return out


def red_findings(target: str) -> list[Finding]:
    return [
        Finding(
            agent="chameleon",
            kind="cloaking",
            severity=90,
            summary="Googlebot sees casino links that visitors do not",
            url=target,
            evidence=["https://example.invalid/start -> https://spam.example/"],
            data={"redirect_chain": [{"url": target}, {"url": "https://spam.example/"}]},
        )
    ]


def clean_findings(target: str) -> list[Finding]:
    return [Finding(agent="chameleon", kind="clean", severity=0, summary="Nothing found", url=target)]


def build_registry(
    fakes: Fakes,
    *,
    mode: str = "red",
    crash: tuple[str, ...] = (),
    omit: tuple[str, ...] = (),
) -> Registry:
    """A Registry whose agents are fakes. `omit` names get a broken import path (a missing module).
    `crash` names raise inside scan(). mode 'red' makes the chameleon see cloaking; 'green' finds nothing."""

    def checker_findings(name: str, target: str) -> list[Finding]:
        if mode == "green":
            return clean_findings(target)
        if name == "chameleon":
            return red_findings(target)
        if name == "librarian":
            return [Finding(agent="librarian", kind="indexed_spam", severity=60,
                            summary="Spam pages appear in search for this domain", url=target)]
        return []

    def make_checker(name: str):
        class Checker:
            def __init__(self, ctx: Any) -> None:
                self.ctx = ctx

            async def scan(self, target: str, emit: Any) -> list[Finding]:
                fakes.timeline.append((name, "start", time.monotonic(), target))
                await emit.step(f"{name} looking at {target}")
                await asyncio.sleep(DELAY)
                fakes.timeline.append((name, "end", time.monotonic(), target))
                if name in crash:
                    raise RuntimeError("simulated crash")
                return checker_findings(name, target)

        Checker.name = name
        return Checker

    class Hunter:
        name = "hunter"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def hunt(self, seeds: list[str], emit: Any, max_queries: int) -> list[Finding]:
            fakes.hunt_args.append((list(seeds), max_queries))
            await emit.step("searching")
            return [
                Finding(agent="hunter", kind="suspect_url", severity=sev, url=url,
                        summary=f"suspect {url}", data={"source": "test"})
                for url, sev in [
                    ("https://spam.com/", 99),
                    ("https://a.gov.in/x", 90),
                    ("https://b.nic.in/", 80),
                    ("https://c.ac.in/", 70),
                    ("https://d.gov.in/", 60),
                ]
            ]

    class Translator:
        name = "translator"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def scan(self, target: str, emit: Any) -> list[Finding]:
            fakes.timeline.append(("translator", "start", time.monotonic(), target))
            payload = json.loads(target)  # the orchestrator sends JSON, per the contract
            fakes.payloads.append(payload)
            bad = [f for f in payload["findings"] if f["kind"] in BAD_KINDS and f["severity"] >= 70]
            only_retries = all(f["kind"] == "retry_later" for f in payload["findings"])
            level = "red" if bad else ("unknown" if only_retries or not payload["findings"] else "green")
            verdict = Verdict(
                target=payload["target"],
                risk_score=max((f["severity"] for f in bad), default=0),
                level=level,
                headline=f"{level}: test headline",
                findings=[],
            )
            await emit.emit("report_chunk", "report", text="Report text.")
            return [Finding(agent="translator", kind="report", severity=0, summary="Report ready",
                            data={"en": "Report text.", "te": "", "verdict": verdict})]

    class TwinHunter:
        name = "twin_hunter"

        def __init__(self, ctx: Any) -> None:
            self.ctx = ctx

        async def scan(self, target: str, emit: Any) -> list[Finding]:
            return [Finding(agent="twin_hunter", kind="lookalike_domain", severity=50,
                            summary="Lookalike domain", url=f"https://{target}")]

    classes: dict[str, type] = {
        "chameleon": make_checker("chameleon"),
        "librarian": make_checker("librarian"),
        "locksmith": make_checker("locksmith"),
        "hunter": Hunter,
        "translator": Translator,
        "twin_hunter": TwinHunter,
    }
    paths = {name: f"kavach_missing_module_{name}:Nope" for name in omit}
    overrides = {name: cls for name, cls in classes.items() if name not in omit}
    return Registry(paths=paths, overrides=overrides)


@pytest.fixture
def fakes() -> Fakes:
    return Fakes()


@pytest.fixture
def ctx(settings: Settings, llm: FakeLLM) -> AgentContext:
    return AgentContext(settings=settings, llm=llm, extra={})
