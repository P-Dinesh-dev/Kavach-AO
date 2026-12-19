# Kavach architecture

Kavach finds official Indian websites (`.gov.in`, `.nic.in`, `.ac.in`, `.edu.in`, `.res.in`) that serve hidden
gambling spam, traces how they were probably hacked, and drafts a CERT-In report. This page describes what the code
in this repository does. Every box below maps to a file you can open. Requirement-by-requirement evidence is in
[TRACEABILITY.md](TRACEABILITY.md).

## 1. Components

```mermaid
flowchart LR
  subgraph Client["Browser"]
    UI["Next.js 16 dashboard<br/>apps/web (EN / TE / HI)"]
  end
  subgraph Vercel["Vercel"]
    UI
  end
  subgraph Azure["Azure VM, Central India (docker-compose.cloud.yml)"]
    CADDY["Caddy 2<br/>TLS, only ports 80/443<br/>infra/cloud/Caddyfile"]
    API["FastAPI API<br/>apps/api/kavach_api/main.py<br/>auth, rate limit, audit middleware"]
    ORCH["LangGraph orchestrator<br/>orchestrator.py"]
    AG["Agents<br/>agents/*"]
    TOOLS["Tools (plain code)<br/>tools/*"]
    D1["Desktop 1<br/>headed Chromium + noVNC"]
    D2["Desktop 2<br/>headed Chromium + noVNC"]
    D3["Desktop 3<br/>headed Chromium + noVNC"]
    REDIS[("Redis<br/>provisioned, not yet used by code")]
    GOFETCH["Go fetcher<br/>services/fetcher-go"]
  end
  SUPA[("Supabase Postgres<br/>supabase/migrations")]
  LLM["Hosted LLMs via LiteLLM<br/>Groq, Gemini, OpenRouter"]
  EXT["Public sources<br/>target site, Google (SerpAPI), crt.sh,<br/>DNS, RDAP, Wayback, NVD, endoflife.date,<br/>Common Crawl, Safe Browsing"]
  TG["Telegram alert (optional)"]

  UI -->|"HTTPS + WebSocket, Bearer token"| CADDY
  CADDY --> API
  CADDY -->|"/vnc/N after ticket check"| D1 & D2 & D3
  API --> ORCH --> AG --> TOOLS
  AG --> LLM
  TOOLS --> EXT
  AG -->|"Playwright websocket"| D1 & D2 & D3
  D1 & D2 & D3 -->|"render the target page"| EXT
  API --> SUPA
  API --> REDIS
  TOOLS -.->|"FASTFETCH_URL"| GOFETCH
  API -.-> TG
```

Facts behind the diagram:

| Piece | Evidence in the repo |
|---|---|
| Caddy is the only container with published ports (80, 443); noVNC streams pass a `forward_auth` ticket check | `docker-compose.cloud.yml`, `infra/cloud/Caddyfile` |
| Three desktops, each Xvfb + headed Chromium run by `playwright run-server` + view-only noVNC | `infra/desktop/Dockerfile`, `tools/browser.py` (`BrowserPool`) |
| Dashboard on Vercel, API on the Azure VM, database on Supabase (RLS on every table) | `HANDOVER.md` section 0, `supabase/migrations/0001_core.sql`, `0003_users_audit.sql` |
| The Go fetcher is an optional helper (the Python fetcher is the fallback). Redis is started by compose and `REDIS_URL` is a setting, but no Python module under `agents/`, `tools/` or `apps/` imports a Redis client today: it is provisioned, not used | `docker-compose.cloud.yml`, `tools/fastfetch.py`, `agents/core/settings.py` |
| Hosted models only, two tiers (fast, strong) with automatic fallback; no local models | `agents/core/llm.py`, `agents/core/settings.py` (`model_fast`, `model_strong`) |
| Private details (emails, phones, Aadhaar, PAN, cards, UPI, IFSC) are masked before text reaches a model | `agents/core/pii.py`, wired in `agents/core/llm.py` |
| Without a database URL the API uses an in-memory store (tests, local) | `apps/api/kavach_api/store.py` (`MemoryStore`, `PgStore`) |

## 2. Scan flow

`POST /api/scans` creates a scan row, writes an audit entry, and starts the LangGraph graph in the background
(`build_scan_graph` in `apps/api/kavach_api/orchestrator.py`). Chameleon, Librarian, Locksmith and Victim Simulator run
in parallel; Pathfinder waits for all of them; Translator writes the report and verdict.

