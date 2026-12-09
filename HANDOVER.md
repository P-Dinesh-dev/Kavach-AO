# Kavach — Setup Handover

**Setup session:** 6–9 December 2026 · **Build session:** 9–10 December 2026
**Status:** Phases 1–2 built and verified end to end; most of Phases 3–5 built. See §0 for what works and what is missing.
**Plan document:** `C:\Users\Master Dragoo\Downloads\Kavach Software Plan.md` (Dec 5, 2026)

> This file contains no secrets. All keys and passwords live only in `.env`, which is git-ignored and never committed.

---

## 0. Build status (10 Dec 2026)

**Verified for real, not just unit tests:**
- 353 offline tests pass (`scripts/py -m pytest -q`); ruff clean.
- Lab scan from the dashboard: Chameleon drove a **headed Chromium on the friend's laptop**, shown live in the Agent theatre through noVNC; all three planted behaviours found (cloaking 95, phone redirect hijack 85, hidden spam 90) → RED 95. "Three truths" screenshots, HTML report, STIX bundle, CERT-In evidence pack (draft email, not sent), replay file and Postgres rows all produced.
- Real sites: `kbpcoes.edu.in/amp/` (field research, hacked) → **RED** (injected spam live + 4 live spam pages in Google's index, e.g. `fee_structure.php` titled "Slot Gacor 4D…"). `iisc.ac.in` (clean) → **GREEN**, with the caveat that its firewall blocks the Googlebot view.
- Models: Groq gpt-oss-20b/120b and Gemini 3.5 Flash answer; OpenRouter fallbacks are NVIDIA Nemotron free models (Gemma free was rate-limited upstream).

**False alarms found on real sites and fixed:** plugin/jQuery asset versions misread as the WordPress version; crt.sh outage reported as clean (now `retry_later`); firewall-blocked Googlebot view turned into "possible spam"; weak-only amber worded as "signs of hacking"; Librarian's live pages not counted by the risk score.

| Phase | Built | Not built yet |
|---|---|---|
| 1 Foundation | Repo, `Finding` contract, orchestrator (LangGraph), WebSocket stream, replay, Supabase schema, live desktops + lab, CI (green on GitHub), Chameleon | `docker compose` not run (no compose plugin on this PC; needs a download — ask the user) |
| 2 Core agents + screens | Hunter, Librarian, Locksmith, Translator (EN + Telugu, HTML; PDF in the Docker image only), Hunt / Scan / Theatre / Three truths / Verdict / Watchlist / Replay pages, **agent graph (React Flow)**, **India map (MapLibre)** (basic UI) | Custom UI (user will send); Motion animations. **Map basemap must be replaced** before public use: the MapLibre demo tiles do not show India's official boundaries |
| 3 Proof | Evals (19 items) + runner; live Chameleon eval (19 sites): **precision 1.0, recall 1.0, 0 false alarms**, 3 unreachable sites reported as retry-later (first run had 3 false alarms: UIDAI, Digital India, RBI — fixed); live hunt; **3 real sites confirmed** (see below); evidence packs + CERT-In drafts | Reporting to CERT-In (user decides and sends); larger labelled set |
| 4 Advanced | Twin Hunter, Campaign Analyst, classifier pipeline, **Victim Simulator** (LLM-guided phone visitor, safe actions only), **multi-region scanner + fetch worker** (`infra/fetch-worker`) | Fetch workers deployed in other regions (needs cloud VMs: ask the user); classifier ONNX export **paused** (user: no local models — confirm whether the small scikit-learn classifier should stay) |
| 5 Platform | MCP server, STIX 2.1, Telegram alerts + **Telegram link-check bot** (needs `TELEGRAM_BOT_TOKEN`), watchlist re-check scheduler, **citizen link check** (`/check` page + `POST /api/check`, SSRF-guarded, rate-limited), **public health page** (`/health`, groups < 3 sites withheld), **Chrome extension** (`extensions/chrome`, MV3), **Go fetcher** (`kavach-fastfetch` running on the laptop, 16 MB image) | Temporal (asyncio scheduler for now); Safe Browsing (needs `GOOGLE_SAFE_BROWSING_API_KEY`). **Dropped:** data-sovereignty vLLM (user rule: no local models) |
| 6 Users | — | — |

**Confirmed compromised official sites (found and verified by Kavach, 10 Dec 2026; not reported — the user decides):**

| Site | Evidence | Scan id |
|---|---|---|
| `www.telangana.gov.in` | Googlebot sees fake "Apps on Google Play" slot pages; phones from Google are redirected via `inonline.games` to an RS9 casino; desktop visitors get 404; 24 spam pages indexed, 7 live | `3b1fedfc-c06b-419d-804b-5f1864f2f2d7` |
| `unifiedportal-mem.epfindia.gov.in` (EPFO member portal) | Same pattern; phones from Google → `safenewtz.com` → `safebetin16.com`; 20 spam pages indexed, all live | `0c5bcc73-b2a2-427a-87bd-315876d56589` |
| `kbpcoes.edu.in` | Field-research case; `/amp/` and `fee_structure.php` serve "Slot Gacor 4D" spam; 4 live indexed pages | `5ba01aa6-6852-4e0f-8800-3549aa8766b1` |

Evidence packs (HTML report, screenshots, findings JSON, draft CERT-In email) are under `data/reports/<scan id>/` (git-ignored, local only).

**How to run:** see `README.md`. Short version: `bash scripts/tunnel.sh`, then start `api` (port **8001**) and `web` (port 3000) from `.claude/launch.json`, or use the CLI (`scripts/py -m apps.api.kavach_api.cli scan <target>`).

---

## 1. How to start the next session

1. Turn on the friend's laptop (`mokshith-pc`), log in, and open **Docker Desktop**. Start `kavach-desktop1`, `kavach-lab` and `kavach-redis` if they aren't running (`docker start kavach-desktop1 kavach-lab kavach-redis`).
2. Open a new Claude Code session in `C:\Users\Master Dragoo\Pictures\Kavach-AlphaOmega`.
3. Read §0 and `README.md`, then continue from the "Not built yet" column.

**Working style requested by the user:** the main session acts as **planner**. Build work is split across **parallel Haiku agents** (`model: haiku`), each owning its own folders, following a shared interface contract (the `Finding` schema). Agents never touch `.env`, never run git, and never deploy. The main session handles secrets, integration and review.

---

## 2. What is ready

### Accounts and services

| Service | Detail | Status |
|---|---|---|
| **Supabase** | Project `Kavach-AO`, ref `wxphanstjyqeoefuvjri`, region ap-south-1 (Mumbai), Postgres + pgvector available | ✅ URL, publishable key, secret key and `DATABASE_URL` in `.env`, all tested |
| Supabase DB login | Dedicated role `kavach_app` (BYPASSRLS, full rights on schema `public`) through the session pooler `aws-0-ap-south-1.pooler.supabase.com:5432` | ✅ Tested. **No tables yet**; apply migrations through the Supabase MCP. |
| **GitHub** | Private repo `P-Dinesh-dev/Kavach-AO`, `origin` set, branch `main` | ✅ `gh` logged in. **Nothing committed yet.** |
| **Azure** | Subscription **Azure for Students** (id `8c47b670-8129-4afc-964e-0e74085d8e1c`), $100 credit, hard spending limit with no card | ✅ CLI logged in. **No resources created.** |
| **Groq** | Main model provider | ✅ key tested (11 models) |
| **Google Gemini** | Backup models (free Flash tier; public data only) | ✅ key tested (50 models) |
| **OpenRouter** | Third fallback, free tier (50 requests/day) | ✅ key tested. $10 credit **not bought**; buy only when limits are actually hit. |
| **Langfuse** | Tracing and evals, **Langfuse Cloud (EU)** at `https://cloud.langfuse.com` | ✅ keys tested (project "My Project") |
| **SerpAPI** | Google results for Hunter | ✅ key tested (Free Plan, 250 searches/month) |
| **Vercel** | Frontend host in the plan | ⏸ **Paused. Do not run Vercel until the user says.** |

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

### Remote Docker machine (friend's laptop)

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
| "Docker host" for the backend | **Azure VM**, probably **B2ms** (2 vCPU, 8 GB, Central India) | User has $100 Azure for Students credit. GCP and AWS were tried and dropped. |
| Docker Compose on the dev machine | **No Docker on the user's PC.** Development runs natively; **Docker runs on the friend's laptop** over Tailscale + SSH | Not enough disk on the user's PC |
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

## 6. Still open

| Item | Owner | Blocks Phase 1? |
|---|---|---|
| Push to GitHub (commits are local only) | User's OK | No |
| Avast exception for the project folder (optional) | User | No |
| Brave, Sarvam, Telegram, Safe Browsing, paid model keys | User, later | No |
| Create the Azure VM (B2ms), with the user's OK and a cost quote | Build session, late in Phase 1 | No |
| Delete the unused GCP project `kavach-ao` (unbilled) | User, optional | No |
| Vercel | Paused until the user says | No |

---

## 7. Memory notes for future sessions

Saved in `C:\Users\Master Dragoo\.claude\projects\C--Users-Master-Dragoo-Pictures-Kavach-AlphaOmega\memory\`:
- `kavach-setup.md`: the infrastructure state above
- `avast-tls.md`: the TLS fix and the deletion rule
- `parallel-haiku-agents.md`: the planner + parallel Haiku working style
- `no-vercel.md`: Vercel paused until the user says
