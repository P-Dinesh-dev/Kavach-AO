"""Agent contract and shared context."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from .events import Emitter
from .finding import Finding
from .llm import LLM
from .settings import Settings, get_settings

if TYPE_CHECKING:  # avoid importing playwright at import time
    from tools.browser import BrowserPool


class StepLimitExceeded(RuntimeError):
    pass


@runtime_checkable
class Agent(Protocol):
    name: str

    async def scan(self, target: str, emit: Emitter) -> list[Finding]: ...


def quick_scan(ctx: AgentContext | None) -> bool:
    """True when this run is a Quick scan (2-minute budgets). Deep scans, the default, keep every check."""
    return bool(ctx is not None and ctx.extra.get("scan_mode") == "quick")


def scan_budget(ctx: AgentContext | None, deep: Any, quick: Any) -> Any:
    """The deep (full-quality) value, or the quick one in a Quick scan."""
    return quick if quick_scan(ctx) else deep


@dataclass
class AgentContext:
    """Everything an agent may use. Built once by the orchestrator and shared."""

    settings: Settings = field(default_factory=get_settings)
    llm: LLM | None = None
    browser: BrowserPool | None = None  # None -> agents must degrade gracefully (HTTP-only)
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.llm is None:
            self.llm = LLM(self.settings)


class BaseAgent:
    """Optional helper base class. Enforces the step budget; the orchestrator enforces the time limit.

    Subclasses implement `run(target, emit)`; callers use `scan()`.
    """

    name: str = "base"
    max_steps: int | None = None

    def __init__(self, ctx: AgentContext | None = None):
        self.ctx = ctx or AgentContext()
        self._steps = 0
        self._started = 0.0

    @property
    def llm(self) -> LLM:
        assert self.ctx.llm is not None
        return self.ctx.llm

    @property
    def settings(self) -> Settings:
        return self.ctx.settings

    async def step(self, emit: Emitter, message: str, **data: Any) -> None:
        """Record one step. Raises StepLimitExceeded when the budget is spent."""
        self._steps += 1
        limit = self.max_steps or self.settings.agent_max_steps
        if self._steps > limit:
            raise StepLimitExceeded(f"{self.name} exceeded {limit} steps")
        await emit.step(message, n=self._steps, **data)

    async def scan(self, target: str, emit: Emitter) -> list[Finding]:
        self._steps = 0
        self._started = time.monotonic()
        return await self.run(target, emit)

    async def run(self, target: str, emit: Emitter) -> list[Finding]:  # pragma: no cover
        raise NotImplementedError


async def run_with_limits(agent: Agent, target: str, emit: Emitter, time_limit_s: float) -> list[Finding]:
    """Run one agent with a hard time limit. Never raises: failures become findings + error events."""
    await emit.status("running")
    try:
        findings = await asyncio.wait_for(agent.scan(target, emit), timeout=time_limit_s)
        for f in findings:
            await emit.finding(f)
        await emit.status("done", f"{len(findings)} finding(s)")
        return findings
    except TimeoutError:
        await emit.error(f"time limit {time_limit_s:.0f}s reached")
        await emit.status("failed", "timed out")
        return [Finding(agent=agent.name, kind="retry_later", severity=0,
                        summary=f"{agent.name} ran out of time; retry later.", url=target)]
    except StepLimitExceeded as e:
        await emit.error(str(e))
        await emit.status("failed", "step limit")
        return [Finding(agent=agent.name, kind="retry_later", severity=0, summary=str(e), url=target)]
    except Exception as e:  # noqa: BLE001 - agent bugs must not kill the scan
        await emit.error(f"{type(e).__name__}: {e}")
        await emit.status("failed", type(e).__name__)
        return [Finding(agent=agent.name, kind="retry_later", severity=0,
                        summary=f"{agent.name} failed ({type(e).__name__}); retry later.", url=target)]
