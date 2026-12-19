# ADR 0005: Deep and Quick scan modes

Status: accepted.

## Context

A requirement says a scan must finish in under 2 minutes. A full scan (all inner pages and sitemap entries, vulnerability
lookups, the AI-written report) measured p50 144 s and max 175 s on the live API. Cutting those checks for everyone would
lower quality for the real work of finding and disclosing hacked sites.

## Decision

Offer two modes (`POST /api/scans`, body `mode`: `"deep"` or `"quick"`; a choice on the Scan page):

- **Deep** (default): every check with the original limits.
- **Quick**: the same agents with budgets that keep the whole scan under 2 minutes: fewer inner pages, shorter lookups,
  the template report when the model is slow. Every shortcut is written into the findings so nobody mistakes it for a full result.

Budgets are set in `agents/core/base.py` (`scan_budget`) and passed through `apps/api/kavach_api/orchestrator.py` (`run_scan(mode=)`).
Time was measured with `scripts/perf_scan.py --mode` and recorded in `docs/evidence/SCAN_TIME.md`.

## Alternatives considered

| Option | Why not |
|---|---|
| One mode, trimmed to 2 minutes | Weaker evidence in every case |
| One mode, full depth, miss the requirement | Fails the stated time requirement |
| A coverage shortcut that skips checks silently in Quick | Hides what was skipped. Deep deliberately keeps the original strict rules, with no coverage shortcut and no cap on AI judging |

## Consequences

- Quick: 5 of 5 under 2 minutes (54, 73, 94, 100, 107 s; p50 94 s). Deep: p50 144 s, max 175 s.
- The 2-minute requirement is met in Quick mode only. We say so everywhere (`docs/LIMITATIONS.md`, item 2).
- A Quick result can be amber where Deep would be red. Users who need certainty rerun in Deep.
- Two code paths to test; both are covered by the suite.
