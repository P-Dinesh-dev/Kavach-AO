# Threat model

Scope: Kavach itself (dashboard, API, agents, live desktops, database) and the ways someone could misuse it.
Written 2026-12-19 from the code. "Mitigation" means a control that exists in the repository; "Residual risk" is what
is left, stated plainly. Nothing here was penetration-tested by an outside party.

## 1. What we protect

| Asset | Why it matters | Where it lives |
|---|---|---|
| User accounts and roles | Admin can read the audit log, create users, mark sites reported | `users` table (bcrypt hashes), `apps/api/kavach_api/users.py` |
| Session secret `KAVACH_SECRET`, access key | Signs every session and media token; the access key logs in as admin | `.env` on the VM only |
| Provider keys (Groq, Gemini, OpenRouter, SerpAPI, Supabase, Telegram) | Cost, quota, data access | `.env` on the VM only |
| Findings, screenshots, reports, watchlist | Unreported hacked sites are sensitive until the owner is told | Supabase, `DATA_DIR` |
| Audit log | Proof of who did what | `audit_log` table (append-only for the app role) |
| Live desktops | They render hacked, possibly hostile pages | 3 containers (`infra/desktop`) |
| Goodwill of the scanned sites | A tool that looks like an attack harms the owners it tries to help | Passive design, throttle |

Trust boundaries: browser to Caddy (internet); Caddy to API (compose network); API to desktops (compose network);
API and desktops to the scanned websites and to public data sources (internet, untrusted content); API to hosted
model providers; API to Supabase.

## 2. STRIDE table

