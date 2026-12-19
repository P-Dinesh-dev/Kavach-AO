# Testing Kavach

Every automated test runs offline: no internet, no browser, no model provider. Model calls are replaced by
`FakeLLM`, HTTP is faked (respx, or a loopback lab server), and the store is `MemoryStore`. Nothing in the
suite reads `.env`.

## One command

```bash
scripts/test.sh             # Git Bash, Linux, macOS
```
```powershell
.\scripts\test.ps1          # PowerShell
```

This runs:

1. `pytest --cov --cov-report=term --cov-report=html:reports/coverage --cov-report=xml:reports/coverage.xml`
   over `tests/`. The default selection (`addopts` in `pyproject.toml`) skips tests marked `network` or `docker`.
2. `pnpm exec tsc --noEmit` in `apps/web`, when `apps/web/node_modules` and pnpm exist. Otherwise it prints SKIPPED.

Exit status is non-zero when a test fails, when coverage is under 60 % (`fail_under` in `[tool.coverage.report]`),
or when the type check fails. Options: `--no-web` (Python only), and extra pytest arguments (`-k rbac`). With extra
arguments, coverage is measured on a subset, so the 60 % gate may fail. That is expected.

Interpreter: on the Windows PC the script runs through `scripts/py` (Avast blocks the venv launcher). Elsewhere it
runs `python3` or `python` from PATH. Set `KAVACH_PYTHON` to choose another interpreter.

## Coverage

Settings live in `pyproject.toml`:

- `[tool.coverage.run]`: `source = agents, tools, apps/api/kavach_api, evals`, branch coverage on. Tests, `v1` folders,
  migrations and caches are omitted. `mcp_server` is not in the measured source.
- `[tool.coverage.report]`: `show_missing`, `skip_covered` (only files with gaps are listed), `fail_under = 60`.

Coverage counts every Python file in those packages, including modules no test imports, so a package with little
test coverage pulls the total down. Read `reports/coverage/index.html` to see which files.

## What each layer covers

| Layer | Where | What it proves |
|---|---|---|
| Unit | `tests/core`, `tests/tools`, `tests/chameleon`, `tests/hunter`, ... | One agent or tool at a time, with fake HTTP (respx) and `FakeLLM` |
| API | `tests/api` | Routes, WebSocket, roles, rate limits, audit log, orchestrator behaviour, with fake agents (`build_registry` in `tests/api/conftest.py`) |
| End-to-end | `tests/e2e/test_main_flow_e2e.py` | The main flow through the real FastAPI app and the real orchestrator (below) |
| Type check | `apps/web` (`tsc --noEmit`) | The dashboard compiles with strict TypeScript |

### The end-to-end test

`tests/e2e/test_main_flow_e2e.py` runs in about 15 seconds:

1. `lab/server.py` is loaded from its file and served on a free loopback port, in-process (`ThreadingHTTPServer`).
   It cloaks: Googlebot gets the spam page, a desktop visitor gets the clean homepage.
2. An analyst logs in through `POST /api/auth/login`, then starts a scan of the lab with `POST /api/scans`.
3. The scan runs through the real LangGraph orchestrator. Chameleon is the real agent (HTTP only, no browser).
   Translator is real too (report, verdict, Telugu via `FakeLLM`). Three agents are stand-ins because they need the
   network or fetch the site themselves: Librarian (search), Locksmith (DNS, certificate logs) and Pathfinder (home
   page fetch). Victim Simulator is skipped by the orchestrator when there is no live desktop.
4. The test checks: a `cloaking` finding from `chameleon` whose Googlebot view has casino spam terms and whose desktop
   view has none; a red verdict; a report folder on disk; the event stream ending with status `done`.
5. An analyst gets `403` on `GET /api/audit`. An admin finds the `start_scan` entry for that scan in the audit log,
   with the analyst's name.

Runtime settings used by the test: `ALLOW_LAB_TARGETS=true` (so the loopback lab is a valid target),
`PER_DOMAIN_MIN_INTERVAL_S=0` (no politeness delay, since the lab is local), and bcrypt cost 4.

## Scan time: `scripts/perf_scan.py`

The requirement is that a scan finishes in under 2 minutes. This script measures it on a running API:

```bash
KAVACH_API=http://127.0.0.1:8001 KAVACH_TOKEN=<session token> python scripts/perf_scan.py \
    --targets-file targets.txt --budget 120 --out reports/perf.json
```

It runs the scans one after another, starts the clock at `POST /api/scans`, and stops it when the scan leaves
`running`. It prints p50, p95 and max, marks each scan against the budget, and writes `reports/perf.json`. A scan
passes when it finished with status `done` in under the budget. The token is never printed or written to the report.

Run it against a local API that you control. Each scan uses search quota and model calls.

## Building the submission

Two offline helpers (Python standard library only) live in `scripts/`:

```bash
bash scripts/py scripts/requirements_check.py                                   # scorecard for R1-R5 and NFR
bash scripts/py scripts/requirements_check.py --markdown docs/evidence/SCORECARD.md
bash scripts/py scripts/make_submission.py --dry-run                            # scan only, writes nothing
bash scripts/py scripts/make_submission.py --docs-pdf path/to/docs.pdf
```

- `requirements_check.py` looks at files only: code paths exist, tests are named, committed reports meet their
  targets (classifier precision and recall, Lighthouse, Quick scan time, locale key parity, coverage gate, secret
  patterns in tracked files). It prints PASS, PARTIAL or FAIL per requirement with the evidence path and exits 1 if
  any requirement is FAIL. It does not run the tests; `scripts/test.sh` does.
- `make_submission.py` writes `submission/HWA26-9NWF_code.zip`: every tracked file plus the whole `.git` folder, without
  dependencies, caches, generated data, `reports/`, env files (except `.env.example`), `*.pem`, `*.key`. First it scans
  every file for secret-looking strings and for forbidden words (`--forbid a,b` or the `KAVACH_FORBID_WORDS`
  environment variable); a hit aborts with a list and writes no zip. Inside `.git` only plain-text files are scanned.
  `--docs-pdf` copies the documentation PDF to `submission/HWA26-9NWF_docs.pdf`. `submission/` is git-ignored.
- Tests: `bash scripts/py -m pytest -q tests/scripts`.

## Adding tests

- Put a new file in the folder of the package it tests. Test file names must be unique across `tests/` because
  `tests/` has no packages (except `tests/api`).
- Fixtures in `tests/api/conftest.py` are not visible to other folders. Copy what you need, as the e2e test does.
- Mock HTTP with respx, never the live network. Never mark a test `network` unless it truly needs the internet.
- Keep the new tests quick. The whole suite should stay well under a few minutes.
