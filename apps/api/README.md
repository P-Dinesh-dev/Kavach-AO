# Kavach API and orchestrator

FastAPI app, LangGraph scan/hunt/twins graphs, storage, STIX export, Telegram alerts, watchlist scheduler and the `kavach` CLI. Code lives in `apps/api/kavach_api/`.

## Run

From the repo root, with the venv active or via `.venv/Scripts/python.exe`:

```bash
# API on http://127.0.0.1:8001 (CORS allows http://localhost:3000)
kavach serve --port 8001
# or
uvicorn apps.api.kavach_api.main:create_app --factory --port 8001

# CLI
kavach scan example.gov.in              # URL or bare domain; events print live
kavach hunt --max-queries 20 "satta gov.in"
kavach twins example.gov.in
kavach replay <scan_id> [--no-delay]    # from data/replays/<scan_id>.jsonl

# Citizen Telegram bot (long polling; needs TELEGRAM_BOT_TOKEN, otherwise it prints a note and exits 0)
scripts/py -m apps.telegram_bot
```

Settings come only from `agents.core.get_settings()` (the `.env` file). The API never prints or returns secret values.

- **Store:** `DATABASE_URL` set and reachable → Postgres (`PgStore`, `statement_cache_size=0`, events batched every 0.5 s or 50 events). Otherwise `MemoryStore`, with a warning in the log.
- **Scheduler:** set `KAVACH_SCHEDULER=1` to re-scan the watchlist in-process. `KAVACH_RECHECK_S` sets the interval (default 21600 s). Temporal is the planned upgrade.
- **Missing agents:** if an agent module is absent or broken, its step records a `retry_later` finding and the scan still finishes. `GET /api/health` shows which agents import.
- **Live desktops:** if `tools.browser` cannot be imported, or no desktop answers, agents run HTTP-only and the scan says so.

## Conventions

- All ids are UUID strings. Times are ISO 8601 in UTC.
- A **verdict** is `{target, risk_score, level, headline}`, with `level` one of `red | amber | green | unknown`.
- **Evidence** `url` is a relative API path (`/api/evidence/<path>`) when the file lives under the evidence folder, otherwise `null`.
- Errors are JSON `{"detail": "..."}` with status 400 (bad input) or 404 (not found).

## Endpoints and response shapes

Every endpoint is under `/api`.

### `POST /api/scans`
Body: `{"target": "https://site.gov.in/page"}` or `{"target": "site.gov.in"}`. A bare domain becomes `https://site.gov.in/`.

Returns `200` `{"scan_id": "9b1f...-uuid"}`. The scan runs in the background. Subscribe to `/api/ws/scans/{scan_id}` for events.

Returns `400` `{"detail": "target is not a valid domain name"}` for bad input.

### `GET /api/scans?limit=100`
Returns an array (newest first, max 500) of scan rows:

```json
[{
  "id": "9b1f0c2e-...", "domain": "site.gov.in", "target": "site.gov.in",
  "kind": "scan", "started": "2026-12-09T10:00:00+00:00", "finished": "2026-12-09T10:02:11+00:00",
  "risk_score": 82, "level": "red", "headline": "Gambling spam injected into the homepage",
  "status": "done"
}]
```

`kind` is `scan | hunt | twins`. `status` is `running | done | failed`. `risk_score`, `level`, `headline`, `finished` are `null` until the scan finishes. Hunt and twins rows have `domain` `"hunt"` or the twin domain.

### `GET /api/scans/{id}`
Returns `{scan, findings, verdict}`:

```json
{
  "scan": { "...same fields as a scan row above..." },
  "findings": [{
    "id": 12, "scan_id": "9b1f...", "agent": "chameleon", "kind": "cloaking",
    "severity": 90, "summary": "Googlebot sees gambling links that visitors do not",
    "url": "https://site.gov.in/", "data": {"similarity": 0.12},
    "created_at": "2026-12-09T10:01:03+00:00",
    "evidence": [{
      "id": 7, "type": "screenshot", "file_path": "C:/.../data/evidence/9b1f.../desktop_googlebot.png",
      "content": null, "captured_at": "2026-12-09T10:01:02+00:00",
      "url": "/api/evidence/9b1f.../desktop_googlebot.png"
    }]
  }],
  "verdict": {"target": "site.gov.in", "risk_score": 82, "level": "red", "headline": "Gambling spam injected into the homepage"}
}
```

- `verdict` is `null` until the scan has a level.
- Evidence `type` is `screenshot | redirect_chain | url | html | search_result`. `html` covers report files.
- Returns `404` `{"detail": "scan not found"}` when unknown.

### `GET /api/scans/{id}/events`
Replay. Returns an array of events in time order:

```json
[{
  "id": "a1b2...hex", "scan_id": "9b1f...", "agent": "chameleon",
  "type": "step", "message": "Opening the page as Googlebot",
  "data": {"n": 2}, "ts": "2026-12-09T10:00:05+00:00"
}]
```

`type` is one of: `status`, `step`, `tool_call`, `tool_result`, `llm_call`, `finding`, `screenshot`, `cursor`, `click`, `type`, `navigate`, `desktop`, `report_chunk`, `verdict`, `error`, `log`. `agent` is an agent name or `orchestrator`. Returns `404` for an unknown scan.

### `WS /api/ws/scans/{id}`
Sends the backlog first, then live events. Each WebSocket message is one event object in the shape above. When the scan finishes and the queue is drained, the server closes the socket normally (code 1000). A scan that is not live in this process (finished long ago, or after a restart) is replayed from the store and closed. An unknown id closes with code 1008.

### `POST /api/hunts`
Body: `{"seeds": ["satta gov.in", "online rummy"], "max_queries": 20}`. Both fields are optional. `max_queries` is 1 to 200.

Returns `200` `{"scan_id": "..."}`. The hunt finds suspects, then confirms up to 3 official suspects with Chameleon, one at a time. The scan row has `kind: "hunt"`, and its `headline` gives the counts.

### `GET /api/watchlist`
Returns an array of watch items, one per domain, newest check first:

```json
[{
  "id": 3, "domain": "site.gov.in",
  "first_confirmed": "2026-12-01T08:00:00+00:00",
  "last_checked": "2026-12-09T10:02:11+00:00",
  "still_compromised": true,
  "reported_to_certin": null,
  "last_scan_id": "9b1f...",
  "notes": null
}]
```

### `GET /api/stats`
Counts only. No domain names.

```json
{
  "total_scans": 42,
  "by_level": {"red": 7, "amber": 3, "green": 25, "unknown": 7},
  "by_suffix": {"gov.in": 30, "nic.in": 8, "ac.in": 4},
  "watchlist_count": 7
}
```

Counts cover scans of `kind: "scan"` only. `by_suffix` keys are `gov.in`, `nic.in`, `ac.in`, `edu.in`, `res.in`, or the last label (for example `com`), or `unknown`.

### `GET /api/desktops`
Returns an array, one per configured desktop:

```json
[{"id": "desktop1", "novnc_url": "http://127.0.0.1:6081/vnc.html?autoconnect=1&view_only=1&resize=scale", "busy": false, "agent": null}]
```

`busy` comes from the pool's lease state. `agent` is always `null` for now, because `BrowserPool` does not record which agent holds a lease. The WebSocket endpoint and Playwright endpoints are never returned.

### `GET /api/evidence/{path}`
Serves one file under the evidence folder (`settings.evidence_dir`). `path` is relative to that folder, with forward slashes. The path is resolved and must stay inside the folder, so traversal (`..`, absolute paths, symlinks out) returns `404`.

Files with `.html`, `.htm`, `.xhtml`, `.svg` or `.xml` are served as `text/plain`, with `X-Content-Type-Options: nosniff`. Hacked pages are never rendered from this origin.

### `GET /api/reports/{scan_id}.html` and `GET /api/reports/{scan_id}.pdf`
Serves the translator's report from `data/reports/{scan_id}/`. Responses carry `Content-Security-Policy: sandbox`, so report HTML cannot run scripts. Returns `404` until the report exists (the PDF needs `weasyprint`).

### `GET /api/stix/{scan_id}`
A STIX 2.1 bundle, `Content-Type: application/stix+json;version=2.1`. The bundle contains:
- an `identity` for Kavach,
- an `indicator` (pattern `[url:value = '...']` or `[domain-name:value = '...']`) plus an `observed-data` for each confirmed URL and domain (findings of kind `cloaking`, `injected_spam` or `redirect_hijack`),
- a `report` that references them.

It validates with `stix2.parse`. Returns `404` for an unknown scan.

### `GET /api/health`
Booleans only. No secret values are ever returned.

```json
{
  "status": "ok",
  "store": "postgres",
  "db": true,
  "desktops": {"configured": 3, "reachable": false},
  "model_keys": {"groq": true, "gemini": true, "openrouter": true, "paid_model": false,
                 "serpapi": true, "brave": false, "sarvam": false, "safe_browsing": false,
                 "langfuse": true, "telegram": false},
  "agents": {"chameleon": true, "hunter": false, "librarian": true, "locksmith": true,
             "translator": true, "twin_hunter": false},
  "scheduler": false
}
```

