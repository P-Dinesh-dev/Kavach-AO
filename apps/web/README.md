# Kavach dashboard (apps/web)

Basic Next.js 16 (App Router, TypeScript, Tailwind v4) dashboard for the Kavach API. The look is intentionally plain. A custom design will replace the styling later, so the data logic is kept separate from the components.

## Run it

Requires Node 20+ and pnpm.

```bash
cd apps/web
pnpm install
cp .env.example .env.local   # optional, the default already points at localhost:8001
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
| `NEXT_PUBLIC_API_URL` | `http://localhost:8001` | Base URL of the Kavach FastAPI backend. Used for REST calls, the WebSocket (`ws://` or `wss://`), evidence images, and report links. |

The dashboard works without the backend. Pages show "API offline" and keep retrying the live connection.

## Pages

| Route | Purpose |
|---|---|
| `/` | Hunt: start a hunt (optional seeds, max queries), stats, India map, recent scans |
| `/scan` | Enter a target (domain or URL), start a scan, go to its theatre |
| `/scan/[id]` | Agent theatre: collapsible agent graph (React Flow), one tile per agent (live noVNC iframe or latest screenshot), live feed, evidence tray, findings, streaming report, verdict box |
| `/scan/[id]/verdict` | Level, risk score, headline, three screenshots (Googlebot, mobile from Google, desktop), findings, links to PDF, HTML and STIX |
| `/watchlist` | Watchlist table |
| `/replay/[id]` | Replays a scan's stored events with the same theatre. Play, pause, reset, 1x / 4x / 16x |
| `/check` | Citizen link check: paste a link, get a colour-coded verdict, plain-English explanation, reasons and a "what to do" line |
| `/health` | Public India web health (no domain names): totals, 90-day stacked bar chart, India map, state x sector table |

## Layout

- `lib/types.ts`: TypeScript mirrors of the backend `Event`, `Finding`, `Verdict`, plus `Scan`, `Desktop`, `WatchItem`, `Stats`, `CheckResult`, `TimeseriesPoint`, `RegionRow`, `LookalikeRow`.
- `lib/api.ts`: `API` base URL, one function per endpoint (including `checkLink`, `getTimeseries`, `getRegions`, `getLookalikes`), `evidenceUrl`, `reportUrl`, `stixUrl`, and the `useScanEvents(scanId)` hook (WebSocket, dedupe by event id, reconnect with backoff).
- `lib/derive.ts`: pure functions that turn events into tiles, findings, report text and verdict.
- `lib/graph.ts`: pure function that turns events into agent graph nodes (idle / running / done / failed / skipped) and animated edges (animated once the source agent has a finding).
- `lib/geo.ts`: centroid table for all 28 states and 8 UTs, name normalisation with aliases, and `mapFeatures` (GeoJSON for the map).
- `lib/health.ts`: pure totals and aggregation helpers for `/health` and the Hunt map.
- `lib/verdicts.ts`: plain-English copy for each link-check verdict, and tone colours.
- `lib/format.ts`: colours and time formatting.
- `components/`: small presentational components. `AgentTheatre` composes them and is shared by the live scan page and the replay page.
- `components/IndiaMap.tsx`: MapLibre GL basemap centred on India. Circles at state centroids, sized by pages scanned, coloured by share compromised. `IndiaMapClient.tsx` loads it with `next/dynamic` and `ssr: false`.
- `components/AgentGraph.tsx`: React Flow view of the agent pipeline. Running nodes pulse (`.kv-pulse` in `app/globals.css`).
- `components/StackedBars.tsx`: plain SVG stacked bar chart, no chart library.

## Map worker (maintenance note)

Turbopack does not bundle MapLibre's worker. `public/maplibre-gl-worker.mjs` is a copy of `node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs`, and `IndiaMap.tsx` calls `setWorkerUrl("/maplibre-gl-worker.mjs")`. After upgrading `maplibre-gl`, copy the file again.

## Assumptions to confirm against the API

- `GET /api/scans`, `/api/scans/{id}/events`, `/api/watchlist`, `/api/desktops` return JSON arrays. `GET /api/scans/{id}` returns the scan plus `findings` and `verdict`.
- `WatchItem` and `/api/stats` shapes are not defined in CONTRACT.md. They render generically. On `/health`, every numeric top-level key of `/api/stats` becomes a totals tile. If there are none, totals come from `/api/stats/regions`.
- `POST /api/check {url}` returns the `CheckResult` shape in `lib/types.ts`.
- `GET /api/stats/timeseries?days=90` returns `[{date, red, amber, green, unknown}]`.
- `GET /api/stats/regions` returns `[{state, sector, scanned, compromised}]` with no domain names. A `null` state is grouped as "Unknown" and left off the map.
- `GET /api/lookalikes` is wired in `lib/api.ts` but has no UI yet.
- Evidence paths may be absolute. `evidenceUrl` keeps only the part after the last `evidence/` segment.
- Pages that depend on the new endpoints (`/check`, `/health`, and the Hunt map) degrade to an error note or an empty map while the API lacks them.
