# Lighthouse accessibility evidence (R5)

Mobile form factor, 360 x 780 viewport, Lighthouse accessibility category only, run against the UI 2 dashboard
(local `next dev` reading live API data) on 2026-12-19. Raw JSON: `reports/lighthouse/` (regenerate with the
command below). After this run the watchlist badge green was darkened (`--color-ok-ink`, `lib/format.ts`) to fix
its one remaining contrast item.

| Screen | Accessibility | Lighthouse | Run (UTC) | Audits not passed |
|---|---|---|---|---|
| `/admin` | **100** | 13.9.0 | 2026-12-19T12:36:16 | none |
| `/campaigns` | **100** | 13.9.0 | 2026-12-19T12:35:01 | none |
| `/check` | **100** | 13.9.0 | 2026-12-19T12:33:25 | none |
| `/evidence` | **100** | 13.9.0 | 2026-12-19T12:33:59 | none |
| `/guide` | **100** | 13.9.0 | 2026-12-19T12:36:05 | none |
| `/health` | **100** | 13.9.0 | 2026-12-19T12:35:42 | none |
| `/` | **100** | 13.9.0 | 2026-12-19T12:32:44 | none |
| `/login` | **100** | 13.9.0 | 2026-12-19T12:36:27 | none |
| `/memory` | **100** | 13.9.0 | 2026-12-19T12:35:29 | none |
| `/rootcauses` | **100** | 13.9.0 | 2026-12-19T12:34:36 | none |
| `/scan` | **100** | 13.9.0 | 2026-12-19T12:33:36 | none |
| `/theatre` | **100** | 13.9.0 | 2026-12-19T12:33:46 | none |
| `/twins` | **100** | 13.9.0 | 2026-12-19T12:35:14 | none |
| `/usage` | **100** | 13.9.0 | 2026-12-19T12:35:53 | none |
| `/watchlist` | **96** | 13.9.0 | 2026-12-19T12:34:49 | color-contrast |

Target: >= 90 on every screen. Result: every screen >= 96, 14 of 15 at 100.

```
pnpm dlx lighthouse@13.9.0 http://localhost:3000/<screen> --only-categories=accessibility --form-factor=mobile \
  --screenEmulation.width=360 --screenEmulation.height=780 --output=json --output-path=reports/lighthouse/<screen>.json
```
