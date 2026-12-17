# Kavach — Setup Handover

**Setup session:** 6–9 December 2026 · **Build sessions:** 9–13 December 2026
**Status (13 Dec 2026, evening):** Live in the cloud. Phases 1–2 done; Phases 3–5 mostly done (13 Dec build round below); Phase 6 not started. **§6 is the full list of what is left.**
**Plan document:** `C:\Users\Master Dragoo\Downloads\Kavach Software Plan.md` (Dec 5, 2026)

> This file contains no secrets. All keys and passwords live only in `.env` / `.env.cloud`, which are git-ignored and never committed.

---

## 0. Build status

### Cloud (since 12 Dec 2026)

| Piece | Where | Notes |
|---|---|---|
| API, agents, live desktops, Redis, Caddy, Go fetcher | Azure VM `kavach-vm` (resource group `KAVACH-RG`, **B2as_v2**, Central India), SSH alias `kavach-cloud`, `https://kavach-ao.centralindia.cloudapp.azure.com` | Docker Compose (`docker-compose.cloud.yml`) in `/opt/kavach`; env file `/opt/kavach/.env`. **Auto-shutdown daily at 19:30 UTC (1:00 AM IST)**; start it with `az vm start -n kavach-vm -g KAVACH-RG` (ask the user first: it bills about $0.09/hour while on). |
| Dashboard | Vercel, `https://kavach-ao.vercel.app` | Deploy with `vercel --prod --yes` from `apps/web`. Login needs the access key (only the user types it). |
| Database | Supabase `Kavach-AO` (Mumbai) | Migrations applied; scans, findings, evidence and watchlist stored there. |
| Code | GitHub `P-Dinesh-dev/Kavach-AO`, `main` | CI green. Deploy the backend with `bash scripts/deploy-cloud.sh kavach-cloud` (ships committed code only). |

The friend's laptop (`mokshith-pc`) is **no longer needed**; everything runs on Azure.

**Running work on the VM:** one-off scripts go into `~/jobs/`, are copied into `kavach-api-1` with `docker cp`, and run with `docker exec -w /app`. Mint an API token inside the container with `Auth(settings.kavach_access_key, settings.kavach_secret).issue("session", seconds)`; never type the access key anywhere. Long jobs run in their own container (`docker run -d --network kavach_default --env-file /opt/kavach/.env ... kavach-api`) so a deploy does not kill them.

### 14 Dec live tests (cloud), fixes and results

Everything from the 13 and 14 Dec rounds was tested on the cloud against real sites. Search quota used: ~11 (one re-scan,
one 8-search hunt). Test runs show in the scan history as "test run".

**Passed:**
- Sitemap sweep: two runs (auto-picked sites; the 18 watchlist sites). Reads sitemaps, flags, confirms with Chameleon, saves.
- Hunt with 6 live checks; crt.sh step 45 s (was 2 min 16 s), skipped 2 slow domains and said so.
- Re-check now (full scan of pupexamination: red 80 in 2 min 53 s); Victim Simulator ran in it (clean).
- Watchlist: mark reported, undo, owner DNS token + check, 404 for unknown sites (srcas.ac.in restored afterwards; test token cleared).
- Twin Hunter from the API; memory written by real scans; Chameleon's "Memory: …" step; per-scan cost (re-scan ₹0.21,
  twins ₹0.15, sweep ₹0.03, all calls priced); Langfuse receives traces (use `/api/public/v2/observations`; the v1
  observations/traces endpoints return 410); home auto-refresh; Campaign Analyst DB sync (no permission error).

**Fixed during testing (all deployed):**
- URL spam words straddled separators ("celebration**s-at-ta**nk" read as "satta", "gi**ga-cor**ridor" as "gacor"):
  false alarms on telangana.gov.in. Words now match inside one URL token or as whole tokens (`tools/scoring.py`;
  also used by the Hunter). The 4 false-alarm rows this created were deleted (findings 371-374, see below).
- Memory recall cut-off 0.78 found nothing; same-network pages score 0.60-0.70. Chameleon now uses 0.6
  (`RECALL_MIN_SCORE`); memory only adds prompt context, never changes rule decisions.
- Memory text had a double full stop.
- Evidence page: one card per site (subdomains grouped: telangana.gov.in = 22 links on 11 sites; state NIC/gov.in
  portals keep the department level), and links from every agent (Locksmith's 22 planted-text pages, sitemap suspects,
  Victim Simulator) — 331 links on 60 sites. Suspects a live check found clean are left off.

**Results worth knowing:**
- The 14 Dec hunt confirmed 6 new hacked research/university sites: sdp.niist.res.in (CSIR-NIIST), nclsdp.ncl.res.in and
  caf.ncl.res.in (CSIR-NCL), hrms.iuac.res.in (IUAC), www.datatools.sjri.res.in (SJRI), www.svvu.edu.in (SVVU). The
  rs9 casino network now spans 11 official sites; a second network (`ltyx44.com`) has 2. These 6 got no follow-up full
  scans (switched off to save quota; ~3 searches each if wanted).
