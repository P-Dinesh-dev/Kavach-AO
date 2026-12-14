"""Live event stream. Every agent step goes through an Emitter, which fans out to the
WebSocket, the replay recorder and the database. The dashboard renders only these events."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from .finding import Finding

EventType = Literal[
    "status",  # agent lifecycle: data.state in {"queued","running","done","failed","skipped"}
    "step",  # a human-readable step: "Opening the page as Googlebot"
    "tool_call",  # data: {tool, args}
    "tool_result",  # data: {tool, ok, summary}
    "llm_call",  # data: {model, purpose, tokens_in, tokens_out}
    "pii_redacted",  # data: {counts}: personal details masked before a model call (types and counts only)
    "finding",  # data: Finding.model_dump()
    "screenshot",  # data: {path, label, profile}
    "cursor",  # data: {x, y}  (in browser viewport px)
    "click",  # data: {x, y, selector}
    "type",  # data: {text, selector}
    "navigate",  # data: {url}
    "desktop",  # data: {desktop_id, novnc_url}: which live desktop this agent uses
    "report_chunk",  # data: {text}  Translator streaming text
    "verdict",  # data: Verdict.model_dump()
    "error",  # data: {error}
    "log",
]


class Event(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    scan_id: str
    agent: str  # "chameleon", or "orchestrator"
    type: EventType
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))


Sink = Callable[[Event], Awaitable[None]]


class Emitter:
    """Bound to one scan and one agent. Agents call the helpers; sinks receive Events.

    A failing sink never breaks the agent: errors are swallowed per sink.
    """

    def __init__(self, scan_id: str, agent: str, sinks: list[Sink] | None = None):
        self.scan_id = scan_id
        self.agent = agent
        self._sinks: list[Sink] = list(sinks or [])

    def child(self, agent: str) -> Emitter:
        return Emitter(self.scan_id, agent, self._sinks)

    def add_sink(self, sink: Sink) -> None:
        self._sinks.append(sink)

    async def emit(self, type: EventType, message: str = "", **data: Any) -> Event:
        ev = Event(scan_id=self.scan_id, agent=self.agent, type=type, message=message, data=data)
        if self._sinks:
            results = await asyncio.gather(*(s(ev) for s in self._sinks), return_exceptions=True)
            for r in results:
                if isinstance(r, Exception):  # pragma: no cover - logged only
                    import logging

                    logging.getLogger("kavach.events").warning("sink failed: %r", r)
        return ev

    # Convenience helpers -------------------------------------------------
    async def step(self, message: str, **data: Any) -> Event:
        return await self.emit("step", message, **data)

    async def status(self, state: str, message: str = "") -> Event:
        return await self.emit("status", message or state, state=state)

    async def tool_call(self, tool: str, **args: Any) -> Event:
        return await self.emit("tool_call", f"{tool}()", tool=tool, args=args)

    async def tool_result(self, tool: str, ok: bool, summary: str = "") -> Event:
        return await self.emit("tool_result", summary or tool, tool=tool, ok=ok, summary=summary)

    async def finding(self, f: Finding) -> Event:
        return await self.emit("finding", f.summary, **f.model_dump(mode="json"))

    async def screenshot(self, path: str, label: str, profile: str | None = None) -> Event:
        return await self.emit("screenshot", label, path=path, label=label, profile=profile)

    async def error(self, error: str) -> Event:
        return await self.emit("error", error, error=error)


class MemorySink:
    """Collects events in memory. Used by tests and the CLI."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    async def __call__(self, ev: Event) -> None:
        self.events.append(ev)


def null_emitter(agent: str = "test", scan_id: str = "test") -> Emitter:
    return Emitter(scan_id, agent, [])
