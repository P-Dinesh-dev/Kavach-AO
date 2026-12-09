"""CLI: `python -m agents.campaign --dry-run --pages pages.json` prints clusters without touching the DB.

Without `--dry-run`, rebuilds `campaigns` from `spam_pages` using settings.database_url.
A pages JSON file is a list of {url, domain, title, text_excerpt, outbound_domains[, embedding]}.
If every page has an `embedding`, no model call is made.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from agents.campaign.analyst import DEFAULT_THRESHOLD, build_campaigns, infra_graph, sync_from_db


def _print_campaigns(campaigns: list[dict], graph: dict) -> None:
    for campaign in campaigns:
        print(f"[{campaign['size']} page(s)] {campaign['label']}")
        for url in campaign["page_urls"]:
            print(f"    {url}")
    print(
        f"{len(campaigns)} campaign(s); graph: {len(graph['nodes'])} node(s), {len(graph['edges'])} edge(s)"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agents.campaign")
    parser.add_argument("--dry-run", action="store_true", help="print clusters from --pages; write nothing")
    parser.add_argument("--pages", type=Path, help="JSON file with a list of page dicts (dry-run input)")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="cosine distance cut-off")
    args = parser.parse_args(argv)

    if args.dry_run:
        if args.pages is None:
            parser.error("--dry-run needs --pages FILE")
        pages = json.loads(args.pages.read_text(encoding="utf-8"))
        embeddings = [p["embedding"] for p in pages] if pages and all("embedding" in p for p in pages) else None
        llm = None
        if embeddings is None:
            from agents.core import LLM

            llm = LLM()
        campaigns = asyncio.run(
            build_campaigns(pages, llm, threshold=args.threshold, embeddings=embeddings)
        )
        _print_campaigns(campaigns, infra_graph(pages))
        return 0

    from agents.core import LLM, get_settings

    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL is not set; use --dry-run --pages FILE to try the analysis offline.", file=sys.stderr)
        return 2
    campaigns = asyncio.run(sync_from_db(settings.database_url, LLM(settings)))
    print(f"Wrote {len(campaigns)} campaign(s) to the database.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