- Twin Hunter found **`uidaiportal.com`**, a likely Aadhaar phishing look-alike of uidai.gov.in (asks for Aadhaar number
  and OTP). Not visited. A candidate for CERT-In; the user decides.

**Deleted on 14 Dec (user informed):** findings 371, 372, 373, 374 from test sweep `51b99135-44fe-4394-b2c9-a674d01f268f`
(agent sweeper, kind suspect_url, severity 50): four telangana.gov.in press-release/video pages about the CM (Ambedkar
birth anniversary at Tank Bund, April 2026; Amara Raja giga corridor, July 2026) flagged only because of the separator bug.

**Still untested / known limits:**
- PII guard masking inside a real scan (no personal details reached a model in these runs; works via API and tests).
- A green re-check clearing a site (needs a site that was actually cleaned).
- The logged-in dashboard on Vercel (user must log in and click through the new pages).
- Locksmith still cut off 8 of 19 subdomains on pupexamination (honest retry_later); the 2 s per-site gap is the limit.
- The Campaign Analyst's `spam_pages` table is never filled, so its DB sync writes 0 campaigns (the Campaigns page does
  not depend on it).

### 14 Dec build round (deployed to Azure and Vercel)

- **758 offline tests pass**; ruff and mypy clean.
- **PII guardrail in the model gateway** (`agents/core/pii.py`, wired into `agents/core/llm.py`): before any text reaches a
  model, emails, Indian phone numbers, Aadhaar (Verhoeff-checked), PAN, payment cards (Luhn), UPI IDs and IFSC codes are
  replaced with placeholders like `[PHONE_1]`; URLs are never changed (they are evidence). Answers are restored; logs, events
  and Langfuse get counts only. Switches: `KAVACH_PII_GUARD`, `KAVACH_PII_RESTORE`. Demo box on the Usage page
  (`POST /api/guard/redact`).
- **Per-call cost tracking:** every model call is priced at list price (`litellm.model_cost`, overrides in
  `config/model_prices.json`) and tied to its scan through `agents/core/context.py`. `GET /api/scans/{id}/cost` and a cost card
  on each verdict page; 31-day totals in ₹ and $ on the Usage page (`KAVACH_USD_INR`, default 85). Free tiers bill nothing;
  these are list prices.
- **Long-term agent memory** (`agents/core/memory.py`, table `agent_memory` with pgvector, migration `0002`): confirmed spam
  pages and every scan verdict are remembered; Chameleon recalls similar spam on other sites and the site's own history
  before its AI verdict ("What Kavach remembers"). Memory page with search (`/memory`, `GET /api/memory`). Backfilled on
  14 Dec from the existing confirmed findings: 52 memories on 25 sites.
