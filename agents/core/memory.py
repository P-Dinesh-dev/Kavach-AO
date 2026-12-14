"""Long-term memory for Kavach agents: what was found on a site or page before.

A row has a kind ('spam_page' | 'site_history' | 'note'), a subject (usually a host), the agent that wrote it, a
short plain-text content (PII masked before storing), a 768-dim embedding for similarity search and a hit counter.

Two backends behind one protocol:
- PgMemory: Supabase Postgres with pgvector (public.agent_memory, migration 0002). The pool opens on first use.
- LocalMemory: a JSON file with numpy cosine similarity (tests, and deployments without a database).
- NullMemory: does nothing. Used when memory cannot be opened at all.

Embedding failures never raise to callers: the row is stored without a vector and recall returns [].
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from .settings import Settings

log = logging.getLogger("kavach.memory")

EMBED_DIM = 768
DEFAULT_MIN_SCORE = 0.78
MAX_CONTENT = 1000
MAX_SUBJECT = 253
TABLE = "public.agent_memory"
KINDS = ("spam_page", "site_history", "note")


@dataclass
class Memory:
    id: int
    kind: str
    subject: str
    agent: str
    content: str
    data: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    last_seen: str = ""
    hits: int = 1
    score: float | None = None


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class AgentMemory(Protocol):
    async def remember(
        self, kind: str, subject: str, content: str, *, agent: str, data: dict[str, Any] | None = None
    ) -> None: ...

    async def recall(
        self,
        query: str,
        *,
        k: int = 5,
        kind: str | None = None,
        exclude_subject: str | None = None,
        min_score: float = DEFAULT_MIN_SCORE,
    ) -> list[Memory]: ...

    async def about(self, subject: str, *, limit: int = 10) -> list[Memory]: ...

    async def search(self, query: str, k: int = 10) -> list[Memory]: ...

    async def recent(self, limit: int = 50) -> list[Memory]: ...

    async def stats(self) -> dict[str, Any]: ...

    async def close(self) -> None: ...


# --- shared helpers ----------------------------------------------------------------------------


def normalize_subject(subject: str) -> str:
    return (subject or "").strip().lower()[:MAX_SUBJECT]


def content_hash(content: str) -> str:
    return hashlib.sha1(content.encode("utf-8")).hexdigest()  # noqa: S324 - a dedup key, not security


def clean_content(content: str) -> str | None:
    """Single-line, PII-masked, length-capped text. None when there is nothing to store or masking failed."""
    text = " ".join((content or "").split())
    if not text:
        return None
    try:
        from agents.core.pii import redact  # not every build has the PII guard
    except ImportError:
        masked = text
    else:
        try:
            masked = redact(text).text
        except Exception:  # noqa: BLE001 - never store unmasked text when masking breaks
            log.warning("PII masking failed; memory entry skipped")
            return None
    return masked[:MAX_CONTENT]


def _prepare(kind: str, subject: str, content: str) -> tuple[str, str, str] | None:
    subj = normalize_subject(subject)
    clean = clean_content(content)
    if not subj or clean is None:
        return None
    return kind, subj, clean


async def embed_one(llm: Embedder, text: str) -> list[float] | None:
    """One vector, or None. Never raises."""
    try:
        vectors = await llm.embed([text])
    except Exception as e:  # noqa: BLE001 - memory must not break the caller
        log.warning("memory embedding failed (%s); stored without a vector", type(e).__name__)
        return None
    if not vectors or len(vectors[0]) != EMBED_DIM:
        log.warning("memory embedding has the wrong size; stored without a vector")
        return None
    return [float(v) for v in vectors[0]]


def vector_literal(values: list[float]) -> str:
    """pgvector text form, the same as agents/campaign/analyst.py writes it."""
    return "[" + ",".join(f"{v:.8g}" for v in values) + "]"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _iso(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _data(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return dict(value) if isinstance(value, dict) else {}


def _from_row(row: Any, score: float | None = None) -> Memory:
    return Memory(
        id=int(row["id"]),
        kind=str(row["kind"]),
        subject=str(row["subject"]),
        agent=str(row["agent"]),
        content=str(row["content"]),
        data=_data(row["data"]),
        created_at=_iso(row["created_at"]),
        last_seen=_iso(row["last_seen"]),
        hits=int(row["hits"]),
        score=score,
    )


def _newest_first(item: dict[str, Any]) -> tuple[str, int]:
    """Sort key: last_seen, then id, so rows written in the same second keep their order."""
    return str(item.get("last_seen", "")), int(item.get("id", 0))


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    return 0.0 if denom == 0.0 else float(a @ b) / denom


# --- backends ----------------------------------------------------------------------------------


class NullMemory:
    """Does nothing. Every read returns empty results."""

    async def remember(
        self, kind: str, subject: str, content: str, *, agent: str, data: dict[str, Any] | None = None
    ) -> None:
        return None

    async def recall(
        self,
        query: str,
        *,
        k: int = 5,
        kind: str | None = None,
        exclude_subject: str | None = None,
        min_score: float = DEFAULT_MIN_SCORE,
    ) -> list[Memory]:
        return []

    async def about(self, subject: str, *, limit: int = 10) -> list[Memory]:
        return []

    async def search(self, query: str, k: int = 10) -> list[Memory]:
        return []

    async def recent(self, limit: int = 50) -> list[Memory]:
        return []

    async def stats(self) -> dict[str, Any]:
        return {"total": 0, "by_kind": {}, "subjects": 0}

    async def close(self) -> None:
        return None


class LocalMemory:
    """JSON file of rows plus numpy cosine similarity. The file is read on first use."""

    def __init__(self, path: Path, llm: Embedder) -> None:
        self.path = Path(path)
        self._llm = llm
        self._items: list[dict[str, Any]] | None = None
        self._lock = asyncio.Lock()

    def _load(self) -> list[dict[str, Any]]:
        if self._items is None:
            self._items = []
            if self.path.exists():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                    items = raw.get("items") if isinstance(raw, dict) else None
                    if isinstance(items, list):
                        self._items = [i for i in items if isinstance(i, dict)]
                except (OSError, ValueError):
                    log.warning("memory file unreadable; moved aside and starting empty")
                    try:
                        os.replace(self.path, self.path.with_suffix(".bad.json"))
                    except OSError:
                        pass
        return self._items

    def _save(self, items: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "items": items}, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def _to_memory(item: dict[str, Any], score: float | None = None) -> Memory:
        return Memory(
            id=int(item["id"]),
            kind=str(item["kind"]),
            subject=str(item["subject"]),
            agent=str(item.get("agent", "")),
            content=str(item["content"]),
            data=_data(item.get("data")),
            created_at=str(item.get("created_at", "")),
            last_seen=str(item.get("last_seen", "")),
            hits=int(item.get("hits", 1)),
            score=score,
        )

    async def remember(
        self, kind: str, subject: str, content: str, *, agent: str, data: dict[str, Any] | None = None
    ) -> None:
        prepared = _prepare(kind, subject, content)
        if prepared is None:
            return
        kind, subj, clean = prepared
        digest = content_hash(clean)
        async with self._lock:
            items = self._load()
            now = _now_iso()
            for item in items:
                if item.get("kind") == kind and item.get("subject") == subj and item.get("content_hash") == digest:
                    item["hits"] = int(item.get("hits", 1)) + 1
                    item["last_seen"] = now
                    if item.get("embedding") is None:
                        item["embedding"] = await embed_one(self._llm, clean)
                    self._save(items)
                    return
            vector = await embed_one(self._llm, clean)
            next_id = max((int(i.get("id", 0)) for i in items), default=0) + 1
            items.append({
                "id": next_id,
                "kind": kind,
                "subject": subj,
                "agent": agent,
                "content": clean,
                "content_hash": digest,
                "data": dict(data or {}),
                "embedding": vector,
                "created_at": now,
                "last_seen": now,
                "hits": 1,
            })
            self._save(items)

    async def recall(
        self,
        query: str,
        *,
        k: int = 5,
        kind: str | None = None,
        exclude_subject: str | None = None,
        min_score: float = DEFAULT_MIN_SCORE,
    ) -> list[Memory]:
        if not query.strip():
            return []
        qvec = await embed_one(self._llm, query)
        if qvec is None:
            return []
        excluded = normalize_subject(exclude_subject) if exclude_subject else None
        async with self._lock:
            candidates = [
                i for i in self._load()
                if i.get("embedding")
                and (kind is None or i.get("kind") == kind)
                and (excluded is None or i.get("subject") != excluded)
            ]
        q = np.asarray(qvec, dtype=float)
        scored: list[tuple[float, dict[str, Any]]] = []
        for item in candidates:
            score = _cosine(np.asarray(item["embedding"], dtype=float), q)
            if score >= min_score:
                scored.append((score, item))
        scored.sort(key=lambda t: -t[0])
        return [self._to_memory(item, score) for score, item in scored[: max(k, 0)]]

    async def about(self, subject: str, *, limit: int = 10) -> list[Memory]:
        subj = normalize_subject(subject)
        async with self._lock:
            rows = [i for i in self._load() if i.get("subject") == subj]
        rows.sort(key=_newest_first, reverse=True)
        return [self._to_memory(i) for i in rows[: max(limit, 0)]]

    async def recent(self, limit: int = 50) -> list[Memory]:
        async with self._lock:
            rows = list(self._load())
        rows.sort(key=_newest_first, reverse=True)
        return [self._to_memory(i) for i in rows[: max(limit, 0)]]

    async def search(self, query: str, k: int = 10) -> list[Memory]:
        return await self.recall(query, k=k, min_score=-1.0)

    async def stats(self) -> dict[str, Any]:
        async with self._lock:
            rows = list(self._load())
        by_kind: dict[str, int] = {}
        for item in rows:
            by_kind[str(item.get("kind"))] = by_kind.get(str(item.get("kind")), 0) + 1
        return {"total": len(rows), "by_kind": by_kind, "subjects": len({i.get("subject") for i in rows})}

    async def close(self) -> None:
        return None


_EXISTING = f"select id, embedding is not null as has_vector from {TABLE} where kind = $1 and subject = $2 and content_hash = $3"
_BUMP = f"update {TABLE} set hits = hits + 1, last_seen = now() where kind = $1 and subject = $2 and content_hash = $3"
_UPSERT = f"""
insert into {TABLE} (kind, subject, agent, content, content_hash, data, embedding)
values ($1, $2, $3, $4, $5, $6::jsonb, $7::extensions.vector)
on conflict (kind, subject, content_hash) do update set
  hits = {TABLE}.hits + 1,
  last_seen = now(),
  embedding = coalesce({TABLE}.embedding, excluded.embedding)