`store` is `postgres` or `memory`. `db` is true only when Postgres answered a ping. `desktops.reachable` is true when any desktop's WebSocket port accepts a connection (2 s check).

### `POST /api/check`
Citizen link check. Body: `{"url": "https://site.gov.in/page"}`. A bare domain gets `https://`. Passive only: one Google Safe Browsing lookup and one plain HTTP fetch of the page as a phone visitor from Google. No browser, no login, no form. Answers in under about 15 s. Nothing is stored as a scan.

Returns `200`:

```json
{
  "url": "https://incometax-refund.in/apply", "host": "incometax-refund.in",
  "verdict": "lookalike",
  "reasons": ["This looks like a fake copy of an official site. Do not enter personal or payment details.",
              "This is not an official government domain. It imitates incometax.gov.in."],
  "official": false, "on_watchlist": false, "lookalike_of": "incometax.gov.in",
  "safe_browsing": {"checked": true, "threats": []},
  "quick": {"status": 200, "final_url": "https://incometax-refund.in/apply", "redirect_chain": [],
            "spam_terms": [], "title": "Income Tax Refund", "error": null},
  "checked_at": "2026-12-10T10:00:00+00:00"
}
```

- `verdict`, in priority order: `compromised` (watchlist entry still open, or the phone-visitor view shows spam or an off-site redirect and a soft-404 probe does not explain it) · `dangerous` (Safe Browsing threat) · `lookalike` · `unknown` (check incomplete, or spam seen but not confirmed) · `official` (official suffix, nothing found) · `no_known_issues` (other domain, nothing found). A failed or slow step is never `safe`.
- `threats` values: `MALWARE`, `SOCIAL_ENGINEERING`, `UNWANTED_SOFTWARE`, `POTENTIALLY_HARMFUL_APPLICATION`. `safe_browsing.checked` is `false` when no key is set or the lookup failed (`safe_browsing` then has no error text).
- `quick.error` is an extra field: `null`, or a short reason such as `"timed out"`. `title` is page text: render it as text only.
- `lookalike_of` comes from the built-in portals plus scanned and watchlisted official domains. It is a strict heuristic: generated typo, suffix and homoglyph variants, a close fuzzy match to the brand, or the brand as a whole word next to phishing-style words (`refund`, `kyc`, `update`, ...). Generic words such as `education` never match by word, so private colleges are not flagged.
- `400` `{"detail": "..."}` for input that cannot be checked: non-http(s) schemes, credentials in the URL, bad ports, and loopback, private, link-local or local-only hosts (unless `allow_lab_targets`).
- `429` `{"detail": "..."}` with `Retry-After: 60` after 10 checks per client IP per minute (in memory, one process).

### `GET /api/stats/timeseries?days=90`
Scans per day by level, oldest first, one entry for every day in the window (zeros included). `days` is clamped to 1 to 365. Counts `kind: "scan"` only. Unfinished scans count as `unknown`.

```json
[{"date": "2026-12-09", "red": 2, "amber": 1, "green": 5, "unknown": 0}]
```

### `GET /api/stats/regions`
Distinct domains per state and sector. `compromised` counts domains that were ever `red`. No domain names. `state` comes from the domains table, else a name guess (`"unknown"` when unsure). `sector` is `education | research | government | other`. Groups of one can point at a single site, so the dashboard should hide small groups.

```json
[{"state": "Odisha", "sector": "government", "scanned": 3, "compromised": 1}]
```

### `GET /api/lookalikes?limit=200`
Rows of the `lookalikes` table, newest first (max 500): `{id, domain, resembles, similarity, age_days, first_seen, verdict, data}`. Empty until something writes to the table.

## Telegram bot

`scripts/py -m apps.telegram_bot` polls the Bot API over httpx (no extra package). Commands: `/start` (what Kavach is, and that it is passive), `/check <link>`. Any message with an `http(s)` link gets the same check. Replies are plain English with the verdict and up to four reasons. Each chat is limited to 10 checks a minute. The bot never logs message text, only the host and verdict of a check.

## Events and the live feed

Every agent step goes through an `Emitter`. The sinks are:
1. `Broadcaster`: per-scan backlog and WebSocket subscriber queues. It only buffers scans the API has opened.
2. `ReplayRecorder`: appends one JSON event per line to `data/replays/{scan_id}.jsonl`. The file closes when the orchestrator reports `done` or `failed`.
3. `StoreSink`: writes to Postgres in batches, or to memory.

A failing sink never reaches the agent.

## Tests

Offline. Uses `MemoryStore`, `FakeLLM`, and fake agents injected through the registry:

```bash
.venv/Scripts/python.exe -m pytest tests/api -q
.venv/Scripts/python.exe -m ruff check apps/api tests/api
```
