# Security policy

Kavach is a hackathon project that detects hacked Indian official websites. It handles sensitive findings, so this
file covers two things: how to report a weakness **in Kavach**, and how Kavach itself behaves **towards the hacked
sites it finds**.

## Supported versions

Kavach has no numbered releases yet (`pyproject.toml` says `0.1.0`). Only the latest commit on `main`, which is what
is deployed, receives security fixes:

| Version | Supported |
|---|---|
| `main` (latest commit) and the live deployment | Yes |
| Any older commit or fork | No |

## Reporting a vulnerability in Kavach

Please report privately, not in a public issue.

1. Open a private report: <https://github.com/P-Dinesh-dev/Kavach-AO/security/advisories/new>
2. Say what you found, the steps to reproduce it, and what you think the impact is. Use a test account or your own data.
   Do not include real passwords, keys or other people's personal data.
3. Please do not access other users' data, run denial-of-service or load tests, or test against sites other than your
   own copy of Kavach. The public deployment is a small single VM.

This is a student project with no paid staff and no guaranteed response time. We will read every report, tell you
what we decided, and credit you if you want to be named. The same contact is published as machine-readable
[`security.txt`](apps/web/public/.well-known/security.txt) (served at `/.well-known/security.txt` on the dashboard).

Useful areas: authentication and roles, rate limits, the audit log, file serving (evidence and report routes), the
live-desktop streams, anything that could make Kavach send requests it should not.

## What Kavach protects

| Area | What it does | Where |
|---|---|---|
| Roles | `analyst` and `admin`. Admin-only routes (audit log, users, marking reported, re-check, ownership, backfill) answer `403` to an analyst. Disabling a user cancels their session at once | `apps/api/kavach_api/auth.py`, `users.py` |
| Sessions | HMAC-SHA256 signed tokens, 12 hours; separate 1-hour media tickets for images, reports and the live stream. A session token is not accepted as a media ticket and the other way round | `auth.py` |
| Passwords | bcrypt (cost 12) with a per-user salt, 10 to 72 bytes; same answer and same time for a wrong user and a wrong password; hashes never returned or logged | `users.py` |
| Rate limits | Per user (per IP when signed out): 10 per minute for scans and other heavy starts, 20 per minute for login and the public link check, 300 per minute otherwise; 5 failed logins per minute per IP lock that IP. `429` with `Retry-After` | `ratelimit.py`, `auth.py` |
| Audit log | Time, user, role, action, target, IP, status for logins, scans, user changes, re-checks, and every refused (403) or throttled (429) request. Secret-looking keys are scrubbed. In the database the app role can only insert and read | `audit.py`, `supabase/migrations/0003_users_audit.sql` |
| Input validation | Length and pattern limits on every request body; domains normalised; UUID and path checks on file routes; validation errors never echo a password, key or token | `main.py` |
| Secrets | Only in environment variables or `.env` (git-ignored); tests read no `.env`; model keys and tokens are never logged | `agents/core/settings.py`, `.gitignore` |
| Personal data to models | Emails, phone numbers, Aadhaar, PAN, cards, UPI IDs and IFSC codes are masked before text reaches a hosted model | `agents/core/pii.py` |
| Transport and edge | TLS and HSTS at Caddy; only ports 80 and 443 are published; the live-desktop stream needs a valid ticket and is view-only | `infra/cloud/Caddyfile`, `docker-compose.cloud.yml` |
| Stored evidence | Served only from inside the data folder; HTML and SVG are sent as plain text; report HTML is sandboxed; hacked pages are rendered only in the remote desktops | `main.py`, `tools/browser.py` |
| Database | Row level security on every table; the browser has no policy | `supabase/migrations/` |
| Error handling | An unexpected error becomes `500 {"detail":"Internal error"}`; only the exception type and path are logged | `main.py` (`ErrorBoundary`) |

Known limits are written down in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md), including things that are not yet
done (for example blocking internal addresses in authenticated scans, and security headers on the dashboard).

## Responsible-disclosure policy towards hacked sites

Kavach finds sites that someone else has hacked. The people running those sites are the victims. These are the rules
the code and the team follow. The full reasoning is in [docs/ETHICS.md](docs/ETHICS.md).

1. **Passive evidence only.** Kavach reads public pages the way a visitor, Googlebot or a phone would, plus public
   data (search results, certificate logs, DNS, registration data, web archives, vulnerability databases). It does not
   exploit anything, log in, guess passwords, probe unlinked paths, submit forms, run port scans or download programs.
2. **Evidence stays minimal.** A screenshot, the text difference, the redirect chain and the public indicators. No
   personal data is collected from the hacked site.
3. **Tell the owner and CERT-In first.** A confirmed finding becomes a plain-language report for the site's IT team and a
   CERT-In incident draft. The e-mail is drafted, never sent automatically. A person reviews it and sends it.
4. **No public naming before notice.** The two public statistics routes (`/api/stats/regions`, `/api/stats/timeseries`,
   built in `apps/api/kavach_api/stats.py`) return counts only, never a domain name. Names are visible only to signed-in users. A site is named in public material only after its owner and CERT-In have been told, and
   in demos only if it has been reported or the name is hidden. The lab site used for demos is fictional.
5. **Re-check and close the loop.** Reported sites stay on the watchlist until a later full scan finds them clean.
6. **Say what we do not know.** A timeout or an unreadable page is reported as "retry later", never as clean. The
   likely way in found by Pathfinder is stated with a confidence level; only the site's own logs can confirm it.
7. **Fix mistakes openly.** If Kavach flags a clean site, the finding is removed and the cause is recorded
   (`data/classifier/error_review.csv` lists the known false positives).
8. **Act on a request to stop.** A site owner who asks us to stop checking their domain is removed from future hunts
   and sweeps. This is a commitment of the team; there is no automated opt-out list in the code yet.

### Where this policy is not yet met (checked 2026-12-19)

The GitHub repository `P-Dinesh-dev/Kavach-AO` is **public** (`gh repo view` reports visibility PUBLIC), and some
tracked files name real sites that Kavach found hacked in December 2026:

- `HANDOVER.md` (lists confirmed hacked sites, a campaign, and a suspected look-alike of a national portal),
- `evals/dataset.jsonl` and `evals/results/` (the labelled evaluation set),
- `data/classifier/error_review.csv` (page URLs from the classifier test),
- test fixtures and comments in `tests/`, `agents/hunter`, `agents/locksmith` and `agents/librarian`.

The repository does not record whether each owner or CERT-In had been told before these files were published, so rule 4
cannot be claimed as met for them. Before the project is shown publicly, the team should either confirm notice or
replace the names with masked placeholders. This is tracked as an open action in `docs/ETHICS.md`.
