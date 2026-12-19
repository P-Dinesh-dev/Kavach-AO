# ADR 0002: Passive-only scanning

Status: accepted.

## Context

Kavach looks at sites that someone else has hacked. The people running them are victims. Active testing (guessing paths,
logging in, submitting forms, running port scans) could harm them, could be illegal, and would make Kavach an attack tool.

## Decision

Kavach sends only **GET requests that a normal visitor or crawler could send**, plus lookups in public data (search
results, certificate logs, DNS, registration data, web archives, vulnerability databases).

- No logins, no password guessing, no exploitation, no form submission, no port scans.
- No guessing of paths that nothing links to. Sitemaps, `robots.txt`, linked pages, subdomains and Google's index are read.
- Binaries (APK, exe, zip, PDF) are never downloaded (`tools/http.py`).
- 2 seconds between requests to one server (`PER_DOMAIN_MIN_INTERVAL_S`).
- Private and internal addresses are refused on every fetch hop (SSRF guard).
- Hacked pages are rendered only inside the remote browser containers (`tools/browser.py`, `infra/desktop/`).
- The CERT-In e-mail is drafted, never sent (`agents/translator/certin.py`).

## Alternatives considered

| Option | Why not |
|---|---|
| Probe common hidden paths (`/wp-admin`, backup files) | Closer to scanning; could be mistaken for an attack. The requirement "common hidden paths" is met through sitemaps and linked and indexed pages instead |
| Log in to Search Console on the owner's behalf | Needs the owner's consent; planned only for verified owners (`docs/FUTURE_SCOPE.md`) |
| Run vulnerability scanners to confirm the entry point | Active. Pathfinder uses public version data (NVD, endoflife.date) instead and says the cause is "likely" |

## Consequences

- A spam page that no sitemap, link or Google result mentions is not found (`docs/LIMITATIONS.md`, item 3).
- Root cause is likely, not certain, without the owner's logs.
- Legal and ethical risk is small and easy to explain (`docs/ETHICS.md`, `SECURITY.md`, `docs/THREAT_MODEL.md`).
- Tests enforce it: `tests/sweeper/test_sweeper.py::test_gambling_urls_are_never_requested`, `tests/tools/test_http_ssrf_default.py`.
