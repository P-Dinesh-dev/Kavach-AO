# Feasibility

Kavach is already running. This page says what it costs, what limits it, and how it could move into CERT-In, NIC or a
state IT department. Every number comes from the team's own deployment and measurements.

## Technical feasibility

| Question | Answer | Evidence |
|---|---|---|
| Does it work on real sites? | Yes. 62 distinct compromised official hosts found in 10 days (9-19 Dec 2026): 11 `.gov.in` / `.nic.in`, 49 `.ac.in` / `.edu.in` / `.res.in`. 174 runs (84 full scans, 22 hunts), 962 findings | Live database |
| Can it be checked by someone else? | One command runs 1,009 offline tests at 87.6% coverage; an end-to-end test covers the main flow; CI runs ruff, mypy, pytest, web lint and build, and a Docker build | `scripts/test.sh`, `tests/e2e/test_main_flow_e2e.py`, `.github/workflows/ci.yml` |
| Is the detection accurate? | Precision 0.922, recall 0.940 on 100 held-out real pages (English), with confidence intervals and every error reviewed | `docs/EVALUATION_CLASSIFIER.md` |
| Is it fast enough? | Quick scan: 5 of 5 under 2 minutes (p50 94 s). Deep scan: p50 144 s | `docs/evidence/SCAN_TIME.md` |
| Does it depend on hard-to-get parts? | No local models and no GPU. Hosted models (Groq, Gemini, OpenRouter) with rule-based fallbacks; Postgres on Supabase; plain Docker | `agents/core/llm.py`, `docker-compose.cloud.yml` |
| What breaks if a provider fails? | The agent falls back to rules, or reports "unknown" or "retry later". It never reports "clean" because something failed | `agents/core/base.py`, ADR 0003 |

## Operational feasibility

- **One small VM.** The API, Caddy, Redis, three headed-Chromium desktops with noVNC and a fast-fetch worker run in Docker
  Compose on an Azure B2as_v2 VM in Central India (`docker-compose.cloud.yml`).
- **Auto-shutdown at night** keeps the bill down; the dashboard on Vercel stays up and reads the database.
- **Deploy is scripted** (`scripts/deploy-cloud.sh`, `infra/README.md`, `HANDOVER.md`).
- **Staffing.** Disclosure stays human: a person reviews the evidence and sends the CERT-In e-mail. The software drafts it and never sends it.
- **Roles and audit.** Analysts scan; admins manage users and reports; every action is in an append-only audit log.

## Cost

| Item | Cost per month | Basis |
|---|---|---|
| Azure B2as_v2 VM | About INR 8 per hour while running. At 12 hours a day: about INR 2,900. Always on: about INR 5,800 | Facts: ~INR 8/hour with night auto-shutdown. The two totals are 8 x 360 h and 8 x 720 h |
| Vercel (dashboard) | INR 0 | Free tier |
| Supabase (Postgres + pgvector) | INR 0 | Free tier |
| LLMs (Groq, Gemini, OpenRouter) | INR 0 | Free tiers |
| SerpAPI | INR 0 | Free plan, 250 searches a month |

| Per action | Search calls | Money | Basis |
|---|---|---|---|
| Quick or Deep scan of one site | 1 to 3 (Deep) | INR 0 extra. VM share about INR 0.2 (94 s) to 0.4 (175 s) | Derived: 8 / 3600 x seconds |
| Hunt (finds new sites) | 8 to 12 | INR 0 extra within the free plan | Facts |
| Free sitemap sweep | 0 | INR 0 extra | `agents/sweeper` reads only the site's own files |

Within 250 searches a month, that is roughly 20 to 30 hunts, or 80 to 250 Deep scans, or a mix. A paid search plan removes
the limit; the quota guard (`tools/search.py`) stops at 230 live calls so the free plan is never exceeded.

## Scaling path

1. **Today.** One VM, three live desktops, one API instance. Enough for this team's checks.
2. **More throughput.** Add desktops (each is one container, `infra/desktop/Dockerfile`) and fetch workers in other regions (`infra/fetch-worker/`). The Go fetcher (`services/fetcher-go/`) already batches fetches.
3. **More than one API instance.** Move the rate-limit counters from process memory to Redis (already provisioned) and run workers behind Caddy.
4. **Search quota.** Use the free Sweeper (sitemaps, no search quota) for breadth, and a paid search plan for the Librarian and Hunter.
5. **Database.** Supabase Postgres scales with the plan; the schema is plain SQL (`supabase/migrations/`).

## Deployment path for CERT-In, NIC and state IT departments

| Option | What the department runs | What they get |
|---|---|---|
| **A. Hosted by the team, department as a user** | Nothing. Staff get analyst or admin accounts | Dashboard, reports, watchlist, immediately |
| **B. Self-hosted in a government cloud** | `docker compose` from the repo on a VM (`docker-compose.cloud.yml`), their own Postgres, their own model keys | Data stays inside the department. The same code, the same tests |
| **C. Feed into an existing SOC** | Read-only API: `GET /api/watchlist`, `/api/scans`, and STIX 2.1 export `GET /api/stix/{scan_id}` | Findings in the department's own tooling |

Steps for A or B: create accounts (`KAVACH_ADMIN_USER`, `KAVACH_ANALYST_USER`), set model and search keys in `.env`, set `KAVACH_SECRET`, run the setup script, and turn on the re-check scheduler (`KAVACH_SCHEDULER=1`). Everything else is in the README.

## Legal and ethical feasibility of passive scanning

- **What Kavach sends.** GET requests that any visitor or crawler could send: a normal browser, Googlebot's user agent, and a phone arriving from Google. One request per server every 2 seconds. No logins, no password guessing, no exploitation, no form submission, no APK downloads, no port scans, no probing of unlinked paths (`tools/http.py`, ADR 0002).
- **What it stores.** A screenshot, the text difference, the redirect chain and public indicators. No personal data is collected from the hacked site. Personal details are masked before text reaches a hosted model (`agents/core/pii.py`).
- **Who decides.** A confirmed finding becomes a report for a person to review. The CERT-In e-mail is a draft that is never sent by the software.
- **Stopping on request.** A site owner who asks us to stop is removed from future hunts and sweeps. This is a team commitment; there is no automated opt-out list in the code yet.
- **A caution.** The Googlebot user agent is sent from our own address, not Google's. Some sites may serve it something different from real Googlebot. We record this caveat when a site blocks it (`docs/ETHICS.md`, section 4).
- **Not legal advice.** We have not had the approach reviewed by a lawyer. A department adopting Kavach should confirm the legal basis for scanning public pages under its own rules.

Full reasoning: [`ETHICS.md`](ETHICS.md), [`../SECURITY.md`](../SECURITY.md), [`THREAT_MODEL.md`](THREAT_MODEL.md).