- **Database role fix:** `kavach_app` was granted USAGE on the `extensions` schema (needed for the vector type; the
  Campaign Analyst's DB sync would also have failed without it). Recorded in migration `0002`.
- **Azure SSH rule** `allow-ssh-admin` now allows `106.200.30.90/32` (the user's public IP changed on 14 Dec). If SSH times
  out while HTTPS works, the IP changed again: update the rule (ask the user first).


- **681 offline tests pass**; ruff clean; **mypy now blocks CI (0 errors)**; CI also builds the API image.
- **Free sitemap sweep** (`agents/sweeper`, "Sweep sitemaps (free)" button on the home page, `POST /api/sweeps`): reads official sites' robots.txt and sitemaps for gambling-looking page paths, using **no SerpAPI quota**. It never opens the gambling pages it finds. Sites are picked from the Hunter frontier, then the domains table, then Common Crawl host lists, with a rotating cursor and a 7-day skip (`cache/sweeper/state.json`). Suspects go through the same Chameleon confirm and follow-up full scans as hunts.
- **Campaigns page** (`/campaigns`, `GET /api/campaigns`): links hacked sites that send visitors to the same spam hosts. On real data it found one network of 7 official sites (incl. www.telangana.gov.in, pupexamination, kohinoor, uniteduniversity) all redirecting through `*.inonline.games` to `rs9-in.rs9uniors.com`. Computed from findings on request; no AI calls.
- **Lookalikes page** (`/twins`, `POST /api/twins`): start Twin Hunter for a domain and list look-alike domains.
- **Watchlist actions:** mark as reported to CERT-In (sets `reported_to_certin`), re-check now (full scan), site-owner DNS TXT verification (`_kavach-verify.<domain>`), and rows now show the latest full scan's level, risk and headline. A **green re-check clears a site** ("Clean on re-check <date>").
- **Public cleanup guide** (`/guide`) for site owners' IT staff.
- **Map:** the MapLibre demo tiles are gone; the map draws India's official outline (Survey of India boundary via DataMeet `india-composite`, CC0, simplified to 75 KB in `apps/web/public/india-boundary.geojson`) and fits the whole country, including Ladakh and Jammu & Kashmir.
- **Home page auto-refreshes** every 5 s while a hunt or scan runs.
- **Victim Simulator runs in full scans** when a live desktop is up (skipped with a note otherwise).
- **Hunts check 6 suspects live** instead of 3 (`KAVACH_HUNT_CONFIRM_LIMIT`; costs AI calls and browser time, not searches).
- **Speed:** crt.sh lookups run 4 at a time under a 45 s budget (was ~2 min 16 s); Locksmith reads each page once and puts betting-named subdomains first. The 2 s gap between requests to the same site is kept on purpose (politeness).

### Since 10 Dec (12–13 Dec)

- **594 offline tests pass**, ruff clean, web `tsc` + eslint clean.
- **Hunter finds new sites every hunt:** an 80-query rotating grid with a saved cursor (`cache/hunter/frontier.json`: cursor, pages, known_hosts, seen_hosts, brands_done), a "past month" filter on every third query, and a snowball that searches the betting brands seen on hacked pages. Findings carry `new_site`. The second rotating hunt (13 Dec) found 18 new sites out of 20.
- **Hunts queue a full scan** (Librarian + Locksmith + report) of up to 3 new sites that Chameleon confirms.
- **Planted text in ordinary inner pages** (the anits.org case): Librarian opens judged results and checks the live page; Locksmith reads up to 80 inner pages from the homepage.
- **Sites that block fake Googlebots** (403 / Cloudflare challenge): `fetch_seen` falls back to the phone view; Librarian also runs a plain `site:` search, which catches hijacked titles that keyword searches miss.
- **Locksmith:** separate time limits per sweep (anything cut off is `retry_later`, never clean); identical spam on many subdomains is grouped into one finding.
- **Chameleon:** a site that refuses every visitor view is `retry_later`, not clean.
- **Evidence page:** for each live-checked link it shows what normal visitors, Googlebot and phones from Google were served, plus a plain-language note explaining why cloaked links show 404 in a normal browser.
- **Agent theatre:** in a hunt, the Librarian, Locksmith and Translator tiles say they are not used in hunts (each confirmed new site gets its own full scan).
- **anits.org deep dive (12 Dec):** planted "judi togel" / "Togel Online" text on `/apssdc` and `/NSS` (it came over in the migration from anits.edu.in, which was infected between 18 Aug and 21 Sep 2022). A 511-page crawl plus a cloaking check of 120 pages found no other kind of hack. svpec.edu.in copied the same infected NSS paragraph.

### Verified in the first build (10 Dec)

- Lab scan from the dashboard: Chameleon drove a **headed Chromium on the friend's laptop**, shown live in the Agent theatre through noVNC; all three planted behaviours found (cloaking 95, phone redirect hijack 85, hidden spam 90) → RED 95. "Three truths" screenshots, HTML report, STIX bundle, CERT-In evidence pack (draft email, not sent), replay file and Postgres rows all produced.
- Lab scan from the dashboard: Chameleon drove a **headed Chromium on the friend's laptop**, shown live in the Agent theatre through noVNC; all three planted behaviours found (cloaking 95, phone redirect hijack 85, hidden spam 90) → RED 95. "Three truths" screenshots, HTML report, STIX bundle, CERT-In evidence pack (draft email, not sent), replay file and Postgres rows all produced.
- Real sites: `kbpcoes.edu.in/amp/` (field research, hacked) → **RED** (injected spam live + 4 live spam pages in Google's index, e.g. `fee_structure.php` titled "Slot Gacor 4D…"). `iisc.ac.in` (clean) → **GREEN**, with the caveat that its firewall blocks the Googlebot view.
- Models: Groq gpt-oss-20b/120b and Gemini 3.5 Flash answer; OpenRouter fallbacks are NVIDIA Nemotron free models (Gemma free was rate-limited upstream).

**False alarms found on real sites and fixed:** plugin/jQuery asset versions misread as the WordPress version; crt.sh outage reported as clean (now `retry_later`); firewall-blocked Googlebot view turned into "possible spam"; weak-only amber worded as "signs of hacking"; Librarian's live pages not counted by the risk score.

| Phase | Built | Not built yet |
|---|---|---|
| 1 Foundation | Repo, `Finding` contract, orchestrator (LangGraph), WebSocket stream, replay, Supabase schema, live desktops + lab, CI (green on GitHub), Chameleon, **cloud deploy (Azure + Vercel)** | — |
| 2 Core agents + screens | Hunter, Librarian, Locksmith, Translator (EN + Telugu, HTML; PDF in the Docker image only), Hunt / Scan / Theatre / Three truths / Verdict / Watchlist / Replay pages, **agent graph (React Flow)**, **India map (MapLibre)** (basic UI) | Custom UI (user will send); Motion animations. **Map basemap must be replaced** before public use: the MapLibre demo tiles do not show India's official boundaries |
| 3 Proof | Evals (19 items) + runner; live Chameleon eval (19 sites): **precision 1.0, recall 1.0, 0 false alarms**, 3 unreachable sites reported as retry-later (first run had 3 false alarms: UIDAI, Digital India, RBI — fixed); live hunt; **3 real sites confirmed** (see below); evidence packs + CERT-In drafts | Reporting to CERT-In (user decides and sends); larger labelled set |
| 4 Advanced | Twin Hunter, Campaign Analyst, classifier pipeline, **Victim Simulator** (LLM-guided phone visitor, safe actions only), **multi-region scanner + fetch worker** (`infra/fetch-worker`) | Fetch workers deployed in other regions (needs cloud VMs: ask the user); classifier ONNX export **paused** (user: no local models — confirm whether the small scikit-learn classifier should stay) |
| 5 Platform | MCP server, STIX 2.1, Telegram alerts + **Telegram link-check bot** (needs `TELEGRAM_BOT_TOKEN`), watchlist re-check scheduler, **citizen link check** (`/check` page + `POST /api/check`, SSRF-guarded, rate-limited), **public health page** (`/health`, groups < 3 sites withheld), **Chrome extension** (`extensions/chrome`, MV3), **Go fetcher** (`kavach-fastfetch` running on the laptop, 16 MB image) | Temporal (asyncio scheduler for now); Safe Browsing (needs `GOOGLE_SAFE_BROWSING_API_KEY`). **Dropped:** data-sovereignty vLLM (user rule: no local models) |
| 6 Users | — | — |

**Confirmed compromised official sites: about 27 by 13 Dec 2026 (none reported; the user decides).** The Evidence page on the dashboard is the full, current list. Besides the three below, they include `www04.iima.ac.in` (cloaking, phones sent to `k777.cool`), `www.pupexamination.ac.in` and `library.kohinoor.edu.in` / `uniteduniversity.edu.in` (all three send phones to the same `rs9uniors.com` casino network), `anits.org`, `iucte.riemysore.ac.in`, `atri.edu.in`, `klegibnpn.edu.in`, `srcas.ac.in`, `scid.ac.in`, `stc.ac.in` and `manuu.ac.in`. The first three confirmed (10 Dec):

| Site | Evidence | Scan id |
|---|---|---|
| `www.telangana.gov.in` | Googlebot sees fake "Apps on Google Play" slot pages; phones from Google are redirected via `inonline.games` to an RS9 casino; desktop visitors get 404; 24 spam pages indexed, 7 live | `3b1fedfc-c06b-419d-804b-5f1864f2f2d7` |
| `unifiedportal-mem.epfindia.gov.in` (EPFO member portal) | Same pattern; phones from Google → `safenewtz.com` → `safebetin16.com`; 20 spam pages indexed, all live | `0c5bcc73-b2a2-427a-87bd-315876d56589` |
| `kbpcoes.edu.in` | Field-research case; `/amp/` and `fee_structure.php` serve "Slot Gacor 4D" spam; 4 live indexed pages | `5ba01aa6-6852-4e0f-8800-3549aa8766b1` |

Evidence packs (HTML report, screenshots, findings JSON, draft CERT-In email) are under `data/reports/<scan id>/` (git-ignored, local only).

**How to run locally (optional now):** see `README.md`. Short version: `bash scripts/tunnel.sh`, then start `api` (port **8001**) and `web` (port 3000) from `.claude/launch.json`, or use the CLI (`scripts/py -m apps.api.kavach_api.cli scan <target>`).

---

## 1. How to start the next session

1. Open a new Claude Code session in `C:\Users\Master Dragoo\Pictures\Kavach-AlphaOmega`.
2. Read §0 and §6. Check whether the Azure VM is on (`az vm get-instance-view -n kavach-vm -g KAVACH-RG --query "instanceView.statuses[1].displayStatus"`); it switches itself off at 1:00 AM IST. Ask the user before starting it.
3. Check the SerpAPI quota before any hunt or scan (free plan: 250 searches/month; a hunt uses about 8–10, a full scan about 2–4).

**Working style requested by the user:** the main session acts as **planner**. Build work is split across **parallel Haiku agents** (`model: haiku`), each owning its own folders, following a shared interface contract (the `Finding` schema). Agents never touch `.env`, never run git, and never deploy. The main session handles secrets, integration and review.

---

## 2. What is ready

### Accounts and services

| Service | Detail | Status |
|---|---|---|
| **Supabase** | Project `Kavach-AO`, ref `wxphanstjyqeoefuvjri`, region ap-south-1 (Mumbai), Postgres + pgvector available | ✅ URL, publishable key, secret key and `DATABASE_URL` in `.env`, all tested |
| Supabase DB login | Dedicated role `kavach_app` (BYPASSRLS, full rights on schema `public`) through the session pooler `aws-0-ap-south-1.pooler.supabase.com:5432` | ✅ Tested. Migrations applied through the Supabase MCP. |
| **GitHub** | Private repo `P-Dinesh-dev/Kavach-AO`, `origin` set, branch `main` | ✅ Pushed and CI green (push only with the user's OK). |
| **Azure** | Subscription **Azure for Students** (id `8c47b670-8129-4afc-964e-0e74085d8e1c`), $100 credit, hard spending limit with no card | ✅ VM `kavach-vm` running Kavach (see §0). Credit balance not checked since 12 Dec. |
| **Groq** | Main model provider | ✅ key tested (11 models) |
| **Google Gemini** | Backup models (free Flash tier; public data only) | ✅ key tested (50 models) |
| **OpenRouter** | Third fallback, free tier (50 requests/day) | ✅ key tested. $10 credit **not bought**; buy only when limits are actually hit. |
| **Langfuse** | Tracing and evals, **Langfuse Cloud (EU)** at `https://cloud.langfuse.com` | ✅ keys tested (project "My Project") |
| **SerpAPI** | Google results for Hunter | ✅ key tested (Free Plan, 250 searches/month). **About 66 left for December as of 13 Dec.** |
| **Vercel** | Dashboard host | ✅ Live at `kavach-ao.vercel.app` since 12 Dec (user-approved). |

### `.env` keys

| Filled ✅ | Empty (add later, not needed for Phase 1) |
|---|---|
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `DATABASE_URL`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`, `SERPAPI_API_KEY` | `BRAVE_API_KEY` (needs a card, $5 prepaid), `SARVAM_API_KEY` (Telugu), `TELEGRAM_BOT_TOKEN` (alerts, Phase 5), `GOOGLE_SAFE_BROWSING_API_KEY` (citizen check), `PAID_MODEL_API_KEY` / `PAID_MODEL_NAME` (optional) |

`.env.example` lists every key and where to get it.

### Local machine (user's PC, Windows 11)

| Tool | Version / location |
|---|---|
| git | 2.53 |
| gh | 2.100, logged in as P-Dinesh-dev |
| Python | 3.13 and 3.14 (**the plan wants 3.15; install it with `uv python install 3.15`**) |
| uv | 0.11.8 |
| Node / pnpm / npm | 24.12 / 12.11 / 11.6 |
| Azure CLI | 2.94.0 at `%USERPROFILE%\azure-cli\Microsoft SDKs\Azure\CLI2\wbin\az.cmd` (user PATH); default region `centralindia`; telemetry off; browser login (`core.enable_broker_on_windows=false`) |
| Docker CLI only | 29.10.1 at `%USERPROFILE%\docker-cli\docker.exe` (user PATH); **context `friend` is active** |
| WSL2 | Ubuntu installed |
| Disk | **14.7 GB free on C:** (only drive), after clearing caches. Keep heavy work on the friend's laptop. |

### Remote Docker machine (friend's laptop): no longer used since the Azure move

| Item | Value |
|---|---|
| Machine | `mokshith-pc`, Windows, 12 CPUs, ~8 GB RAM, Docker Desktop 29.10.1 |
| Network | **Tailscale** private network; IP `100.81.69.6` (relay `bom`) |
| Login | SSH alias `mokshith-pc` in `~/.ssh/config` → user `kavach` (standard user, in `docker-users`), key `~/.ssh/kavach_friend`, no password needed |
| Docker | `docker` on the user's PC runs on this laptop (`docker context use friend`) |
| Tested | `hello-world` ✅, `mcr.microsoft.com/playwright:v1.50.0-noble` ✅ (image cached there) |
| Requirement | The laptop must be **on, awake and online, with Docker Desktop running** whenever we build or test |

---

## 3. Changes from the original plan

The core is unchanged: 5 agents (Hunter, Chameleon, Librarian, Locksmith, Translator), the orchestrator, the tech stack, Supabase, Vercel for the frontend, and the 6 phases. These details changed:

| Plan said | Now | Why |
|---|---|---|
| "Docker host" for the backend | **Azure VM `kavach-vm`, B2as_v2** (Central India), Docker Compose | User has $100 Azure for Students credit. GCP and AWS were tried and dropped. |
| Docker Compose on the dev machine | **No Docker on the user's PC.** Development runs natively; Docker ran on the friend's laptop until 12 Dec and now runs on Azure | Not enough disk on the user's PC |
| Langfuse **self-hosted** | **Langfuse Cloud (EU)** for now | Free, nothing to run. It can move to the Azure VM later to follow the data rule more strictly. |
| Brave + SerpAPI | **SerpAPI only** for now | Brave needs a card |
| Python 3.15 | Same, installed through uv | Not on the PC yet |
| Agent theatre: **headless** Chromium + CDP screencast video tiles + cursors drawn by the dashboard | **Real, visible (headed) Chrome windows.** Each agent gets its own isolated virtual desktop in a Docker container (Xvfb + headed Chromium + x11vnc + noVNC) on the friend's laptop or Azure. The dashboard tiles show those **actual desktops live through noVNC**, view-only: the real OS cursor moving and real clicks, not a recreated video. Keep visible typing delays and slowed, human-like mouse moves so the actions are watchable. Replay still records events + frames. | User decision, 9 Dec 2026: wants to watch the real browsers, not a video. Hacked sites still run only inside the remote containers and never on the user's PC. This uses more RAM per agent; plan on about 3–5 live agents on 8 GB. |

### Azure cost plan (Central India list prices, checked 6 Dec 2026)

| VM | RAM | On 24/7 | On ~4 h/day |
|---|---|---|---|
| B2als_v2 | 4 GB | ~$31/mo | ~$10/mo |
| B2s | 4 GB | ~$39/mo | ~$12/mo |
| **B2ms (recommended)** | **8 GB** | **~$72/mo** | **~$17/mo** |
| D2s_v5 | 8 GB | ~$80/mo | ~$18/mo |

These include the disk (~$2.6/mo) and the static IP (~$3.7/mo). **Create the VM late in Phase 1**, when there's something to deploy, and **deallocate it when it's idle**. Quote the cost and ask the user before creating anything billable.

### Model rate-limit estimate

- Groq's free tier: about 1,000 requests and **200k tokens per day, per model**. Tokens run out first.
- A full 5-agent scan is estimated at 30–80 calls and **50–150k tokens**.
- **Phase 1:** free tiers should be enough.
- **Evals or 24/7 hunting:** expect to hit limits, and buy the OpenRouter $10 then. Use Langfuse token counts to decide.

---

## 4. Known problems and fixes (read before running network tools)

1. **Avast HTTPS scanning breaks TLS** for tools with their own CA bundles (Python, uv, Node, cloud CLIs). The fix file is `%USERPROFILE%\.certs\windows-roots.pem`. Already set user-wide:
   - `REQUESTS_CA_BUNDLE` → the PEM (needed by the Azure CLI)
   - `NODE_EXTRA_CA_CERTS` → the PEM
   - `UV_NATIVE_TLS=true`
   - If a terminal was opened **before** these were set, set them inline or open a new terminal.
2. **The Claude desktop app is MSIX:** writes under `%LOCALAPPDATA%` get redirected into the app's own storage. Install tools under `%USERPROFILE%`.
3. **Never recursively delete shared folders** such as `%LOCALAPPDATA%\Google`. During this session that deleted Android Studio's local caches and history; it couldn't be recovered. Delete only exact folders we created, and look before deleting. Clear caches with each tool's own command (`npm cache clean`, `pip cache purge`, `uv cache clean`).
4. **Windows `net user <name> /add` creates a blank password,** and SSH refuses blank passwords. Use `net user <name> *`.
5. **Remote Windows SSH runs `cmd.exe`,** so pipes in quoted commands break. Send remote PowerShell with `-EncodedCommand`.
6. No admin rights are assumed on the user's PC. Installs go under the user folder, and admin-only installs are done by the user.
7. **Avast blocks uv's venv launcher** (`.venv\Scripts\python.exe`): its sandbox holds every launch (processes freeze at 0 CPU), and a copied `python.exe` there was removed by the behaviour shield (10 Dec, 00:20). Run Python with `scripts/py` (Git Bash) or `scripts\py.ps1`, which use the trusted base interpreter plus the venv's packages. An Avast exception for the project folder would remove the need; that is the user's decision.
8. **PyPI is very slow on this PC** (large index pages take minutes). Use `UV_SYSTEM_CERTS=true UV_CONCURRENT_DOWNLOADS=4 UV_HTTP_TIMEOUT=300` with uv; `UV_NATIVE_TLS` is deprecated in uv 0.13. npm is unaffected.
9. **Port 8000** is refused by the preview launcher on this PC; the API runs on **8001** and the dashboard points there (`.claude/launch.json`).
10. **`bash` in launch configs resolves to WSL**, not Git Bash; Python is launched through `powershell -File scripts/py.ps1`.
11. **litellm's Langfuse callbacks** need an older Langfuse SDK, and its OpenTelemetry callback clashes with the installed OpenTelemetry. Tracing uses the Langfuse SDK directly in `agents/core/llm.py`.
12. `india.gov.in` is unreachable from this PC on port 443 (network block), so live fetch tests against it time out.

---

## 5. Field research (evidence for Hunter and Chameleon design)

Manual run of the Hunter → Chameleon pipeline, 6–8 Dec 2026:

| Site | What was found | Status when checked |
|---|---|---|
| `sujogportal.odisha.gov.in/banpur` (Odisha ULB) | Site-wide hidden SEO block (`div.sponsor` at `left:-9999px`, "togel slot" link) + published slot-gaming post | Live 6 Dec |
| `online.ndmc.gov.in` (New Delhi Municipal Council) | Fake "App Store" pages pushing rummy/satta/casino APKs (e.g. `/matkas-suresh-raina-87-apk-788t5`) | Live 6 Dec; whole portal unreachable 7 Dec |
| `klscollege.ac.in` (KLS College, Nawada, Bihar) | 600 KB Indonesian slot link farm in `/kls_admin/studymaterial/caritogel/`, linking to other hacked sites (incl. ~60 to iitg.ac.in) | Live 8 Dec |
| `kbpcoes.edu.in` (KBP College of Engineering, Satara) | `/amp/` serves "SLOT TOTO / Slot Gacor" page, links to slot + adult sites | Live 8 Dec |
| Maharashtra subdomains (`*.maharashtra.gov.in`, `*.mahaonline.gov.in`) | Rogue DNS subdomains with betting pages | Removed (NXDOMAIN) |
| IIEST Shibpur, Bishop's College, Bhavkunj School, SU | Old spam pages in search results | Cleaned (404 / rebuilt) |

**Design lessons:**
1. **Search results are out of date.** Most hits were already cleaned, so Chameleon must re-check every lead live before reporting.
2. **Soft-404 false positives:** some sites (e.g. IIEST) echo any address into the page title. Test a random made-up path on the same site before calling it infected.
3. **A timeout isn't "clean".** Mark it "retry later".
4. **Expand keywords from the spam itself:** Indonesian terms (gacor, togel, maxwin, situs slot) and Indian ones (rummy, satta matka, teen patti, aviator, APK, "App Store", "Apps on Google Play").
5. **Link farms point to more victims:** Librarian can follow outbound links to find the next infected sites.
6. Not every case is phone-only cloaking. Several serve the same spam to everyone.
7. **Safety rule:** stay passive. Use public search results and plain page fetches only: no logins, scanning or exploitation, and never download APKs or follow gambling links.

**Reporting route:** CERT-In, incident@cert-in.org.in, with URLs, screenshots and the date checked.

---

## 6. Still open (full list, 13 Dec 2026)

Suggested order: **search-quota plan** (use the free sitemap sweep first) → **Telegram alerts + weekly re-checks** → **Phase 6 user accounts** → the rest. Struck-through rows are done and kept for the record.

Items 26–37 were found on 13 Dec by checking the original plan (`Kavach Software Plan.md`) against the code.

### Detection

| # | Item | Owner | Notes |
|---|---|---|---|
| 1 | **15 new suspects from the 13 Dec hunt not checked live** | Needs quota | Including `cpc.parivesh.nic.in`, betting-named subdomains of `live.icds.gov.in` and `gam.mahaonline.gov.in`, `library.daic.gov.in`, `dsttec.uohyd.ac.in`, `previous.csvtu.ac.in`. They show on Evidence as "SUSPECT · not scanned yet". The user chose to save quota. |
| 2 | ~~Only the top 3 suspects of a hunt get a live check~~ | Done 13 Dec | Now 6 (`KAVACH_HUNT_CONFIRM_LIMIT`); the rest still wait for a manual scan. |
| 3 | Sites that block fake Googlebots (e.g. `hazidesaratcollege.ac.in`) hide Google-only spam from us | Known limit | We rely on Google's own snippets and titles for these. |
| 4 | ~~The certificate-log step (crt.sh) is slow~~ | Done 13 Dec | 4 at a time, 45 s budget for the whole step. |
| 5 | Locksmith runs out of time on sites with many subdomains | Improved 13 Dec, still open | Repeat reads removed, betting-named subdomains first, but the 14 Dec re-scan still cut off 8 of 19 on pupexamination. Main limit: the deliberate 2 s gap per site. Options: a bigger time limit for big sites, or check only the most suspicious subdomains. |
| 6 | Bigger labelled test set (Phase 3) | Build | 19 sites today; more makes the accuracy claim stronger. |
| 7 | Keep or drop the small scikit-learn classifier (Phase 4) | **User decides** | Paused under the "no local models" rule. |
| 27 | ~~Free sitemap/robots sweep~~ | Done 13 Dec | The plan's proactive source: take `.gov.in` / `.nic.in` / `.ac.in` / `.edu.in` domains from public directories and read their sitemaps for spam paths. Uses **no SerpAPI quota**. Today sweeps run only on domains we already found. |

### Cost and limits

| # | Item | Owner | Notes |
|---|---|---|---|
| 8 | **SerpAPI quota** is the main bottleneck (about 66 of 250 left for December) | **User decides** | Options: Brave key (needs a card, $5 prepaid), a paid SerpAPI plan, or fewer searches per hunt. |
| 9 | Azure credit balance | Check | $100 student credit; VM bills ~$0.09/hour while on; auto-shutdown 1:00 AM IST. |
| 10 | Fetch workers in other regions (Phase 4) | User's OK + cost quote | Needs more VMs. |
| 28 | Paid backup model for the demo | **User decides** | The code supports `paid_model`; none is set. All free models work today (tested 13 Dec: Groq 20b/120b, Gemini 3.5 Flash, both OpenRouter Nemotrons), but a demo on free tiers can hit rate limits. |

### Platform (Phase 5)

| # | Item | Owner | Notes |
|---|---|---|---|
| 11 | Weekly watchlist re-checks are **off** in the cloud | User's OK | Built; turn on with `KAVACH_SCHEDULER=1` in `/opt/kavach/.env`. Each re-check uses searches, so weekly rather than daily. |
| 12 | Telegram alerts + link-check bot | User | Needs `TELEGRAM_BOT_TOKEN`. |
| 13 | Safe Browsing for the citizen link check | User | Needs `GOOGLE_SAFE_BROWSING_API_KEY`. |
| 14 | Temporal (durable jobs) | Build | Not started; an asyncio scheduler is used for now. |
| 15 | ~~Home page does not refresh while a hunt runs~~ | Done 13 Dec | Re-reads every 5 s while anything runs. |
| 16 | Chrome extension not published to the Chrome Web Store | User | Built in `extensions/chrome`. |
| 17 | Sarvam key for Telugu | User, optional | Telugu reports work through the LLM today. |
| 29 | ~~Victim Simulator is not part of scans~~ | Done 13 Dec | Runs in full scans when a live desktop is up. |
| 30 | ~~Campaign graph on the dashboard~~ | Done 13 Dec | Campaign Analyst runs from the command line only; the `campaigns` table exists but nothing on the web shows which sites share one spam network. |
| 31 | ~~Twin Hunter has no API route or page~~ | Done 13 Dec | `/twins` page and `POST /api/twins`. |
| 32 | WhatsApp alerts | Build + user | In the plan next to Telegram; not built. |

### Before going public

| # | Item | Owner | Notes |
|---|---|---|---|
| 18 | ~~Replace the map basemap~~ | Done 13 Dec | Official outline (Survey of India via DataMeet, CC0), no external tiles. |
| 19 | Custom UI design + Motion animations (Phase 2) | User sends the design | Motion is not installed. The plan's theatre effects (named agent cursors, typing, screenshot fly-in, the PDF building live) are not built. |
| 20 | **Phase 6: user accounts** | Build | Today there is one shared access key; real users and organisations need logins. |
| 26 | ~~Next.js security release due 15 Dec~~ | Done 17 Dec | `next` and `eslint-config-next` 16.5.1 → 16.5.2 (8 advisories published 15 Dec: 5 high, 3 medium). Type check, lint and build passed; deployed to kavach-ao.vercel.app; commit `60a7c0f`. The scheduled task ran a day late (17 Dec 9:31 AM). |
| 33 | ~~Site-owner verification (DNS TXT record)~~ | Done 13 Dec | Watchlist → "Owner verification". What a verified owner can do beyond the badge is Phase 6. |

### Reporting and impact

| # | Item | Owner | Notes |
|---|---|---|---|
| 21 | **CERT-In reports** for ~33 confirmed sites (+ `uidaiportal.com` phishing) | **User decides and sends** | Evidence packs and draft emails are ready (Evidence page → "Evidence pack"). Nothing has been sent. Reporting route: incident@cert-in.org.in. |
| 22 | ~~Cleanup guides + re-check after a fix~~ | Done 13 Dec | `/guide`; "Re-check now" on the watchlist; a green re-check clears the site. |
| 34 | ~~No way to mark a site as reported~~ | Done 13 Dec | `reported_to_certin` is always empty (`store.py` writes None). Needs a "Mark as reported" action once the user sends reports. |

### Housekeeping

| # | Item | Owner | Notes |
|---|---|---|---|
| 23 | Finished container `anits-crawl` still on the VM | **Ask before deleting** | Its log is `~/jobs/anits_crawl.log`. |
| 24 | Avast exception for the project folder | User, optional | Would remove the `scripts/py` workaround. |
| 25 | Delete the unused GCP project `kavach-ao` (unbilled) | User, optional | — |
| 35 | ~~mypy in CI never fails the build~~ | Done 13 Dec | 0 errors; now blocking. |
| 36 | ~~CI does not build the API Docker image~~ | Done 13 Dec | Only the desktop and lab images are built; the cloud image is first built at deploy time. |
| 37 | Smaller plan differences | Note | No shadcn/ui and no Supabase realtime (the dashboard polls the API instead). |

---

## 7. Memory notes for future sessions

Saved in `C:\Users\Master Dragoo\.claude\projects\C--Users-Master-Dragoo-Pictures-Kavach-AlphaOmega\memory\`:
- `kavach-setup.md`: the infrastructure state
- `avast-tls.md`: the TLS fix and the deletion rule
- `parallel-haiku-agents.md`: the planner + parallel Haiku working style
- `no-vercel.md`: the Vercel dashboard is live (user-approved 12 Dec)
- `no-delete-without-asking.md`: strict rule, inspect and ask before deleting anything
- `no-local-models.md`: hosted LLMs only
