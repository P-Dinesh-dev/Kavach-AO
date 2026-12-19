"""Build REAL labelled pages for the classifier from Kavach's own evidence export.

    bash scripts/py scripts/build_classifier_dataset.py --export path/to/export.json \
        --out data/classifier/real_pages.jsonl

Export format (JSON): either a list of findings, or an object:
    {"findings": [{"kind": str, "url": str, "data": {"profiles": {...}}}, ...],
     "indexed_pages": [{"url": str, "title": str, "snippet": str}, ...]}
`kind` follows evals/dataset.py: confirming kinds mark a compromised candidate, "clean" marks a clean candidate.

Labelling (content-based, not by the finding's kind):
* spam candidates (confirming finding kinds, or indexed pages whose title/snippet has spam terms) are fetched ONCE
  as Googlebot. Label "spam" when the visible text has strong gambling/adult terms (tools.scoring.page_spam_terms).
  A spam candidate whose Googlebot text has no spam terms is skipped, not labelled clean.
* clean candidates (kind "clean") are fetched ONCE as desktop. Label "clean" only when the visible text has no
  spam terms. A clean candidate with spam terms is skipped as contaminated.

Passive only: one GET per URL, public pages only, no login, no extra paths. Text is capped at 4000 characters.
Rows: {"id", "url", "site", "lang", "label", "text", "source": "real"}. Duplicate URLs and duplicate texts are dropped.
This script runs on the cloud host with network access. Tests use a mocked fetch.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agents.classifier.features import detect_script  # noqa: E402
from evals.dataset import CONFIRMING_KINDS  # noqa: E402
from tools import http  # noqa: E402
from tools._util import registrable_host  # noqa: E402
from tools.diff import visible_text  # noqa: E402
from tools.scoring import page_spam_terms, spam_terms  # noqa: E402

MAX_TEXT_CHARS = 4000
MIN_TEXT_CHARS = 80
DEFAULT_OUT = REPO_ROOT / "data" / "classifier" / "real_pages.jsonl"
CONCURRENCY = 4

Fetch = Callable[..., Awaitable[Any]]


@dataclass(frozen=True)
class Candidate:
    url: str
    wanted: str  # "spam" | "clean": what the export suggests, before the page itself is checked
    profile: str  # "googlebot" for spam candidates, "desktop" for clean ones


def load_export(path: Path) -> dict[str, list[dict[str, Any]]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {"findings": data, "indexed_pages": []}
    if not isinstance(data, dict):
        raise ValueError("export must be a JSON list of findings or an object with 'findings'")
    return {
        "findings": list(data.get("findings") or []),
        "indexed_pages": list(data.get("indexed_pages") or []),
    }


def collect_candidates(export: dict[str, list[dict[str, Any]]]) -> tuple[list[Candidate], Counter[str]]:
    """Unique candidate URLs. A URL that is both a spam and a clean candidate is dropped from the clean side."""
    stats: Counter[str] = Counter()
    spam: dict[str, Candidate] = {}
    clean: dict[str, Candidate] = {}
    for finding in export["findings"]:
        url = str(finding.get("url") or "").strip()
        kind = str(finding.get("kind") or "")
        if not url.startswith(("http://", "https://")):
            stats["no_url"] += 1
            continue
        if kind in CONFIRMING_KINDS:
            spam.setdefault(url, Candidate(url, "spam", "googlebot"))
        elif kind == "clean":
            clean.setdefault(url, Candidate(url, "clean", "desktop"))
    for page in export["indexed_pages"]:
        url = str(page.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            stats["no_url"] += 1
            continue
        if spam_terms(f"{page.get('title') or ''} {page.get('snippet') or ''}"):
            spam.setdefault(url, Candidate(url, "spam", "googlebot"))
    for url in list(clean):
        if url in spam:
            del clean[url]
            stats["clean_also_spam_candidate"] += 1
    return [*spam.values(), *clean.values()], stats


def _text_from(result: Any) -> str | None:
    """Visible text of a fetch result, or None when the page could not be read as HTML."""
    if result is None or getattr(result, "error", None) or not getattr(result, "html", ""):
        return None
    if http.crawler_blocked(result):
        return None
    return visible_text(result.html)


async def label_candidates(
    candidates: list[Candidate], fetch: Fetch | None = None, *, concurrency: int = CONCURRENCY
) -> tuple[list[dict[str, Any]], Counter[str]]:
    """Fetch each candidate once and turn it into a labelled row, or count why it was skipped."""
    fetcher: Fetch = fetch or http.fetch
    gate = asyncio.Semaphore(concurrency)
    stats: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []

    async def one(candidate: Candidate) -> None:
        async with gate:
            try:
                result = await fetcher(candidate.url, candidate.profile)
            except Exception:  # network errors are a skip, never a label
                stats["fetch_error"] += 1
                return
        text = _text_from(result)
        if text is None:
            stats["unreadable_or_blocked"] += 1
            return
        text = text.strip()
        if len(text) < MIN_TEXT_CHARS:
            stats["too_short"] += 1
            return
        has_spam = bool(page_spam_terms(text))
        if candidate.wanted == "spam":
            if not has_spam:
                stats["spam_candidate_without_spam_terms"] += 1
                return
            label = "spam"
        else:
            if has_spam:
                stats["clean_candidate_with_spam_terms"] += 1
                return
            label = "clean"
        capped = text[:MAX_TEXT_CHARS]
        rows.append(
            {
                "id": "real-" + hashlib.sha1(candidate.url.encode("utf-8")).hexdigest()[:12],
                "url": candidate.url,
                "site": registrable_host(candidate.url),
                "lang": detect_script(capped),
                "label": label,
                "text": capped,
                "source": "real",
            }
        )

    await asyncio.gather(*(one(c) for c in candidates))
    return _dedupe(rows, stats)


def _dedupe(rows: list[dict[str, Any]], stats: Counter[str]) -> tuple[list[dict[str, Any]], Counter[str]]:
    seen_urls: set[str] = set()
    seen_texts: set[str] = set()
    kept: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: r["url"]):
        text_key = hashlib.sha1(" ".join(row["text"].split()).encode("utf-8")).hexdigest()
        if row["url"] in seen_urls:
            stats["duplicate_url"] += 1
            continue
        if text_key in seen_texts:
            stats["duplicate_text"] += 1
            continue
        seen_urls.add(row["url"])
        seen_texts.add(text_key)
        kept.append(row)
    return kept, stats


def summarise(rows: list[dict[str, Any]], stats: Counter[str]) -> dict[str, Any]:
    return {
        "rows": len(rows),
        "per_label": dict(Counter(r["label"] for r in rows)),
        "per_language": dict(Counter(r["lang"] for r in rows)),
        "sites": len({r["site"] for r in rows}),
        "skipped": dict(stats),
    }


async def build(
    export_path: Path, *, fetch: Fetch | None = None, max_per_label: int | None = None
) -> dict[str, Any]:
    export = load_export(export_path)
    candidates, stats = collect_candidates(export)
    stats["candidates"] = len(candidates)
    rows, stats = await label_candidates(candidates, fetch, concurrency=CONCURRENCY)
    if max_per_label is not None:
        capped: list[dict[str, Any]] = []
        taken: Counter[str] = Counter()
        for row in rows:
            if taken[row["label"]] < max_per_label:
                taken[row["label"]] += 1
                capped.append(row)
        rows = capped
    return {"rows": rows, "summary": summarise(rows, stats)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/build_classifier_dataset.py")
    parser.add_argument(
        "--export", type=Path, required=True, help="JSON export of findings and indexed pages"
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--max-per-label", type=int, default=None)
    args = parser.parse_args(argv)

    result = asyncio.run(build(args.export, max_per_label=args.max_per_label))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as handle:
        for row in result["rows"]:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    print(f"wrote {len(result['rows'])} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
