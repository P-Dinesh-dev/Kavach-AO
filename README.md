# Kavach

Multi-agent detection of hacked Indian official websites (gambling/SEO spam injection, cloaking,
redirect hijacks, hijacked subdomains, look-alike domains), with plain-language reports for site
administrators in English and Telugu.

```
Hunter ──► suspects ──► Chameleon (3 visitor views, live browser) ┐
                        Librarian (indexed spam, planted owners)  ├─► Translator ─► verdict + report + CERT-In pack
                        Locksmith (subdomains, DNS, software)     ┘
```

Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Agent contract: `CONTRACT.md`. Infrastructure: `HANDOVER.md`
and `infra/README.md`.

## Quick start

Needs Python 3.14+ (or [uv](https://docs.astral.sh/uv/)), Node.js 20+ and pnpm. Docker is optional.

```bash
scripts/setup.sh                   # checks the tools, creates .env from .env.example, installs everything
scripts/test.sh                    # every offline test, with coverage (must reach 60 %)
```
```powershell
.\scripts\setup.ps1                # same, PowerShell
.\scripts\test.ps1                 # same tests, PowerShell
```

Then run the API and the dashboard:

```bash
uv run python -m apps.api.kavach_api.cli serve --port 8001
NEXT_PUBLIC_API_URL=http://localhost:8001 pnpm --dir apps/web dev     # http://localhost:3000
```

Full local stack (lab site, Redis, live desktops, API) with Docker: `docker compose --profile full up -d --build`.
`docker-compose.yml` publishes the lab, Redis and the desktops on `127.0.0.1`, but **not the API**: to reach the API
from the dashboard, run it locally as above, or add a `ports:` entry for the `api` service.

`setup` only creates `.env` if it is missing. Fill in the keys you use (see below). Never commit `.env`.

## Scan modes

| Mode | How | What it does | Measured (live API) |
|---|---|---|---|
| **Deep** (default) | Scan page "Deep scan", or `POST /api/scans {"target": ..., "mode": "deep"}` | Every check with full time limits: all inner pages and sitemap entries, vulnerability lookups, the AI-written report | p50 144 s |
| **Quick** | Scan page "Quick scan", or `"mode": "quick"` | The same agents with budgets that keep the whole scan under 2 minutes; every shortcut is stated in the findings | 5 of 5 under 2 min (p50 94 s, max 107 s) |

Details and commands: [`docs/evidence/SCAN_TIME.md`](docs/evidence/SCAN_TIME.md).

## For reviewers

| Document | What it shows |
|---|---|
| [`EVIDENCE.md`](EVIDENCE.md) | Start here. Every requirement (R1-R5, NFR) mapped to code, tests, screenshot, video time and measured result; 3 commands to verify |
| [`docs/PROJECT_REPORT.md`](docs/PROJECT_REPORT.md) | The full project report (source of the PDF): problem, what is new, architecture, each requirement with screenshots, security, limits, feasibility, impact |
| [`docs/FEASIBILITY.md`](docs/FEASIBILITY.md), [`docs/FUTURE_SCOPE.md`](docs/FUTURE_SCOPE.md), [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) | Cost per month and per scan, scaling and deployment path; roadmap; known limits with mitigations |
| [`docs/COMPARISON.md`](docs/COMPARISON.md) | Kavach next to Google Safe Browsing, VirusTotal, Sucuri SiteCheck and Search Console |
| [`docs/adr/`](docs/adr/) | Six architecture decision records: multi-agent graph, passive-only, hosted LLMs with fallback, three-view detection, Deep and Quick modes, classifier cascade |
| [`docs/TRACEABILITY.md`](docs/TRACEABILITY.md) | Every Phase-2 requirement (R1-R5, NFR) with an honest status word |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System diagram, scan flow, every agent |
| [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md), [`docs/DATA_CARD.md`](docs/DATA_CARD.md), [`docs/EVALUATION_CLASSIFIER.md`](docs/EVALUATION_CLASSIFIER.md) | Classifier: precision 0.922 / recall 0.940 on 100 held-out real pages, with confidence intervals and every error reviewed |
| [`docs/evidence/LIGHTHOUSE.md`](docs/evidence/LIGHTHOUSE.md) | Accessibility on all 15 screens at 360 px |
| [`SECURITY.md`](SECURITY.md), [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md), [`docs/ETHICS.md`](docs/ETHICS.md) | Roles, rate limits, audit log, SSRF guard, passive-only rules |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | The 5-minute demo, click by click |

## Environment variables

All settings come from the environment or `.env` (read by `agents/core/settings.py`). Every name, with a safe
blank or default value, is in [`.env.example`](.env.example). "Required" means needed for the feature to work,
not for the tests (the tests read no `.env` at all).

| Name | Required? | Purpose |
|---|---|---|
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` | At least one for real scans | Hosted model providers (LiteLLM). Fallback order: Groq, Gemini, OpenRouter |
| `PAID_MODEL_API_KEY`, `PAID_MODEL_NAME` | No | Optional paid backup model |
| `MODEL_FAST`, `MODEL_STRONG`, `MODEL_FALLBACKS`, `EMBEDDING_MODEL` | No (defaults) | LiteLLM model ids for the fast tier, strong tier, fallbacks and embeddings |
| `SERPAPI_API_KEY`, `BRAVE_API_KEY` | No | Search for Librarian and the Hunter. Without them, those steps report "retry later" |
| `SARVAM_API_KEY` | No | Telugu translation. Without it, the model translates |
| `GOOGLE_SAFE_BROWSING_API_KEY` | No | Citizen link check |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | No | Alerts and the Telegram link-check bot |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `DATABASE_URL` | No (blank = in-memory store) | Postgres for scans, findings, evidence and the watchlist |
| `KAVACH_ACCESS_KEY`, `KAVACH_SECRET` | Yes for a public deployment | Shared access key (gives admin) and the secret that signs sessions and media tickets. Blank = no login (local only) |
| `KAVACH_ADMIN_USER`, `KAVACH_ADMIN_PASSWORD` | Optional | Admin account, created at startup if the username does not exist (passwords: at least 10 characters) |
| `KAVACH_ANALYST_USER`, `KAVACH_ANALYST_PASSWORD` | Optional | Analyst account: scans and reads, no admin routes |
| `BROWSER_WS_ENDPOINTS`, `NOVNC_URLS` | No (defaults) | Live desktops: Playwright websockets and noVNC URLs, one per desktop. Blank desktops = HTTP-only scans |
| `BROWSER_URL_ALIASES` | No | Maps a tunnel address to a name on the remote Docker network (for the lab) |
| `ALLOW_LAB_TARGETS` | No (default `false`) | Allows loopback, private and `*.test` targets (the lab). Never on a public deployment |
| `HUMAN_TYPING_DELAY_MS`, `HUMAN_MOUSE_STEPS` | No (defaults) | Timing of the live browser |
| `FETCH_WORKERS`, `FETCH_WORKER_TOKEN` | No | Remote fetch workers for cross-region checks, and the token they check |
| `FASTFETCH_URL` | No | Go high-speed fetcher. Blank = Python fetcher |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | No | Tracing. Blank keys = no tracing |
| `PER_DOMAIN_MIN_INTERVAL_S`, `HTTP_TIMEOUT_S` | No (defaults 2.0, 20.0) | Politeness gap between requests to one site, and HTTP timeout |
| `AGENT_MAX_STEPS`, `AGENT_TIME_LIMIT_S` | No (defaults 40, 240) | Step and time budget per agent |
| `KAVACH_HUNT_CONFIRM_LIMIT` | No (default 6) | Suspect sites a hunt or sweep checks live |
| `KAVACH_PII_GUARD`, `KAVACH_PII_RESTORE` | No (default `true`) | Mask Indian personal details before text reaches a hosted model, then restore them. Keep `true` |
| `KAVACH_USD_INR` | No (default 85) | Exchange rate for the cost display |
| `DATA_DIR`, `REDIS_URL`, `API_CORS_ORIGINS` | No (defaults) | Evidence, reports and cache folder (default `<repo>/data`), Redis, dashboard origins |
| `KAVACH_SCHEDULER`, `KAVACH_RECHECK_S` | No | Set `KAVACH_SCHEDULER=1` to re-check the watchlist in the background, every `KAVACH_RECHECK_S` seconds (default 21600) |
| `KAVACH_TELUGU_FONT` | No | Telugu font for PDF reports |
| `NEXT_PUBLIC_API_URL` | Dashboard only | API address the dashboard calls (default `http://localhost:8001`) |
| `KAVACH_PYTHON` | No | Interpreter used by `scripts/test.sh`, `scripts/py` and `scripts/test.ps1` |
| `KAVACH_API`, `KAVACH_TOKEN` | For `scripts/perf_scan.py` only | API address and a session token. The token is never printed |

## Tests

One command runs the whole offline suite with coverage and fails under 60 %:

```bash
scripts/test.sh                        # Git Bash / Linux / macOS
```
```powershell
.\scripts\test.ps1                     # PowerShell
```

It runs `pytest --cov --cov-report=term --cov-report=html:reports/coverage --cov-report=xml:reports/coverage.xml`,
then `pnpm exec tsc --noEmit` in `apps/web` when the dashboard packages are installed. Extra arguments go to pytest
(`scripts/test.sh -k rbac`). `--no-web` skips the type check. Reports: `reports/coverage/index.html` and
`reports/coverage.xml`. Coverage settings are in `[tool.coverage.*]` in `pyproject.toml`.

Current total: **87.6 %** line and branch coverage over the measured packages (`fail_under = 60`), 1,009 tests passing.

The end-to-end test (the main flow through the real FastAPI app, about 15 s, offline) is one of the suite:

```bash
scripts/py -m pytest -q tests/e2e     # on the Windows PC; elsewhere: python -m pytest -q tests/e2e
```

Scan time (the requirement: a scan finishes in under 2 minutes). Run it against a local API you started yourself:

```bash
KAVACH_API=http://127.0.0.1:8001 KAVACH_TOKEN=<session token> python scripts/perf_scan.py example.gov.in other.ac.in
```

It prints p50, p95 and max, and marks each scan against the 120 s budget. It writes `reports/perf.json` and exits
with 1 if any scan was slow or failed. Each scan spends search quota and model calls.

More detail: [docs/TESTING.md](docs/TESTING.md).

## Layout

| Folder | What |
|---|---|
| `agents/core` | `Finding`/`Verdict`, event stream (`Emitter`), agent base + limits, model gateway (`LLM`), settings |
| `agents/{hunter,chameleon,librarian,locksmith,translator}` | The five core agents |
| `agents/{twin_hunter,campaign,classifier}` | Phase 4: look-alike domains, campaign clustering, distilled spam classifier |
| `tools/` | Plain-code tools: fetch, search, crt.sh, DNS, RDAP, sitemap, Common Crawl, scoring, diff, soft-404, fingerprint, **browser** |
| `apps/api` | FastAPI + WebSocket, LangGraph orchestrator, Postgres store, STIX, alerts, scheduler, CLI |
| `apps/web` | Next.js dashboard (basic UI; custom design to come) |
| `infra/desktop` | Live agent desktop image: Xvfb + headed Chromium (Playwright server) + noVNC |
| `lab/` | Replica hacked college site for demos and tests |
| `evals/` | Labelled dataset + accuracy runner |
| `mcp_server/` | MCP server (`scan_domain`, `check_link`, `get_watchlist`) |
| `agents/{victim_sim,multiregion}` | LLM-guided phone visitor; cross-region comparison via fetch workers |
| `infra/fetch-worker/` | Small fetch service to deploy in other regions (token-protected) |
| `services/fetcher-go/` | Go high-speed fetcher (`POST /fetch-batch`), used through `tools/fastfetch.py` when `FASTFETCH_URL` is set |
| `apps/telegram_bot/` | Telegram link-check bot (`python -m apps.telegram_bot`, needs `TELEGRAM_BOT_TOKEN`) |
| `extensions/chrome/` | Chrome extension (MV3): warns on watchlisted sites and look-alikes; lists are matched locally |
| `supabase/migrations` | Database schema (applied to the Supabase project) |
| `tests/` | Offline tests by package; `tests/e2e` is the end-to-end main flow |
| `scripts/` | `setup`, `test`, `perf_scan`, `py` (interpreter wrapper), deploy and tunnel helpers |

## Running on this PC

Avast blocks uv's venv launcher (`.venv\Scripts\python.exe`), so Python runs through a wrapper that
uses the trusted base interpreter with the project's packages:

```bash
scripts/test.sh                                           # the one test command (Git Bash)
scripts/py -m pytest -q tests/e2e                         # just the end-to-end test
.venv/Scripts/ruff.exe check .                            # lint
```
```powershell
.\scripts\test.ps1                                        # the one test command (PowerShell)
.\scripts\py.ps1 -m pytest -q                             # any pytest command, PowerShell
```

Live desktops and the lab run on the remote Docker host (remote Docker host). Open the tunnel first:

```bash
bash scripts/tunnel.sh            # forwards 3001-3003 (Playwright), 6081-6083 (noVNC), 8088 (lab), 6379 (redis)
```

Scan from the terminal:

```bash
scripts/py -m apps.api.kavach_api.cli scan klscollege.ac.in
scripts/py -m apps.api.kavach_api.cli hunt --max-queries 8
scripts/py -m apps.api.kavach_api.cli twins incometax.gov.in
```

API + dashboard: `.claude/launch.json` has `api` (port 8001) and `web` (port 3000) entries; or

```bash
scripts/py -m apps.api.kavach_api.cli serve --port 8001
NEXT_PUBLIC_API_URL=http://localhost:8001 pnpm --dir apps/web dev
```

**Lab demo:** set `ALLOW_LAB_TARGETS=true` and `BROWSER_URL_ALIASES=127.0.0.1:8088=lab.kavach.test:8088`,
then scan `http://127.0.0.1:8088/`. Never enable `ALLOW_LAB_TARGETS` on a public deployment.

## AI models

Hosted providers only (Groq → Gemini → OpenRouter, via LiteLLM). No local or self-hosted models.

## Safety

Passive only: public pages and public search results. No logins, scanning, exploitation or form
submission. Binaries (APK, exe, zip) are never downloaded. Hacked pages are rendered only inside the
remote browser containers. Timeouts are reported as "retry later", never "clean". The CERT-In email is
drafted, never sent.

## Search quota

SerpAPI free plan: 250 searches/month. `tools.search` caches results for 7 days and stops at 230
live calls per month. A domain scan uses 4 searches (Librarian); a hunt uses `--max-queries` (default 8).