"""
_COLUMNS = "id, kind, subject, agent, content, data, created_at, last_seen, hits"
_ABOUT = f"select {_COLUMNS} from {TABLE} where subject = $1 order by last_seen desc, id desc limit $2"
_RECENT = f"select {_COLUMNS} from {TABLE} order by last_seen desc, id desc limit $1"
_RECALL = f"""
select {_COLUMNS}, 1 - (embedding OPERATOR(extensions.<=>) $1::extensions.vector) as score
from {TABLE}
where embedding is not null
  and ($2::text is null or kind = $2::text)
  and ($3::text is null or subject <> $3::text)
  and 1 - (embedding OPERATOR(extensions.<=>) $1::extensions.vector) >= $4::float8
order by embedding OPERATOR(extensions.<=>) $1::extensions.vector
limit $5
"""
_KIND_COUNTS = f"select kind, count(*) as n from {TABLE} group by kind"
_SUBJECT_COUNT = f"select count(distinct subject) as n from {TABLE}"


class PgMemory:
    """Supabase Postgres + pgvector. No connection is made until the first call."""

    def __init__(self, dsn: str, llm: Embedder, *, pool: Any = None) -> None:
        self._dsn = dsn
        self._llm = llm
        self._pool: Any = pool
        self._lock = asyncio.Lock()

    async def _db(self) -> Any:
        if self._pool is None:
            async with self._lock:
                if self._pool is None:
                    import asyncpg

                    self._pool = await asyncpg.create_pool(
                        self._dsn, min_size=1, max_size=2, statement_cache_size=0, timeout=10, command_timeout=30
                    )
        return self._pool

    async def remember(
        self, kind: str, subject: str, content: str, *, agent: str, data: dict[str, Any] | None = None
    ) -> None:
        prepared = _prepare(kind, subject, content)
        if prepared is None:
            return
        kind, subj, clean = prepared
        digest = content_hash(clean)
        pool = await self._db()
        row = await pool.fetchrow(_EXISTING, kind, subj, digest)
        if row is not None and row["has_vector"]:
            await pool.execute(_BUMP, kind, subj, digest)
            return
        vector = await embed_one(self._llm, clean)
        literal = vector_literal(vector) if vector is not None else None
        await pool.execute(_UPSERT, kind, subj, agent, clean, digest, json.dumps(data or {}, default=str), literal)

    async def recall(
        self,
        query: str,
        *,
        k: int = 5,
        kind: str | None = None,
        exclude_subject: str | None = None,
        min_score: float = DEFAULT_MIN_SCORE,
    ) -> list[Memory]:
        if not query.strip():
            return []
        vector = await embed_one(self._llm, query)
        if vector is None:
            return []
        excluded = normalize_subject(exclude_subject) if exclude_subject else None
        pool = await self._db()
        rows = await pool.fetch(_RECALL, vector_literal(vector), kind, excluded, float(min_score), int(k))
        return [_from_row(r, score=float(r["score"])) for r in rows]

    async def about(self, subject: str, *, limit: int = 10) -> list[Memory]:
        pool = await self._db()
        rows = await pool.fetch(_ABOUT, normalize_subject(subject), int(limit))
        return [_from_row(r) for r in rows]

    async def recent(self, limit: int = 50) -> list[Memory]:
        pool = await self._db()
        rows = await pool.fetch(_RECENT, int(limit))
        return [_from_row(r) for r in rows]

    async def search(self, query: str, k: int = 10) -> list[Memory]:
        return await self.recall(query, k=k, min_score=-1.0)

    async def stats(self) -> dict[str, Any]:
        pool = await self._db()
        by_kind = {str(r["kind"]): int(r["n"]) for r in await pool.fetch(_KIND_COUNTS)}
        subjects = int(await pool.fetchval(_SUBJECT_COUNT) or 0)
        return {"total": sum(by_kind.values()), "by_kind": by_kind, "subjects": subjects}

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None


def open_memory(settings: Settings, llm: Embedder) -> AgentMemory:
    """Pick the backend. Cheap: nothing is connected or read until the first call."""
    if settings.database_url:
        return PgMemory(settings.database_url, llm)
    return LocalMemory(settings.data_dir / "memory" / "memory.json", llm)


__all__ = [
    "DEFAULT_MIN_SCORE",
    "EMBED_DIM",
    "KINDS",
    "AgentMemory",
    "LocalMemory",
    "Memory",
    "NullMemory",
    "PgMemory",
    "clean_content",
    "content_hash",
    "open_memory",
    "vector_literal",
]