| ID | Category | Threat | Mitigation in the repo | Residual risk |
|---|---|---|---|---|
| T-1 | Spoofing | Guess or stuff passwords; use a stolen token | bcrypt cost 12, same message and time for unknown user (`users.py`); 5 failed logins per minute per IP then 429 even with the right password (`auth.py` `LoginLimiter`); every failure audited (`login_failure`); tokens HMAC-signed, 12 h, constant-time compare; a disabled user's token stops working at once (`_is_active` in `main.py`) | No multi-factor login. The legacy shared access key logs in as admin (`owner`) and has no per-person trail: retire it when named admins exist. Tokens are stateless, so a stolen token works until it expires or the user is disabled. Behind Caddy the API may see Caddy's address instead of the visitor's: see T-10 |
| T-2 | Spoofing | Forged or replayed media tickets for evidence, reports, noVNC | Ticket is signed and expires in 1 h; a session token is not a media ticket and the reverse (tests `tests/api/test_auth.py::test_session_token_is_not_accepted_as_media_ticket`, `::test_tampered_token_rejected`, `::test_expired_tokens_rejected`); noVNC websockets pass Caddy `forward_auth` (`infra/cloud/Caddyfile`) | A ticket is in a URL query (`?t=`), so it can end up in a browser history or an access log until it expires. It is read-only and not tied to one user |
| T-3 | Tampering | Change findings, verdicts or the watchlist | Every route except 7 named public ones needs a signed session; marking reported, re-check and ownership need admin (`auth.py` `ADMIN_ROUTES`); Supabase tables have row level security with no browser policy (`supabase/migrations/0001_core.sql`) | One API process holds the database login, so a code-execution bug in the API would expose the database. No separate write-only role |
| T-4 | Tampering | Path traversal or content injection through evidence and report routes | `GET /api/evidence/{path}` resolves the path and requires it inside the evidence folder; report ids must be UUIDs; HTML, SVG and XML are sent as `text/plain` with `nosniff`; report HTML carries `CSP: sandbox` (`main.py`); the PDF and zip builders reject unsafe scan ids (`agents/translator/certin.py`) | Screenshots and the text of hacked pages are third-party content; they are shown as images and escaped text, not as live HTML |
| T-5 | Tampering / Elevation | **Server-side request forgery through a scan target**: a signed-in analyst submits a domain that resolves to an internal address (for example the cloud metadata address), or a page that redirects there, and Kavach's fetcher or the browser desktops request it | Targets must be valid domain names, IP literals are refused unless `ALLOW_LAB_TARGETS` is on, and the public deployment sets it to `false` (`orchestrator.py` `normalize_target`, `docker-compose.cloud.yml`). The public link check does block private and reserved addresses on every redirect hop (`tools/http.py` `block_private`, `apps/api/kavach_api/check.py` `ensure_public`) | **Open gap.** Authenticated scans call `tools.http.fetch` without `block_private`, so a hostname that resolves to a private address, or a redirect to one, is not stopped. Exposure is limited to signed-in users and to reading responses through findings, but the fix is small: turn `block_private` on for agent fetches and for browser navigation when lab mode is off |
| T-6 | Repudiation | A user denies starting a scan or changing a site | Audit log: time, user, role, action, target, IP, status; written for logins, scans, hunts, user changes, re-checks, 403 and 429; secrets scrubbed; Postgres role cannot update or delete rows (`audit.py`, `supabase/migrations/0003_users_audit.sql`) | An audit write that fails is logged and the request continues (by design, so auditing cannot take the API down), so a gap is possible during a database outage. Memory-store mode (no database) loses the log on restart |
| T-7 | Information disclosure | Leak password hashes, keys or personal data through the API, logs or errors | `public_user` never returns the hash; validation errors drop `input` for password, key and token fields; audit `scrub`; error boundary logs only exception type and path; health shows key presence as true or false only; PII masking before any text reaches a hosted model (`agents/core/pii.py`); Langfuse and logs get counts, not text | `GET /api/health` is public and shows which providers are configured (booleans) and which agents load. Telegram alerts contain the domain and headline of a red site. Hosted model providers do receive public page text and URLs |
| T-8 | Information disclosure | Unreported hacked sites exposed to the public before owners are told | Public routes return counts only (`stats.py` `regions`, `timeseries`); site names need a signed session | The public GitHub repository names some real sites (`SECURITY.md`, "Where this policy is not yet met"). Dashboard session tokens are kept in browser `localStorage` and the Vercel app sets no CSP or other security headers (`apps/web/next.config.ts`), so a script-injection bug in the dashboard would expose the token |
| T-9 | Denial of service | Flood the API, start many scans, exhaust model or search quota, tie up the three desktops | Sliding-window limits: 10 per minute for scan, hunt, sweep, twins and root-cause starts; 20 per minute for login and the public link check; 300 per minute otherwise (`ratelimit.py`). SerpAPI hard stop at 230 live calls per month (`tools/search.py`). Per-agent step and time budgets (`agents/core/base.py`). Politeness throttle to scanned sites (`PER_DOMAIN_MIN_INTERVAL_S`). Body caps: 3 MB per fetched page, 20,000 characters for the PII demo | Limits are per process memory and per user, so a user with several accounts, or many unauthenticated callers on the public routes (`/api/check`, `/api/health`), is limited only per IP. One small VM (2 vCPU, 8 GB), so a determined flood would still hurt |
| T-10 | Denial of service / Repudiation | Wrong client IP behind the proxy: all visitors share one rate-limit and lockout bucket, and the audit log shows the proxy's address | None found. The API image starts `uvicorn` with no `--forwarded-allow-ips` and compose sets no `FORWARDED_ALLOW_IPS` (`infra/api/Dockerfile`, `docker-compose.cloud.yml`), so uvicorn trusts forwarded headers only from 127.0.0.1 | **Not verified on the live system.** If Caddy's compose address is seen as the client, five wrong logins from anyone lock the login for everybody for a minute, and the audit IP column is not the user's address. Check the IP column in the Admin audit log |
| T-11 | Elevation of privilege | An analyst reaches admin routes | Role is read from the signed token, never from the request body; admin routes are matched by method and path pattern in the middleware, before any handler runs; refusals are audited (tests `test_analyst_is_refused_admin_routes`, e2e analyst 403 on `/api/audit`) | The admin route list is a hand-kept pattern list: a new admin route must be added to `ADMIN_ROUTES` or it is open to analysts. `/api/models/retrain` is listed there but does not exist yet |
| T-12 | Elevation of privilege | Hacked page content attacks the browser that renders it, or breaks out of the desktop container | Hacked pages are rendered only in remote headed-Chromium containers, never in the analyst's browser; containers run as the non-root `pwuser`, with a memory cap; the stream is view-only; Kavach never downloads binaries (`tools/http.py` refuses APK, exe, zip, PDF) and never submits forms or logs in | Chromium zero-days are possible. The desktop shares the compose network with the API, Redis and the Go fetcher: a browser escape would reach them |
| T-13 | Tampering | Prompt injection: a hacked page contains text that tells the model what verdict to give | Rules run first and can veto the model: a model "clean" is overridden by a redirect hijack, and a model "spam" with no rule evidence is downgraded to "unsure" (`agents/chameleon/agent.py`, tests `test_redirect_hijack_via_js_hop_overrides_ai_clean`, `test_llm_failure_uses_rules`); model output must match a schema (`agents/core/llm.py`); Victim Simulator can only pick from a fixed safe menu (`agents/victim_sim`); no model output is run as code | A well-crafted page could still push a borderline case either way, which is why the verdict page shows evidence for a person to read |
| T-14 | Supply chain | Malicious or vulnerable dependency | Lockfiles (`uv.lock`, `apps/web/pnpm-lock.yaml`); CI uses `--frozen` installs; images built in CI | No automated dependency or vulnerability scan and no signed images. Not measured |

