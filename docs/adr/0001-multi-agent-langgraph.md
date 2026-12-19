# ADR 0001: Multi-agent design on LangGraph

Status: accepted.

## Context

Finding a hacked official site needs several different checks: three visitor views, Google's index, DNS and certificates,
a phone visit, a root-cause analysis, and a report. Some run at the same time. Some need the results of the others. Some
use an AI model; most should not. A failure in one must not stop the rest.

## Decision

Build one **agent per job** and wire them in a **LangGraph** graph (`apps/api/kavach_api/orchestrator.py`,
`build_scan_graph`). Chameleon, Librarian, Locksmith and the Victim Simulator run in parallel. Pathfinder waits for all of
them. Translator writes the verdict and the report. Separate small graphs handle hunts, sweeps, look-alike searches and
root-cause traces. Every agent follows one contract (`CONTRACT.md`, `agents/core/base.py`): it returns `Finding` objects,
emits events, and runs under `run_with_limits` (step and time budgets). Agents are loaded lazily
(`apps/api/kavach_api/registry.py`). Deterministic work (fetching, diffing, scoring) lives in plain-code `tools/`, not in prompts.

## Alternatives considered

| Option | Why not |
|---|---|
| One large prompt or one agent with many tools | Hard to test, hard to time-limit, one failure ends the scan, and the live dashboard cannot show who is doing what |
| A task queue with hand-written workers | Works, but we would rebuild parallel branches, joins and state passing that LangGraph provides |
| Fully free-form agent loops | Unpredictable cost and time. A scan must finish in 2 minutes in Quick mode |

## Consequences

- Each agent is tested alone (`tests/chameleon`, `tests/librarian`, `tests/locksmith`, `tests/pathfinder`, `tests/translator`) and together (`tests/e2e/test_main_flow_e2e.py`).
- The live "agent theatre" is natural: every agent emits the same event type (`agents/core/events.py`, `AgentTheatre.tsx`).
- A broken agent is unavailable, not fatal. A timeout becomes `retry_later`, never "clean".
- Cost: more moving parts than one script, and a graph library to keep up to date.
