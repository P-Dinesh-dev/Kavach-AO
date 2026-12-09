"""Store, batching and sink behaviour. Offline: PgStore is exercised with a fake pool."""

from __future__ import annotations

import asyncio
import uuid

from agents.core import Finding
from agents.core.events import Event
from apps.api.kavach_api.sinks import Broadcaster, ReplayRecorder
from apps.api.kavach_api.store import FLUSH_BATCH, MemoryStore, PgStore, aggregate_stats, suffix_of


def test_suffix_of_keeps_indian_second_level_suffixes() -> None:
    assert suffix_of("satta.gov.in") == "gov.in"
    assert suffix_of("cs.iitd.ac.in") == "ac.in"
    assert suffix_of("nic.in") == "nic.in"
    assert suffix_of("example.com") == "com"
    assert suffix_of("") is None


def test_stats_counts_only_and_never_returns_names() -> None:
    rows = [("a.gov.in", "red"), ("b.gov.in", "red"), ("c.nic.in", None), ("d.com", "green")]
    stats = aggregate_stats(rows, watchlist_count=2)
    assert stats == {
        "total_scans": 4,
        "by_level": {"red": 2, "amber": 0, "green": 1, "unknown": 1},
        "by_suffix": {"gov.in": 2, "com": 1, "nic.in": 1},
        "watchlist_count": 2,
    }
    assert "a.gov.in" not in str(stats)


async def test_memory_store_writes_evidence_rows_for_screenshots_and_chains(store: MemoryStore) -> None:
    sid = str(uuid.uuid4())
    await store.create_scan(scan_id=sid, domain="x.gov.in", target="x.gov.in", kind="scan")
    f = Finding(
        agent="chameleon",
        kind="cloaking",
        severity=90,
        summary="cloaked",
        url="https://x.gov.in/",
        evidence=["C:/data/evidence/s/desktop.png", "https://x.gov.in/ -> https://spam.example/"],
        data={"redirect_chain": [{"url": "https://x.gov.in/"}, {"url": "https://spam.example/"}]},
    )
    await store.add_findings(sid, [f])
    (row,) = await store.get_findings(sid)
    types = [e["type"] for e in row["evidence"]]
    assert types == ["screenshot", "redirect_chain", "redirect_chain"]
    assert row["evidence"][0]["file_path"] == "C:/data/evidence/s/desktop.png"
    assert row["evidence"][2]["content"] == "https://x.gov.in/ -> https://spam.example/"


async def test_finish_scan_sets_verdict_fields(store: MemoryStore) -> None:
    sid = str(uuid.uuid4())
    await store.create_scan(scan_id=sid, domain="x.gov.in", target="x.gov.in", kind="scan")
    await store.finish_scan(sid, risk_score=77, level="amber", headline="odd outbound links")
    scan = await store.get_scan(sid)
    assert (scan["status"], scan["level"], scan["risk_score"]) == ("done", "amber", 77)


class FakePool:
    """Records calls that PgStore makes; enough for the flush logic."""

    def __init__(self) -> None:
        self.batches: list[int] = []
        self.singles: int = 0
        self.closed = False

    async def executemany(self, sql: str, rows: list) -> None:
        self.batches.append(len(rows))

    async def execute(self, sql: str, *args) -> None:
        self.singles += 1

    async def close(self) -> None:
        self.closed = True


def _event(i: int = 0) -> Event:
    return Event(scan_id=str(uuid.uuid4()), agent="chameleon", type="step", message=f"step {i}")


async def test_pg_store_flushes_every_half_second_and_at_fifty_events() -> None:
    pool = FakePool()
    store = PgStore(pool)
    store.start()
    try:
        # A small burst is flushed by the timer, as one batch.
        for i in range(3):
            await store.add_event(_event(i))
        await asyncio.sleep(0.8)
        assert pool.batches == [3]

        # A full batch is flushed straight away, without waiting for the timer.
        for i in range(FLUSH_BATCH):
            await store.add_event(_event(i))
        await asyncio.sleep(0.1)
        assert pool.batches == [3, FLUSH_BATCH]
    finally:
        await store.close()
    assert pool.closed


async def test_broadcaster_backlog_then_live_and_finish() -> None:
    bc = Broadcaster()
    sid = str(uuid.uuid4())
    bc.open(sid)
    await bc(Event(scan_id=sid, agent="a", type="step", message="before"))

    queue, backlog, finished = bc.subscribe(sid)
    assert [e.message for e in backlog] == ["before"]
    assert finished is False

    await bc(Event(scan_id=sid, agent="a", type="step", message="after"))
    assert (await asyncio.wait_for(queue.get(), 1)).message == "after"

    bc.finish(sid)
    assert bc.is_done(sid)
    _, backlog2, finished2 = bc.subscribe(sid)
    assert finished2 is True and len(backlog2) == 2


async def test_broadcaster_ignores_scans_it_did_not_open() -> None:
    bc = Broadcaster()
    stray = str(uuid.uuid4())
    await bc(Event(scan_id=stray, agent="a", type="step", message="scheduled"))
    assert not bc.known(stray)


async def test_replay_recorder_writes_jsonl_and_closes_on_terminal_status(tmp_path) -> None:
    rec = ReplayRecorder(tmp_path / "replays")
    sid = str(uuid.uuid4())
    await rec(Event(scan_id=sid, agent="chameleon", type="step", message="one"))
    await rec(Event(scan_id=sid, agent="chameleon", type="finding", message="two"))
    await rec(Event(scan_id=sid, agent="orchestrator", type="status", message="done", data={"state": "done"}))

    path = rec.path_for(sid)
    events = ReplayRecorder.read(path)
    assert [e.message for e in events] == ["one", "two", "done"]
    assert sid not in rec._files  # the handle was closed by the terminal status