```mermaid
sequenceDiagram
  autonumber
  actor A as Analyst (browser)
  participant API as FastAPI (auth + rate limit)
  participant G as LangGraph scan graph
  participant CH as Chameleon
  participant LI as Librarian
  participant LO as Locksmith
  participant VS as Victim Simulator
  participant PF as Pathfinder
  participant TR as Translator
  participant DB as Store (Postgres)
  A->>API: POST /api/scans {target} + Bearer token
  API->>DB: scan row + audit entry (start_scan)
  API-->>A: {scan_id}
  A->>API: WebSocket /api/ws/scans/{id}?t=ticket
  API->>G: run_scan (background task)
  G->>G: prepare: normalise target, refuse non-domains
  par parallel checkers
    G->>CH: 3 HTTP views (desktop, Googlebot, phone-from-Google) + 3 live browser views
    G->>LI: site: searches for spam words, open results live
    G->>LO: certificate logs, DNS, homepage + inner pages
    G->>VS: phone visit, watch for late JS redirects (needs a live desktop)
  end
  CH-->>DB: findings + screenshots + text diff
  LI-->>DB: findings
  LO-->>DB: findings
  VS-->>DB: findings
  G->>PF: all findings + site history + peer sites
  PF-->>DB: root cause (entry points, why unfixed, checklist)
  G->>TR: all findings
  TR-->>DB: risk score, report EN + TE, HTML, CERT-In PDF, evidence zip (draft email, not sent)
  G->>DB: finish_scan (level, risk); red official site goes to the watchlist
  API-->>A: events stream live to the theatre; verdict event ends the stream
```

Behaviour that matters for correctness (all in `orchestrator.py`, `agents/core/base.py`):

- Every agent runs under `run_with_limits` (step budget `AGENT_MAX_STEPS`, time budget `AGENT_TIME_LIMIT_S`).
  A timeout or network error becomes a `retry_later` finding, never "clean".
- Victim Simulator is skipped, with a visible step, when no live desktop is available.
- If Translator does not finish, the verdict is `unknown`, not green.
- Only a **red** verdict on an official domain adds the site to the watchlist. A later **green** full scan of a listed
  site clears the flag (`_mark_red`, `_clear_on_recheck`).
- Hunts (`build_hunt_graph`), free sitemap sweeps (`build_sweep_graph`), look-alike searches (`build_twins_graph`)
  and root-cause traces (`build_rootcause_graph`) are separate small graphs in the same file.

## 3. Agents

| Agent (folder) | Job | Inputs | Outputs | Tools used |
|---|---|---|---|---|
| Hunter (`agents/hunter`) | Find new suspect sites: rotating search grid, certificate logs, plain-code scoring, AI judge, pivot on gambling brands | Seed queries (default grid) | `suspect_url` leads (never reported as hacked until Chameleon confirms) | `tools/search`, `tools/crtsh`, `tools/scoring`, `tools/sitemap`, `tools/commoncrawl`, LLM |
| Chameleon (`agents/chameleon`) | Show one URL to three visitors and compare | One URL | `cloaking`, `injected_spam`, `redirect_hijack`, `clean`, `retry_later`; up to 3 screenshots, redirect chains, sentence diff in `data.diffs` | `tools/http` (3 profiles), `tools/soft404`, `tools/diff`, `tools/textdiff`, `tools/browser`, LLM judge with rule fallback |
| Librarian (`agents/librarian`) | Find spam pages Google has indexed under the domain, and planted Search Console owner tokens | A domain | `indexed_spam`, `ownership_token`, outbound spam domains | `tools/search` (SerpAPI), `tools/dns` (TXT), `tools/http`, LLM |
| Locksmith (`agents/locksmith`) | Passive look at how an attacker got in or could stay | A domain | `suspicious_subdomain`, `dangling_subdomain`, `outdated_software`, `entry_point`, planted text on subdomains and inner pages | `tools/crtsh`, `tools/dns`, `tools/fingerprint`, `tools/diff`, `tools/http` (as Googlebot), LLM |
| Victim Simulator (`agents/victim_sim`) | Arrive like a phone user from Google; up to five safe actions | A URL | `redirect_hijack` or `clean`, hop chain, screenshots | `tools/browser` (phone profile), LLM chooses from a fixed safe menu |
| Pathfinder (`agents/pathfinder`) | Most likely way in and why it stayed hacked, with confidence | All findings, scan history, peer sites | Root cause: compromise type, ranked entry causes, malware location, checklist, systemic links | `tools/forensics` (`software`, `timeline`, `infra`), NVD, endoflife.date, Wayback, DNS |
| Translator (`agents/translator`) | Score, explain, translate, and build the report files | All findings (JSON) | Verdict (red / amber / green / unknown), EN + TE text, `report.html`, CERT-In PDF, evidence zip with draft email | `risk.py` (rule-based score), LLM, Sarvam (optional), ReportLab |
| Sweeper (`agents/sweeper`) | Free sweep of official sites' own `robots.txt` and sitemaps for gambling-looking URLs; no search quota | Domains (or an auto-picked rotating set) | `suspect_url` leads; never opens the gambling pages | `tools/sitemap`, `tools/scoring` |
| Twin Hunter (`agents/twin_hunter`) | Look-alike domains of an official site | A domain | `lookalike_domain` findings | `tools/crtsh`, `tools/dns`, `tools/rdap`, `tools/http`, text similarity, LLM with rule fallback |
| Campaign analyst (`agents/campaign`) | Cluster spam pages, build the infrastructure graph | Stored spam pages | Campaigns, graph of victims to spam hosts. The `/campaigns` page itself is computed without AI by `apps/api/kavach_api/campaigns.py` | sklearn clustering, embeddings |
| Classifier (`agents/classifier`) | Distilled spam / clean text model (TF-IDF + logistic regression), EN / HI / TE | Page text | `p_spam`, label, language, top terms | scikit-learn. Called by Chameleon on every scan: each visitor view (desktop, Googlebot, phone) gets `p_spam`, label, language and top n-grams in `finding.data["classifier"]` (advisory; it does not change the verdict). Evaluated in `docs/MODEL_CARD.md` |
| Multi-region (`agents/multiregion`) | Compare views from several fetch workers | A URL | `cloaking` with `region_specific` | `infra/fetch-worker`. **Not in the scan graph**; unit-tested only (`tests/multiregion`) |

