# Kavach dashboard (apps/web)

Basic Next.js 16 (App Router, TypeScript, Tailwind v4) dashboard for the Kavach API. The look is intentionally plain. A custom design will replace the styling later, so the data logic is kept separate from the components.

## Run it

Requires Node 20+ and pnpm.

```bash
cd apps/web
pnpm install
cp .env.example .env.local   # optional, the default already points at localhost:8000
pnpm dev                     # http://localhost:3000
```

Production check:

```bash
pnpm lint
pnpm build
```

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Base URL of the Kavach FastAPI backend. Used for REST calls, the WebSocket (`ws://` or `wss://`), evidence images, and report links. |

The dashboard works without the backend. Pages show "API offline" and keep retrying the live connection.

## Pages

| Route | Purpose |
|---|---|
| `/` | Hunt: start a hunt (optional seeds, max queries), stats, recent scans |
| `/scan` | Enter a target (domain or URL), start a scan, go to its theatre |
| `/scan/[id]` | Agent theatre: one tile per agent (live noVNC iframe or latest screenshot), live feed, evidence tray, findings, streaming report, verdict box |
| `/scan/[id]/verdict` | Level, risk score, headline, three screenshots (Googlebot, mobile from Google, desktop), findings, links to PDF, HTML and STIX |
| `/watchlist` | Watchlist table |
| `/replay/[id]` | Replays a scan's stored events with the same theatre. Play, pause, reset, 1x / 4x / 16x |

## Layout

- `lib/types.ts`: TypeScript mirrors of the backend `Event`, `Finding`, `Verdict`, plus `Scan`, `Desktop`, `WatchItem`, `Stats`.
- `lib/api.ts`: `API` base URL, one function per endpoint, `evidenceUrl`, `reportUrl`, `stixUrl`, and the `useScanEvents(scanId)` hook (WebSocket, dedupe by event id, reconnect with backoff).
- `lib/derive.ts`: pure functions that turn events into tiles, findings, report text and verdict.
- `lib/format.ts`: colours and time formatting.
- `components/`: small presentational components. `AgentTheatre` composes them and is shared by the live scan page and the replay page.

## Assumptions to confirm against the API

- `GET /api/scans`, `/api/scans/{id}/events`, `/api/watchlist`, `/api/desktops` return JSON arrays. `GET /api/scans/{id}` returns the scan plus `findings` and `verdict`.
- `WatchItem` and `/api/stats` shapes are not defined in CONTRACT.md. They render generically.
- Evidence paths may be absolute. `evidenceUrl` keeps only the part after the last `evidence/` segment.
