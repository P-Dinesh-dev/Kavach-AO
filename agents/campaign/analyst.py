"""Campaign analyst: groups spam pages into campaigns and builds the infrastructure graph.

- Pages are embedded as `title + text_excerpt[:2000]` and clustered (cosine, average linkage).
- Clusters that share >= 2 outbound spam domains are merged: same payout link farm, same operator.
- `infra_graph` returns React-Flow nodes and edges (victim domains -> spam/redirect domains).
- `sync_from_db` loads `spam_pages`, embeds rows where the embedding is null, and rewrites
  `campaigns` and `spam_pages.campaign_id` (asyncpg, `statement_cache_size=0` for the pooler).
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

import numpy as np
from sklearn.cluster import AgglomerativeClustering

DEFAULT_THRESHOLD = 0.25  # cosine distance: pages closer than this are the same template
MIN_SHARED_DOMAINS = 2
EMBED_CHARS = 2000
MAX_LABEL_TERMS = 3

# Domains that every site links to. Sharing them proves nothing about a common operator.
COMMON_OUTBOUND = frozenset({
    "google.com", "play.google.com", "googleapis.com", "gstatic.com", "youtube.com", "facebook.com",
    "twitter.com", "x.com", "instagram.com", "whatsapp.com", "linkedin.com", "t.me", "wikipedia.org",
    "github.com", "apps.apple.com", "w3.org", "cloudflare.com", "jquery.com", "bootstrapcdn.com",
})
STOPWORDS = frozenset({
    "this", "that", "with", "from", "have", "your", "will", "about", "more", "page", "home", "click",
    "here", "read", "news", "content", "menu", "login", "contact", "online", "website",
    "government", "official", "department", "india", "indian", "college", "university", "information",
})
_TOKEN = re.compile(r"[a-z]{4,}")


def embed_text(page: dict[str, Any]) -> str:
    """What gets embedded: title + first 2000 chars of the visible text."""
    title = page.get("title") or ""
    excerpt = (page.get("text_excerpt") or "")[:EMBED_CHARS]
    return f"{title} {excerpt}".strip()


def _outbound(page: dict[str, Any]) -> set[str]:
    own = page.get("domain")
    return {d for d in (page.get("outbound_domains") or []) if d and d != own and d not in COMMON_OUTBOUND}


def cluster_pages(embeddings: list[list[float]], threshold: float = DEFAULT_THRESHOLD) -> list[list[int]]:
    """Group page indices by embedding similarity. Returns groups of indices."""
    n = len(embeddings)
    if n == 0:
        return []
    if n == 1:
        return [[0]]
    x = np.asarray(embeddings, dtype=float)
    norms = np.linalg.norm(x, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    labels = AgglomerativeClustering(
        n_clusters=None, distance_threshold=threshold, metric="cosine", linkage="average"
    ).fit_predict(x / norms)
    groups: dict[int, list[int]] = {}
    for index, label in enumerate(labels.tolist()):
        groups.setdefault(label, []).append(index)
    return list(groups.values())


def merge_by_outbound(
    groups: list[list[int]], outbound: list[set[str]], min_shared: int = MIN_SHARED_DOMAINS
) -> list[list[int]]:
    """Merge groups whose pooled outbound domains share at least `min_shared` domains. Repeats until stable."""
    merged = [list(g) for g in groups]
    changed = True
    while changed:
        changed = False
        domains = [set().union(*(outbound[i] for i in g)) if g else set() for g in merged]
        for a in range(len(merged)):
            for b in range(a + 1, len(merged)):
                if len(domains[a] & domains[b]) >= min_shared:
                    merged[a].extend(merged[b])
                    del merged[b]
                    changed = True
                    break
            if changed:
                break
    return merged


def _terms(page: dict[str, Any]) -> set[str]:
    return {t for t in _TOKEN.findall(embed_text(page).lower()) if t not in STOPWORDS}


async def build_campaigns(
    pages: list[dict[str, Any]],
    llm: Any,
    *,
    threshold: float = DEFAULT_THRESHOLD,
    embeddings: list[list[float]] | None = None,
) -> list[dict[str, Any]]:
    """Cluster pages into campaigns, largest first.

    `pages` need `url`, `domain`, `title`, `text_excerpt`, `outbound_domains`. Embeddings come from
    `embeddings` when given (sync_from_db already has them), otherwise from `llm.embed`.
    """
    if not pages:
        return []
    if embeddings is None:
        embeddings = await llm.embed([embed_text(p) for p in pages])
    groups = cluster_pages(embeddings, threshold)
    outbound = [_outbound(p) for p in pages]
    merged = merge_by_outbound(groups, outbound)

    campaigns: list[dict[str, Any]] = []
    for members in merged:
        members = sorted(members)
        members_pages = [pages[i] for i in members]
        term_counts: Counter[str] = Counter()
        for page in members_pages:
            term_counts.update(_terms(page))
        terms = [t for t, _ in term_counts.most_common(6)]
        out_counts: Counter[str] = Counter()
        for i in members:
            out_counts.update(outbound[i])
        top_out = [d for d, _ in out_counts.most_common(3)]
        label = ", ".join(terms[:MAX_LABEL_TERMS]) or "unlabelled"
        if top_out:
            label += f" (links to {', '.join(top_out[:2])})"
        campaigns.append({
            "label": label,
            "template_hint": ", ".join(terms),
            "size": len(members),
            "page_urls": [p["url"] for p in members_pages],
            "domains": sorted({p["domain"] for p in members_pages}),
            "outbound_domains": top_out,
            "terms": terms,
        })
    campaigns.sort(key=lambda c: (-c["size"], c["label"]))
    for index, campaign in enumerate(campaigns, start=1):
        campaign["id"] = index
    return campaigns


def infra_graph(pages: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """React-Flow shaped graph: victim domains (hacked sites) point at spam/redirect domains."""
    victims: Counter[str] = Counter(p["domain"] for p in pages)
    edges: Counter[tuple[str, str]] = Counter()
    for page in pages:
        for target in _outbound(page):
            edges[(page["domain"], target)] += 1
    spam = sorted({target for _, target in edges} - set(victims))

    nodes: list[dict[str, Any]] = []
    for row, domain in enumerate(sorted(victims)):
        nodes.append({
            "id": domain,
            "type": "victim",
            "position": {"x": 0, "y": row * 120},
            "data": {"label": domain, "kind": "victim", "pages": victims[domain]},
        })
    for row, domain in enumerate(spam):
        nodes.append({
            "id": domain,
            "type": "spam",
            "position": {"x": 400, "y": row * 120},
            "data": {"label": domain, "kind": "spam", "pages": 0},
        })
    edge_list = [
        {"id": f"{source}->{target}", "source": source, "target": target, "data": {"count": count}}
        for (source, target), count in sorted(edges.items())
    ]
    return {"nodes": nodes, "edges": edge_list}


def _vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.8g}" for v in values) + "]"


def _parse_vector(text: str) -> list[float]:
    return [float(v) for v in text.strip().strip("[]").split(",") if v.strip()]


async def _connect(database_url: str) -> Any:
    import asyncpg

    return await asyncpg.connect(database_url, statement_cache_size=0)


async def sync_from_db(database_url: str, llm: Any) -> list[dict[str, Any]]:
    """Rebuild `campaigns` from `spam_pages`. Derived data: campaigns are replaced on every run."""
    conn = await _connect(database_url)
    try:
        rows = await conn.fetch(
            "select id, url, domain, title, text_excerpt, outbound_domains, embedding::text as embedding "
            "from spam_pages order by id"
        )
        pages = [dict(r) for r in rows]
        missing = [p for p in pages if p["embedding"] is None]
        if missing:
            vectors = await llm.embed([embed_text(p) for p in missing])
            for page, vector in zip(missing, vectors, strict=True):
                literal = _vector_literal(vector)
                await conn.execute("update spam_pages set embedding = $1::vector where id = $2", literal, page["id"])
                page["embedding"] = literal
        embeddings = [_parse_vector(p["embedding"]) for p in pages]
        campaigns = await build_campaigns(pages, llm, embeddings=embeddings)

        async with conn.transaction():
            # spam_pages.campaign_id is ON DELETE SET NULL, so clearing campaigns first is safe.
            await conn.execute("delete from campaigns")
            for campaign in campaigns:
                campaign_id = await conn.fetchval(
                    "insert into campaigns (label, template_hint) values ($1, $2) returning id",
                    campaign["label"],
                    campaign["template_hint"],
                )
                await conn.execute(
                    "update spam_pages set campaign_id = $1 where url = any($2::text[])",
                    campaign_id,
                    campaign["page_urls"],
                )
        return campaigns
    finally:
        await conn.close()
