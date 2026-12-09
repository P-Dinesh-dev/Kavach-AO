# Kavach

Multi-agent detection of hacked Indian official websites (gambling/SEO spam injection, cloaking,
redirect hijacks, hijacked subdomains, look-alike domains), with plain-language reports for site
administrators in English and Telugu.

```
Hunter ──► suspects ──► Chameleon (3 visitor views, live browser) ┐
                        Librarian (indexed spam, planted owners)  ├─► Translator ─► verdict + report + CERT-In pack
                        Locksmith (subdomains, DNS, software)     ┘
```

See `CONTRACT.md` for the agent contract and `HANDOVER.md` for infrastructure.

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

## Running on this PC

Avast blocks uv's venv launcher (`.venv\Scripts\python.exe`), so Python runs through a wrapper that
uses the trusted base interpreter with the project's packages:

```bash
scripts/py -m pytest -q                                   # tests (Git Bash)
.venv/Scripts/ruff.exe check .                            # lint
```
```powershell
.\scripts\py.ps1 -m pytest -q                             # same, PowerShell
```

Live desktops and the lab run on the remote Docker host (friend's laptop). Open the tunnel first:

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
