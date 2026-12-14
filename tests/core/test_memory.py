"""Long-term memory: LocalMemory ranking and upserts, embedding failures, PII masking, PgMemory SQL.

Offline. The embedder is a deterministic bag-of-words hash into 768 dimensions, so texts that share words score high.
"""

from __future__ import annotations

import json
import re
import zlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from agents.core.memory import (
    EMBED_DIM,
    LocalMemory,
    Memory,
    NullMemory,
    PgMemory,
    clean_content,
    content_hash,
    open_memory,
    vector_literal,
)
from agents.core.settings import Settings


def bow(text: str) -> list[float]:
    vec = [0.0] * EMBED_DIM
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        vec[zlib.crc32(word.encode("utf-8")) % EMBED_DIM] += 1.0
    return vec


class BowLLM:
    """Fake gateway: embed() returns bag-of-words vectors and counts calls. `fail` makes it raise."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("provider down")
        return [bow(t) for t in texts]


SPAM = "casino betting slot gacor page"
SPAM_NEAR = "casino betting slot gacor home"
UNRELATED = "tax return filing notice for farmers"


@pytest.fixture
def llm() -> BowLLM:
    return BowLLM()


@pytest.fixture
def mem(tmp_path: Path, llm: BowLLM) -> LocalMemory:
    return LocalMemory(tmp_path / "memory" / "memory.json", llm)


async def test_remember_then_recall_ranks_the_closest_first(mem: LocalMemory) -> None:
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("spam_page", "b.edu.in", SPAM_NEAR, agent="chameleon")
    await mem.remember("spam_page", "c.nic.in", UNRELATED, agent="chameleon")

    hits = await mem.recall("casino betting slot gacor page", k=5)

    assert [h.subject for h in hits] == ["a.gov.in", "b.edu.in"]
    assert hits[0].score == pytest.approx(1.0, abs=1e-6)
    assert 0.78 <= hits[1].score < 1.0
    assert all(isinstance(h, Memory) for h in hits)


async def test_recall_respects_k_and_kind(mem: LocalMemory) -> None:
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("note", "b.gov.in", SPAM_NEAR, agent="hunter")

    only_pages = await mem.recall(SPAM, kind="spam_page")
    assert [h.subject for h in only_pages] == ["a.gov.in"]
    assert await mem.recall(SPAM, k=0) == []


async def test_exclude_subject_drops_the_same_site(mem: LocalMemory) -> None:
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("spam_page", "b.edu.in", SPAM_NEAR, agent="chameleon")

    hits = await mem.recall(SPAM, exclude_subject="A.gov.in")

    assert [h.subject for h in hits] == ["b.edu.in"]


async def test_min_score_filters_weak_matches(mem: LocalMemory) -> None:
    await mem.remember("spam_page", "b.edu.in", SPAM_NEAR, agent="chameleon")

    assert [h.subject for h in await mem.recall(SPAM, min_score=0.78)] == ["b.edu.in"]
    assert await mem.recall(SPAM, min_score=0.99) == []
    assert await mem.recall(UNRELATED) == []


async def test_repeat_remember_is_an_upsert_that_bumps_hits(mem: LocalMemory, llm: BowLLM) -> None:
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")

    (row,) = await mem.about("a.gov.in")
    assert row.hits == 3
    assert llm.calls == 1  # embedded once, then only the counter moved


async def test_about_returns_only_that_subject(mem: LocalMemory) -> None:
    await mem.remember("site_history", "a.gov.in", "2026-12-12: verdict red (90) - spam", agent="orchestrator")
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("spam_page", "other.gov.in", SPAM, agent="chameleon")

    rows = await mem.about("A.GOV.IN", limit=10)

    assert {r.kind for r in rows} == {"site_history", "spam_page"}
    assert all(r.subject == "a.gov.in" for r in rows)
    assert len(await mem.about("a.gov.in", limit=1)) == 1


async def test_stats_counts_kinds_and_subjects(mem: LocalMemory) -> None:
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("spam_page", "b.gov.in", SPAM_NEAR, agent="chameleon")
    await mem.remember("site_history", "a.gov.in", "2026-12-12: verdict red (90)", agent="orchestrator")

    assert await mem.stats() == {"total": 3, "by_kind": {"spam_page": 2, "site_history": 1}, "subjects": 2}


async def test_recent_is_newest_first_and_search_has_no_threshold(mem: LocalMemory) -> None:
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    await mem.remember("spam_page", "b.gov.in", UNRELATED, agent="chameleon")
    recent = await mem.recent(limit=1)
    assert [r.subject for r in recent] == ["b.gov.in"]
    everything = await mem.search(SPAM, k=10)
    assert {r.subject for r in everything} == {"a.gov.in", "b.gov.in"}


async def test_embedding_failure_stores_without_vector_and_recall_is_empty(tmp_path: Path) -> None:
    failing = BowLLM(fail=True)
    mem = LocalMemory(tmp_path / "memory.json", failing)

    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")  # must not raise

    raw = json.loads((tmp_path / "memory.json").read_text(encoding="utf-8"))
    assert raw["items"][0]["embedding"] is None
    assert raw["items"][0]["subject"] == "a.gov.in"
    assert await mem.recall(SPAM) == []  # must not raise either
    assert [r.subject for r in await mem.about("a.gov.in")] == ["a.gov.in"]


async def test_wrong_vector_size_is_treated_as_a_failure(tmp_path: Path) -> None:
    class Small:
        async def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 2.0, 3.0] for _ in texts]

    mem = LocalMemory(tmp_path / "memory.json", Small())
    await mem.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    assert await mem.recall(SPAM) == []


async def test_memory_survives_a_new_instance(tmp_path: Path, llm: BowLLM) -> None:
    path = tmp_path / "memory.json"
    await LocalMemory(path, llm).remember("spam_page", "a.gov.in", SPAM, agent="chameleon")

    fresh = LocalMemory(path, llm)
    assert [h.subject for h in await fresh.recall(SPAM)] == ["a.gov.in"]


async def test_corrupt_file_is_moved_aside_not_overwritten(tmp_path: Path, llm: BowLLM) -> None:
    path = tmp_path / "memory.json"
    path.write_text("{not json", encoding="utf-8")

    mem = LocalMemory(path, llm)
    assert await mem.stats() == {"total": 0, "by_kind": {}, "subjects": 0}
    assert (tmp_path / "memory.bad.json").read_text(encoding="utf-8") == "{not json"


async def test_pii_is_masked_before_storing(tmp_path: Path, llm: BowLLM) -> None:
    pytest.importorskip("agents.core.pii")
    mem = LocalMemory(tmp_path / "memory.json", llm)

    await mem.remember("note", "a.gov.in", "contact ravi.kumar@example.com about the casino page", agent="hunter")

    (row,) = await mem.about("a.gov.in")
    assert "ravi.kumar@example.com" not in row.content
    assert "[EMAIL_1]" in row.content


def test_clean_content_collapses_whitespace_and_caps_length() -> None:
    assert clean_content("  a \n b\t c ") == "a b c"
    assert clean_content("   ") is None
    assert clean_content("x" * 5000) is not None
    assert len(clean_content("x" * 5000) or "") == 1000


def test_content_hash_is_stable_and_vector_literal_is_pgvector_text() -> None:
    assert content_hash("abc") == content_hash("abc")
    assert content_hash("abc") != content_hash("abd")
    assert vector_literal([0.5, 1.0, 0.25]) == "[0.5,1,0.25]"


async def test_empty_subject_or_content_is_not_stored(mem: LocalMemory) -> None:
    await mem.remember("spam_page", "  ", SPAM, agent="chameleon")
    await mem.remember("spam_page", "a.gov.in", "   ", agent="chameleon")
    assert (await mem.stats())["total"] == 0


async def test_null_memory_does_nothing() -> None:
    null = NullMemory()
    await null.remember("spam_page", "a.gov.in", SPAM, agent="chameleon")
    assert await null.recall(SPAM) == []
    assert await null.about("a.gov.in") == []
    assert await null.search(SPAM) == []
    assert await null.recent() == []
    assert await null.stats() == {"total": 0, "by_kind": {}, "subjects": 0}
    await null.close()


def test_open_memory_is_local_without_a_database_url(tmp_path: Path, llm: BowLLM) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path, database_url="")
    assert isinstance(open_memory(settings, llm), LocalMemory)
    assert open_memory(settings, llm).path == tmp_path / "memory" / "memory.json"  # type: ignore[attr-defined]


def test_open_memory_with_a_database_url_is_pg_and_connects_nothing(tmp_path: Path, llm: BowLLM) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path, database_url="postgresql://user:pw@localhost/db")
    mem = open_memory(settings, llm)
    assert isinstance(mem, PgMemory)
    assert mem._pool is None  # opened lazily, on first use


# --- PgMemory with a fake pool (no live database) ----------------------------------------------


class FakePool:
    def __init__(self, *, existing: dict[str, Any] | None = None, rows: list[dict[str, Any]] | None = None) -> None:
        self.existing = existing
        self.rows = rows or []
        self.executed: list[tuple[str, tuple[Any, ...]]] = []
        self.fetched: list[tuple[str, tuple[Any, ...]]] = []
        self.kind_rows: list[dict[str, Any]] = []
        self.subject_count = 0
        self.closed = False

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        return self.existing

    async def execute(self, sql: str, *args: Any) -> None:
        self.executed.append((sql, args))

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        self.fetched.append((sql, args))
        if "group by kind" in sql:
            return self.kind_rows
        return self.rows

    async def fetchval(self, sql: str, *args: Any) -> int:
        return self.subject_count

    async def close(self) -> None:
        self.closed = True


def _pg(pool: FakePool, llm: BowLLM) -> PgMemory:
    return PgMemory("postgresql://unused", llm, pool=pool)


async def test_pg_remember_inserts_with_a_vector_cast_and_upsert_key() -> None:
    pool = FakePool(existing=None)
    llm = BowLLM()
    await _pg(pool, llm).remember("spam_page", "A.gov.in", SPAM, agent="chameleon", data={"url": "https://a.gov.in/"})

    sql, args = pool.executed[-1]
    assert "on conflict (kind, subject, content_hash)" in sql
    assert "$7::extensions.vector" in sql
    assert "$6::jsonb" in sql
    assert args[0:2] == ("spam_page", "a.gov.in")
    assert args[4] == content_hash(SPAM)
    assert json.loads(args[5]) == {"url": "https://a.gov.in/"}
    assert args[6].startswith("[") and args[6].count(",") == EMBED_DIM - 1
    assert llm.calls == 1


async def test_pg_remember_with_a_vector_already_only_bumps_hits() -> None:
    pool = FakePool(existing={"id": 7, "has_vector": True})
    llm = BowLLM()
    await _pg(pool, llm).remember("spam_page", "a.gov.in", SPAM, agent="chameleon")

    assert len(pool.executed) == 1
    assert "hits = hits + 1" in pool.executed[0][0]
    assert llm.calls == 0


async def test_pg_remember_with_failed_embedding_stores_null_vector() -> None:
    pool = FakePool(existing=None)
    await _pg(pool, BowLLM(fail=True)).remember("spam_page", "a.gov.in", SPAM, agent="chameleon")

    sql, args = pool.executed[-1]
    assert "insert into" in sql
    assert args[6] is None


async def test_pg_recall_passes_the_query_vector_and_maps_rows() -> None:
    created = datetime(2026, 12, 12, 9, 30, tzinfo=UTC)
    row = {
        "id": 3, "kind": "spam_page", "subject": "b.edu.in", "agent": "chameleon", "content": SPAM_NEAR,
        "data": json.dumps({"url": "https://b.edu.in/"}), "created_at": created, "last_seen": created,
        "hits": 2, "score": 0.91,
    }
    pool = FakePool(rows=[row])
    hits = await _pg(pool, BowLLM()).recall(SPAM, k=3, kind="spam_page", exclude_subject="A.gov.in")

    sql, args = pool.fetched[-1]
    assert "$1::extensions.vector" in sql
    assert "<=>" in sql
    assert args[0].startswith("[")
    assert args[1:4] == ("spam_page", "a.gov.in", 0.78)
    assert args[4] == 3
    (hit,) = hits
    assert hit.subject == "b.edu.in"
    assert hit.score == pytest.approx(0.91)
    assert hit.data == {"url": "https://b.edu.in/"}
    assert hit.created_at == created.isoformat()
    assert hit.hits == 2


async def test_pg_recall_with_failed_embedding_is_empty_and_runs_no_query() -> None:
    pool = FakePool()
    assert await _pg(pool, BowLLM(fail=True)).recall(SPAM) == []
    assert pool.fetched == []


async def test_pg_about_recent_and_stats() -> None:
    created = datetime(2026, 12, 12, tzinfo=UTC)
    row = {"id": 1, "kind": "site_history", "subject": "a.gov.in", "agent": "orchestrator", "content": "x",
           "data": {}, "created_at": created, "last_seen": created, "hits": 1}
    pool = FakePool(rows=[row])
    pool.kind_rows = [{"kind": "spam_page", "n": 2}, {"kind": "site_history", "n": 1}]
    pool.subject_count = 2
    mem = _pg(pool, BowLLM())

    (about,) = await mem.about("A.gov.in", limit=5)
    assert about.kind == "site_history" and about.score is None
    assert "where subject = $1" in pool.fetched[-1][0]
    assert pool.fetched[-1][1] == ("a.gov.in", 5)

    assert [r.id for r in await mem.recent(limit=10)] == [1]
    assert await mem.stats() == {"total": 3, "by_kind": {"spam_page": 2, "site_history": 1}, "subjects": 2}


async def test_pg_close_closes_the_pool() -> None:
    pool = FakePool()
    await _pg(pool, BowLLM()).close()
    assert pool.closed
