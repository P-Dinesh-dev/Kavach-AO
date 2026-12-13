# Kavach build contract

Every builder reads this first. The code in `agents/core/` and `tools/models.py` is **frozen**: import it, never edit it. If you think it needs a change, write the request in your final report.

## Ground rules (all builders)

- Python 3.15 (3.14 compatible). `from __future__ import annotations`. Async everywhere (`httpx.AsyncClient`, `asyncio`).
- **Never** read, print or edit `.env`. Get config only from `agents.core.get_settings()`.
- **Never** run `git`, deploy anything, or create cloud resources.
- **Stay inside your own folders** (listed in your brief). Shared files are frozen.
- **Safety (passive only):** public pages and public search results only. No logins, no port scans, no brute force, no exploitation, no form submission on target sites. Never download binaries (APK, exe, zip): `tools.http.fetch` refuses them. Never follow gambling links beyond recording their URL/domain.
- Hacked pages are rendered **only** in the remote browser desktops (`tools.browser`), never in a local browser. Plain HTTP fetches of HTML text are allowed locally.
- A timeout or network error is **never** "clean": return kind `retry_later`.
- Before calling a page infected, rule out soft-404 (`tools.soft404.check`).
- Tests: `pytest` in `tests/<your_area>/`, using `respx` for HTTP mocks and `agents.core.FakeLLM` for models. Tests must pass with **no network**. Mark live tests `@pytest.mark.network`.
- Run tools with: `uv run pytest tests/<area> -q` and `uv run ruff check <your folders>`.

## Core API (frozen) — `agents/core`

```python
from agents.core import Finding, Verdict, Emitter, Event, MemorySink, null_emitter, \
    Agent, AgentContext, BaseAgent, run_with_limits, LLM, FakeLLM, LLMError, get_settings
```

- `Finding(agent, kind, severity 0-100, summary, evidence: list[str], url=None, data={})`
- `Emitter` methods: `step(msg, **data)`, `status(state)`, `tool_call(tool, **args)`, `tool_result(tool, ok, summary)`, `finding(f)`, `screenshot(path, label, profile)`, `error(msg)`, `emit(type, msg, **data)`; `child(agent_name)`.
- `BaseAgent(ctx)`: subclass, set `name`, implement `async run(target, emit) -> list[Finding]`; call `await self.step(emit, "…")` for every visible step (budget enforced). `self.llm`, `self.settings`, `self.ctx.browser` (may be `None` → degrade to HTTP-only and say so in a step).
- `LLM.judge(system, user, Schema, tier="fast"|"strong", purpose="…", emit=emit) -> Schema` (validated Pydantic). Raises `LLMError`; catch it and fall back to rule-based output.
- `LLM.stream(system, user, tier="strong")` → async iterator of text. `LLM.embed(texts) -> list[list[float]]` (768-d).
- Event types: see `agents/core/events.py` `EventType`.

## Tools (owner: tools builder) — `tools/`