## 3. Abuse cases: using Kavach to attack sites

| Abuse case | Why it does not work, or how far it goes |
|---|---|
| "Use Kavach as a scanner to find holes in a site" | Kavach has no code that tests a vulnerability. It sends no exploit payloads, no fuzzing, no port scans, no brute force and no login attempts. Pathfinder works from what the page, DNS and public databases already say (a version string matched to public advisories) and states that only the site's own logs can confirm a way in (`agents/pathfinder/agent.py`) |
| "Use it to find unlinked admin panels and backups" | Paths are never guessed. Only the home page, pages the site links, sitemap URLs, and pages Google has indexed are read. One made-up path is requested per scan to detect soft-404s; `readme.html` and `CHANGELOG.txt` are read for version only (`tools/soft404.py`, `tools/fingerprint.py`) |
| "Use it to flood a site" | Per-site gap of 2 s between requests (a quarter of that between subdomains of one organisation), the agent step and time budgets, a page cap of 3 MB, and 10 scan starts per minute per user. Sitemap sweeps never open the gambling pages they find (`tests/sweeper/test_sweeper.py::test_gambling_urls_are_never_requested`) |
| "Use it to spread or host the spam" | Kavach stores URLs, page text and screenshots as evidence and does not republish them: evidence is served as images or plain text behind a login, and reports are escaped. Gambling links are recorded as domains and are not crawled. A spam destination is loaded only when a visitor view is redirected there, and then only inside the remote desktop |
| "Use the live desktops as a free anonymous browser" | The desktop is leased only inside an agent run; there is no endpoint that takes a free-form URL and returns a session. The noVNC stream is view-only and ticketed |
| "Use the public link check to probe internal networks" | `POST /api/check` refuses private, loopback, link-local and reserved addresses on every redirect hop and answers "unknown" when it cannot decide. It is rate-limited to 20 per minute per IP |
| "Use the report generator to defame a site" | A report is a draft: PDF marked "DRAFT, not submitted", reporter fields left blank, e-mail to CERT-In written to a file and never sent. Findings carry evidence a person must read, and a timeout is "retry later", not "clean" or "hacked" |
| "Use look-alike search to build phishing domains" | Twin Hunter only lists names that already exist in certificate logs or DNS. It generates candidate names to look them up, not to register them. A live candidate gets a plain GET (and optional screenshots in the remote desktop), never a local browser, and nothing is submitted |
| "Use a stolen analyst token to scan arbitrary targets (SSRF)" | See T-5. This is the one abuse path that is not closed |

**Why the passive design is the main control.** Every outbound request Kavach makes is one a normal visitor, a search
crawler, or a public-data client could make: a GET with a browser or Googlebot user agent, a DNS lookup, a certificate-log
query, a search query. If a request could change state on the target (a POST, a login, a form, a guessed admin path,
a file download), the code does not contain it. That means a misused Kavach has the reach of a web browser plus a search
engine, not of an attack tool. The remaining risks are volume (handled by throttles and limits) and the internal-address
gap in T-5.

## 4. Open actions, in priority order

1. T-5: block private and reserved addresses in authenticated scans (HTTP fetch and browser navigation), keeping the
   lab exception behind `ALLOW_LAB_TARGETS`.
2. T-10: confirm the client IP the API sees behind Caddy; if it is the proxy's address, set `--forwarded-allow-ips`
   for the Caddy network.
3. T-8: add security headers and a content security policy to the dashboard; confirm owner notice or mask site names in
   public files (see `SECURITY.md`).
4. T-1: retire the shared access key for named admin accounts.
5. T-14: add a dependency vulnerability check to CI.