Agents are loaded lazily by `apps/api/kavach_api/registry.py`, so one broken agent does not stop the API.

## 4. Tools (plain code, no AI)

| Module | What it does |
|---|---|
| `tools/http.py` | Passive fetch with three profiles (`desktop`, `googlebot`, `mobile_google` with a Google referer). Records every redirect hop (HTTP, meta refresh, simple JS). Never runs JavaScript. Refuses binary downloads (APK, exe, zip, PDF). Caps the body at 3 MB. Per-domain throttle, 2 s by default |
| `tools/browser.py` | Leases one of three live desktops, opens the page in headed Chromium with the profile's user agent, takes screenshots. Hacked pages are rendered only here |
| `tools/diff.py`, `tools/textdiff.py` | Visible text, outbound domains, hidden spam blocks (off-screen or `display:none` with spam terms); sentence-level diff between views |
| `tools/scoring.py` | Spam term lists, URL and snippet suspicion score, `is_official` for the five suffixes. Every point is explainable |
| `tools/sitemap.py` | `robots.txt` and sitemaps (including index sitemaps) read as Googlebot; URLs scored, not opened |
| `tools/soft404.py` | Asks for one made-up path so a "200" is not mistaken for proof |
| `tools/forensics/` | Software and version, timeline (Wayback, certificates), hosting infrastructure |
| `tools/search.py`, `crtsh.py`, `dns.py`, `rdap.py`, `commoncrawl.py`, `safebrowsing.py`, `fingerprint.py` | One public source each, with caching, time limits and quota guards (SerpAPI 230 live calls per month) |

## 5. Security layers in the API (`apps/api/kavach_api`)

Middleware order, outermost first: CORS, error boundary, auth, rate limit (set in `create_app`, `main.py`).
Roles, tokens, limits and audit are described in [TRACEABILITY.md](TRACEABILITY.md) (R4) and
[THREAT_MODEL.md](THREAT_MODEL.md).

## 6. Data and files

| Where | What |
|---|---|
| Supabase tables | `domains`, `scans`, `findings`, `evidence`, `watchlist`, `scan_events`, `campaigns`, `spam_pages`, `lookalikes` (`0001_core.sql`), `agent_memory` (`0002`), `users`, `audit_log` (`0003`, append-only for the app role) |
| `DATA_DIR` (default `data/`) | Screenshots under `evidence/<scan_id>/`, reports under `reports/<scan_id>/` (HTML, PDF, zip), replay files, usage ledger, caches |
| Evidence and report routes | Served only from inside those folders; HTML and SVG are sent as plain text with `nosniff`; report HTML is sandboxed (`CSP: sandbox`) |
