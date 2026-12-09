"""Event sinks. An Emitter fans every Event out to these callables; a failing sink never reaches the agent."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import deque
from pathlib import Path
from typing import TextIO

from agents.core.events import Event

from .store import Store, clean_event

log = logging.getLogger("kavach.sinks")


class Broadcaster:
    """Live fan-out to WebSocket subscribers, with an in-memory backlog per scan.

    `subscribe()` is synchronous: it returns the backlog snapshot and the subscription in one step,
    so no event can be lost or duplicated between the two.
    """

    def __init__(self, *, queue_size: int = 2000, keep_finished: int = 50) -> None:
        self._queue_size = queue_size
        self._keep_finished = keep_finished
        self._backlog: dict[str, list[Event]] = {}
        self._subs: dict[str, set[asyncio.Queue[Event]]] = {}
        self._done: set[str] = set()
        self._finished: deque[str] = deque()

    def open(self, scan_id: str) -> None:
        self._backlog.setdefault(scan_id, [])

    def known(self, scan_id: str) -> bool:
        return scan_id in self._backlog

    def is_done(self, scan_id: str) -> bool:
        return scan_id in self._done

    def subscribe(self, scan_id: str) -> tuple[asyncio.Queue[Event], list[Event], bool]:
        """Returns (queue, backlog snapshot, already_finished)."""
        backlog = list(self._backlog.get(scan_id, []))
        q: asyncio.Queue[Event] = asyncio.Queue(maxsize=self._queue_size)
        if scan_id in self._done:
            return q, backlog, True
        self._subs.setdefault(scan_id, set()).add(q)
        return q, backlog, False

    def unsubscribe(self, scan_id: str, q: asyncio.Queue[Event]) -> None:
        subs = self._subs.get(scan_id)
        if subs is None:
            return
        subs.discard(q)
        if not subs:
            self._subs.pop(scan_id, None)

    async def __call__(self, ev: Event) -> None:
        if ev.scan_id not in self._backlog:
            return  # not opened by the API (e.g. a scheduler re-check): nothing is live-streamed or kept
        ev = clean_event(ev)
        self._backlog[ev.scan_id].append(ev)
        for q in tuple(self._subs.get(ev.scan_id, ())):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                log.warning("a slow WebSocket subscriber missed an event")

    def finish(self, scan_id: str) -> None:
        """Mark a scan finished. Subscribers drain their queue and then the socket closes."""
        if scan_id in self._done:
            return
        self._done.add(scan_id)
        self._finished.append(scan_id)
        while len(self._finished) > self._keep_finished:
            old = self._finished.popleft()
            self._backlog.pop(old, None)
            self._done.discard(old)


class ReplayRecorder:
    """Appends every event of a scan to `<replay_dir>/<scan_id>.jsonl`, one JSON event per line."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._files: dict[str, TextIO] = {}

    def path_for(self, scan_id: str) -> Path:
        return self.directory / f"{uuid.UUID(scan_id)}.jsonl"  # UUID() rejects anything that is not an id

    async def __call__(self, ev: Event) -> None:
        ev = clean_event(ev)
        try:
            fh = self._files.get(ev.scan_id)
            if fh is None:
                self.directory.mkdir(parents=True, exist_ok=True)
                fh = self.path_for(ev.scan_id).open("a", encoding="utf-8")
                self._files[ev.scan_id] = fh
            fh.write(ev.model_dump_json() + "\n")
            fh.flush()
        except (OSError, ValueError) as e:
            log.warning("replay write failed (%s)", type(e).__name__)
            return
        # The orchestrator always ends a run with a status of done or failed: close the file then,
        # so scheduled scans do not leak one open handle per run.
        if ev.type == "status" and ev.agent == "orchestrator" and ev.data.get("state") in ("done", "failed"):
            self.close(ev.scan_id)

    def close(self, scan_id: str) -> None:
        fh = self._files.pop(scan_id, None)
        if fh is not None:
            fh.close()

    def close_all(self) -> None:
        for scan_id in list(self._files):
            self.close(scan_id)

    @staticmethod
    def read(path: Path) -> list[Event]:
        return [
            Event.model_validate_json(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]


class StoreSink:
    """Persists events through the store (batched inside PgStore)."""

    def __init__(self, store: Store) -> None:
        self.store = store

    async def __call__(self, ev: Event) -> None:
        await self.store.add_event(ev)