All return the models in `tools/models.py`. All network calls: timeout from settings, 2 retries with backoff, per-domain throttle, and **never raise on network errors** (put the error in the result's `error` field). Cache slow/quota'd lookups as JSON under `settings.cache_dir/<tool>/`.

| Module | Signature |
|---|---|
| `tools/http.py` | `PROFILES: dict[Profile, dict]` (headers incl. UA; `mobile_google` = Android Chrome UA + `Referer: https://www.google.com/`); `async fetch(url, profile="desktop", *, follow=True, timeout=None) -> FetchResult` (records every redirect hop incl. `<meta refresh>` and simple `location.href=` JS as hops with `via`; refuses binary content types → `blocked_download=True`; caps body at 3 MB); `async fetch_all_profiles(url) -> dict[Profile, FetchResult]`; `class DomainThrottle` |
| `tools/search.py` | `async serp_search(query, num=10, *, page=0) -> list[SearchResult]` (SerpAPI Google, `gl=in`; parse rich snippets into `extra`; disk-cache 7 days; returns `[]` without key); `async brave_search(query, num=10) -> list[SearchResult]` (only if key); `async search(query, num=10) -> list[SearchResult]` (combines available sources, de-dups by URL); `async site_search(domain, terms: list[str], num=20) -> list[SearchResult]` (builds `site:domain (t1 OR t2 …)`) |
| `tools/crtsh.py` | `async cert_names(domain) -> list[CertName]` (crt.sh JSON `?q=%25.domain&output=json`, de-dup, cache 1 day, 60 s timeout) |
| `tools/dns.py` | `async resolve(name) -> DnsInfo` (dnspython async resolver; NXDOMAIN → `nxdomain=True`); `async resolve_many(names, concurrency=10) -> list[DnsInfo]` |
| `tools/rdap.py` | `async rdap(domain) -> RdapInfo` (rdap.org bootstrap; compute `age_days`) |
| `tools/sitemap.py` | `async sweep(domain, max_urls=500) -> SweepResult` (robots.txt + sitemaps incl. index sitemaps, fetched as googlebot; flag URLs via `scoring.url_score`) |
| `tools/scoring.py` | `SPAM_TERMS` (Indonesian: gacor, togel, maxwin, situs slot, slot88, toto…; Indian: rummy, satta, matka, teen patti, aviator, dpboss, casino, betting, "real money", APK, "App Store", "Apps on Google Play"…); `spam_terms(text) -> list[str]`; `url_score(url) -> Score`; `suspicion_score(title, snippet, url, extra=None) -> Score` (plan's rules: gambling words, app-store rating on official domain e.g. "Free · Android · Game", money words, odd paths, unrelated department); `is_official(domain) -> bool` (suffixes .gov.in .nic.in .ac.in .edu.in .res.in and `gov.in`/`nic.in` subdomains) |
| `tools/diff.py` | `visible_text(html) -> str`; `outbound_domains(html, base_url) -> list[str]`; `hidden_spam_blocks(html) -> list[str]` (elements positioned off-screen e.g. `left:-9999px`, `display:none` containing spam terms/links); `compare(a: FetchResult, b: FetchResult) -> DiffResult` |
| `tools/soft404.py` | `async check(domain, profile="googlebot") -> Soft404Result` (random made-up path) |
| `tools/fingerprint.py` | `async fingerprint(url) -> Fingerprint` (headers, meta generator, asset paths like `/wp-content/`, `/media/jui/`, `/sites/default/`; version from `?ver=` / generator; **passive**: homepage + at most `readme.html`/`CHANGELOG.txt` HEAD-or-GET) |
| `tools/commoncrawl.py` | `async cc_search(domain_pattern, limit=200) -> list[SearchResult]` (index.commoncrawl.org CDX API, latest collection, filter URLs by `scoring.url_score`) |
| `tools/browser.py` | see below (owner: browser builder) |

## Browser desktops (owner: browser builder) — `tools/browser.py`, `infra/desktop/`

Each live desktop = one Docker container on the remote Docker host: Xvfb + window manager + **headed** Chromium launched by `playwright run-server` (Playwright **1.50.0**, base image `mcr.microsoft.com/playwright:v1.50.0-noble`, already cached on the host) + x11vnc + noVNC (view-only). Ports per desktop *n*: Playwright `300n`, noVNC `608n`. The backend reaches them through an SSH tunnel (`scripts/tunnel.ps1`), so code always uses `settings.ws_endpoints[i]` / `settings.novnc[i]`.

```python
class BrowserPool:
    def __init__(self, settings): ...
    async def available(self) -> bool             # any endpoint reachable (2 s)
    @asynccontextmanager
    async def session(self, agent: str, emit: Emitter, profile: Profile = "desktop") -> AsyncIterator[BrowserSession]
        # leases a free desktop (waits if all busy), emits "desktop" event {desktop_id, novnc_url},
        # connects with playwright.chromium.connect(ws), new context with the profile's UA/viewport/
        # referer (mobile_google = Pixel-like viewport, is_mobile, has_touch), releases on exit.

class BrowserSession:
    profile: Profile
    async def goto(self, url, wait="networkidle", timeout_ms=30000) -> list[Hop]   # all hops incl. JS redirects (via="browser")
    async def screenshot(self, label: str) -> str      # saves PNG under settings.evidence_dir/<scan_id>/, emits "screenshot", returns path
    async def move_to(self, x, y)                      # human-like eased path, settings.human_mouse_steps, emits "cursor" events (throttled)
    async def click(self, selector)                    # move_to element centre, then click, emits "click"
    async def type(self, selector, text)               # per-key delay settings.human_typing_delay_ms, emits "type"
    async def scroll(self, dy)
    async def html(self) -> str
    async def title(self) -> str
    @property url -> str
```

Agents must also work when `ctx.browser is None` or `await browser.available()` is False: use `tools.http` only and emit a step saying the live desktop is offline.

## Agents (owner: agent builders) — `agents/<name>/agent.py`

Each exports `class <Name>Agent(BaseAgent)` with `name = "<name>"`. LLM prompts live in `agents/<name>/prompts.py`; LLM output schemas are Pydantic models in the same folder.

| Agent | `target` | Must produce |
|---|---|---|
| Hunter | a query seed string, `""` = default seeds | `suspect_url` findings (severity = suspicion score after AI judge), `data={"source","score","reasons","query"}`, ranked high→low. Also exposes `async hunt(seeds, emit, max_queries) -> list[Finding]` and `async validate_sources(known_urls, emit) -> dict[source, hit_rate]` (day-one validation test). |
| Chameleon | a URL | fetch as 3 profiles (http), soft-404 check, `compare()`, hidden spam blocks; if browser available: open URL in a live desktop per profile, screenshot each; AI judge on the diff: cloaking? → `cloaking` / `injected_spam` / `redirect_hijack` / `clean` / `retry_later`; evidence = screenshot paths + redirect chains (as text) |
| Librarian | a domain | `site_search` with spam terms; AI judge per result batch; `indexed_spam` findings; ownership tokens: TXT `google-site-verification=` count + verification HTML files found via search (`googleXXXX.html`) → `ownership_token`; outbound spam domains in `data["outbound"]` (link farm → next victims) |
| Locksmith | a domain | `cert_names` → gambling-style names (`suspicious_subdomain`); `resolve_many` → CNAME pointing at unclaimed hosts (e.g. `*.github.io`, `*.azurewebsites.net`, `*.herokuapp.com`, `*.s3.amazonaws.com` with NXDOMAIN/404 signature) → `dangling_subdomain`; `fingerprint` → `outdated_software`; AI ranks likely entry points → `entry_point` |
| Translator | JSON string of `{"target", "findings":[...]}` | risk score (rule-based, `agents/translator/risk.py: risk_score(findings) -> Verdict`), streams the English explanation via `emit.emit("report_chunk", text=...)`, Telugu version (Sarvam if key, else LLM translate), HTML report (Jinja2) + PDF (`weasyprint` if importable, else skip and say so); one `report` finding with `evidence=[html_path, pdf_path?]`, `data={"en": str, "te": str, "verdict": ...}` |

## Orchestrator & API (owner: API builder) — `agents/core/` is frozen, so the orchestrator lives in `apps/api/kavach_api/`

- `orchestrator.py`: LangGraph `StateGraph`: `scan(domain_or_url)` → [chameleon(url), librarian(domain), locksmith(domain)] **in parallel** → translator → verdict. `hunt(seeds)` → hunter → top N suspects → chameleon each (confirmation). Each node uses `run_with_limits`.
- Sinks: WebSocket broadcaster, replay recorder (`settings.replay_dir/<scan_id>.jsonl`), Postgres (`scan_events`, `scans`, `findings`, `evidence`, `watchlist` when level == red).
- `store.py`: `Store` protocol + `PgStore` (asyncpg, `settings.database_url`, `statement_cache_size=0` for the pooler) + `MemoryStore` (tests / no DB).
- HTTP API (FastAPI, prefix `/api`):
  - `POST /api/scans {target}` → `{scan_id}` (runs in background) · `GET /api/scans` · `GET /api/scans/{id}` (scan + findings + verdict)
  - `GET /api/scans/{id}/events` (replay) · `WS /api/ws/scans/{id}` (live events; on connect, first send backlog)
  - `POST /api/hunts {seeds?, max_queries?}` → `{scan_id}`
  - `GET /api/watchlist` · `GET /api/stats` (counts by state/sector, no names of unreported sites)
  - `GET /api/desktops` → `[{id, novnc_url, busy, agent}]`
  - `GET /api/evidence/{path}` (serves files under evidence dir only; path traversal blocked)
  - `GET /api/reports/{scan_id}.pdf|.html`
  - `GET /api/stix/{scan_id}` (STIX 2.1 bundle)
  - `GET /api/health`
  - Round 13 (all JSON, behind the auth middleware; domains in paths are checked with `normalize_target`, 400 when bad):
    - `POST /api/watchlist/{domain}/reported` `{reported, date?: YYYY-MM-DD, note?}` -> watchlist row; 404 if not on the watchlist
    - `POST /api/watchlist/{domain}/recheck` -> `{scan_id}` (a normal full scan); 404 if not on the watchlist
    - `GET /api/domains/{domain}/ownership` -> `{domain, verified, record_name, record_value, token}`; creates the token once
    - `POST /api/domains/{domain}/ownership/verify` -> `{domain, verified, found, detail}`; looks up the TXT record `_kavach-verify.<domain>` (8 s limit); 400 if no token yet
    - `POST /api/twins` `{domain}` -> `{scan_id}` (scan kind `twins`, runs `run_twins`)
    - `GET /api/campaigns` -> `{campaigns, graph: {nodes, edges}, generated_at}` (computed from confirmed findings by `campaigns.build_campaigns`, no LLM)
    - `POST /api/sweeps` `{domains?: str[] (max 200), limit?: 1..500, default 40}` -> `{scan_id}` (scan kind `sweep`, runs `run_sweep`; hosts that are new and confirmed get full scans queued, as for hunts)
- `cli.py`: `kavach scan <target>`, `kavach hunt`, `kavach serve`, printing events to the terminal.

## Dashboard (owner: web builder) — `apps/web/`

Next.js (App Router, TypeScript, Tailwind). **Basic UI only** (custom UI comes later): clear layout, no heavy styling. `NEXT_PUBLIC_API_URL` (default `http://localhost:8001`). Pages: `/` Hunt (start hunt, list of suspects), `/scan` (enter target → starts scan → redirects to theatre), `/scan/[id]` **Agent theatre** (one tile per agent: noVNC `<iframe>` from the `desktop` event if present, else latest screenshot; status badge; live feed of all events; evidence tray of screenshots; findings list; report text streaming from `report_chunk`), `/scan/[id]/verdict` (verdict, three-truths screenshots side by side, findings, links to PDF/HTML/STIX), `/watchlist`, `/replay/[id]` (replays `/events` with original timing, speed 1×/4×).

## Other folders

- `lab/` (browser builder): replica hacked college site, served by a tiny Python/nginx container: normal page for desktop visitors, gambling spam for Googlebot (cloaking), JS redirect for mobile visitors arriving from Google, a hidden `div` link farm, a soft-404 page, and `/sitemap-spam.xml`. Fixed fake names only (e.g. "Sri Venkateswara Demo College", `lab.kavach.test`).
- `evals/` (evals builder): `evals/dataset.jsonl` (labelled URLs: from HANDOVER §5 + lab), `evals/run.py` computing precision/recall/false-alarm, optional Langfuse dataset upload.
- `mcp_server/` (platform builder): MCP server (`mcp` SDK, FastMCP) with `scan_domain`, `check_link`, `get_watchlist` calling the API.
- `.github/workflows/ci.yml`: ruff, mypy (non-blocking), pytest, web build.
