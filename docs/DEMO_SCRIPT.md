# Demo video script (5 minutes)

Target length **5:00** (the rule is 4 to 6 minutes). File name: `HWA26-9NWF_demo.mp4`.

Order follows the requirements: R1 scanning, R2 measured detection, R3 disclosure, R4 roles and protection, R5 language
and accessibility, NFR. The only exception is the sign-in at the start, which every later step needs. Every number said aloud
is one that [`EVIDENCE.md`](../EVIDENCE.md) checks against a file. Button names are the English labels in `apps/web/locales/`.
Screenshot names match `docs/screenshots/` and the "Screenshot" column of `EVIDENCE.md`.

## Time map

| Time | Part | Requirements | Screenshots |
|---|---|---|---|
| 0:00-0:25 | Problem and home dashboard | R3.4 | 01 |
| 0:25-0:45 | Sign in, first-run tour | R4.1, R4.5, R5.5 | 11, 17 |
| 0:45-1:00 | Scan modes, start a Quick scan (timer on screen) | R1.6, NFR.1 | 02 |
| 1:00-1:40 | Agent theatre while the scan runs | R1.1, R1.3, R1.4, R1.5 | 03 |
| 1:40-2:00 | Hunt: how new sites are found | R1.3 | 22 |
| 2:00-2:20 | Scan finishes under 2 minutes | R1.6 | 21 |
| 2:20-2:50 | Three views, diff, verdict (lab site, local tab) | R1.1, R1.2, R1.7, R2.3 | 04, 05 |
| 2:50-3:15 | Evidence page, classifier scores and error review | R2.1-R2.4 | 09, 10 |
| 3:15-3:45 | CERT-In PDF, root causes, watchlist re-check | R3.1-R3.4 | 06, 07, 08 |
| 3:45-4:15 | Admin audit log, rate limit, analyst 403 | R4.1-R4.8 | 12, 13 |
| 4:15-4:45 | Telugu, Hindi, alert, tour replay, 360 px, Lighthouse | R5.1-R5.5 | 14, 15, 16, 17, 18, 19 |
| 4:45-5:00 | Tests, coverage, scorecard, close | NFR.1-NFR.4 | 20, 23, 21 |

## Before you record (pre-flight, 10 minutes)

**Two places are used, because the fictional hacked site exists only on a local stack.** The public cloud refuses lab
targets (`ALLOW_LAB_TARGETS=false` in `docker-compose.cloud.yml`).

| Part | Where | Why |
|---|---|---|
| A. Live | Dashboard `https://kavach-ao.vercel.app`, API `https://kavach-ao.centralindia.cloudapp.azure.com` | Shows the deployed system, real findings, roles and audit log |
| B. Lab (2:20-2:50 only) | Local dashboard `http://localhost:3000` with a lab scan **already finished** | The lab site is the controlled cloaking demo (R1.7) |

Prepare the lab scan before recording (from `README.md`, "Running on this PC"; check each command works first):

1. `docker compose up -d desktop1 desktop2 desktop3 lab redis`. Ports are bound to `127.0.0.1`; the API defaults to
   `ws://127.0.0.1:3001-3003`. If the desktops run on a remote Docker host, open the tunnel first: `bash scripts/tunnel.sh`.
2. In your local `.env` set `ALLOW_LAB_TARGETS=true`, `BROWSER_URL_ALIASES=127.0.0.1:8088=lab.kavach.test:8088`, and the
   admin and analyst seed users (`KAVACH_ADMIN_USER`, `KAVACH_ADMIN_PASSWORD`, `KAVACH_ANALYST_USER`,
   `KAVACH_ANALYST_PASSWORD`; passwords at least 10 characters). Never show `.env` on screen.
3. `bash scripts/py -m apps.api.kavach_api.cli serve --port 8001`, then in a second terminal
   `NEXT_PUBLIC_API_URL=http://localhost:8001 pnpm --dir apps/web dev`.
4. Sign in, scan `http://127.0.0.1:8088/` (Quick), and leave the verdict page open in its own browser tab.

Also prepare:

- **A clean browser profile** (or a private window) so the first-run tour appears. The seen-flag is `kavach.onboarded` in
  `localStorage`.
- **Two accounts**, admin and analyst, in a password manager. Type them off camera or blur the field. Never say a password.
- **Start the live VM first.** It runs on a schedule and shuts down at 19:30 UTC (`HANDOVER.md`). Open
  `https://kavach-ao.centralindia.cloudapp.azure.com/api/health` and see `"status":"ok"`.
- **Pick the live scan target before recording.** Choose a site on the watchlist already marked **Reported** (it has been
  disclosed, so showing it is fine). Write the URL on a note. Do not show unreported domains on screen.
- **A screen timer** (any stopwatch overlay) visible beside the browser from the moment you click **Start scan**.
- **A terminal** that has already run `bash scripts/test.sh` and `python scripts/requirements_check.py`, scrolled to the last lines.
- **Four browser tabs, in order:** live dashboard, local lab verdict, `docs/evidence/LIGHTHOUSE.md` on GitHub, `docs/evidence/SCORECARD.md` on GitHub.
- Browser zoom 100%, window 1280 wide. DevTools open in device mode, width 360, ready for 4:32.
- A Telugu voice in the OS (Windows: Settings, Time and language, Speech) so the spoken alert plays in Telugu.
  Without it the browser uses its default voice.

## Minute by minute

### 0:00-0:25. The problem and the home dashboard (R3.4) [screenshot 01]

| Screen | Say |
|---|---|
| Live dashboard home, `https://kavach-ao.vercel.app` (totals, India map, recent scans). Slowly point at the totals. | "Hacked government and college websites often show gambling spam only to Google, so the owner never sees it. Kavach is a team of agents that looks at one site three ways, proves the difference, explains how it was probably hacked, and drafts the CERT-In report. In ten days it found 62 distinct compromised official hosts: 11 government, 49 academic. It is passive: it only reads public pages." |

### 0:25-0:45. Sign in, first-run tour (R4.1, R4.5, R5.5) [screenshots 11, 17]

| Click | Say |
|---|---|
| 1. Open `/login`. Type the **admin** username and password (off camera or blurred). Click **Sign in**. | "I sign in as an admin. Passwords are bcrypt-hashed with cost 12, and five wrong tries a minute lock the login." |
| 2. The five-step tour opens. Point at "Step 1 of 5". Click **Next** once. Click **Skip tour**. | "First run opens a five-step tour. It can be replayed from the top bar." |

### 0:45-1:00. Scan modes and the timer (R1.6, NFR.1) [screenshot 02]

| Click | Say |
|---|---|
| 3. Click **Scan** in the left menu. In **Target** paste the reported site's URL. Choose **Quick scan (under 2 minutes)**. Start the on-screen timer and click **Start scan**. | "Kavach has two modes. Deep is the default and takes about two and a half minutes. Quick keeps the same agents on shorter budgets: five of five measured scans finished under two minutes, the median is 94 seconds." |

### 1:00-1:40. Agent theatre while the scan runs (R1.1, R1.3, R1.4, R1.5) [screenshot 03]

| Click | Say |
|---|---|
| 4. The theatre opens at `/scan/<id>`. Pan over the tiles: Chameleon, Librarian, Locksmith, Victim Simulator, Pathfinder, Translator. | "Every agent is on stage and every step is streamed live over a WebSocket." |
| 5. Point at the three live desktops (noVNC), then the **Live feed**. | "These are real headed Chromium browsers. Chameleon opens the same URL as a desktop visitor, as Googlebot, and as a phone arriving from Google." |
| 6. Point at the Librarian tile, then the Locksmith tile in the feed. | "Librarian checks what Google has indexed under this domain. Locksmith reads robots.txt, sitemaps, inner pages and subdomains. It never guesses hidden paths: we are passive." |

### 1:40-2:00. Hunt: how new sites are found (R1.3) [screenshot 22]

| Click | Say |
|---|---|
| 7. While the scan keeps running, open **Home** (`/`) in the same tab and scroll to the **New hunt** panel (`#hunt`). Point at the form and at a finished hunt in the recent list. **Do not start a hunt** (it spends search quota). | "A hunt finds new suspects without a site name: it searches Google for spam on official sites, reads certificate logs and sweeps state portals. Each suspect is re-checked live before it is reported. The free search plan gives 250 searches a month; a hunt uses 8 to 12." |

### 2:00-2:20. The scan finishes (R1.6) [screenshot 21]

| Click | Say |
|---|---|
| 8. Click **Scan** history or the browser back button to return to the scan page. Wait for "All agents finished". Stop the timer. | "Done in under two minutes. Pathfinder waited for the others, then the Translator wrote the verdict and the report." |

### 2:20-2:50. Three views, diff and verdict, on the lab site (R1.1, R1.2, R1.7, R2.3) [screenshots 04, 05]

| Click | Say |
|---|---|
| 9. Switch to the **local lab tab** (Part B). Click **Open verdict page**. | "For a controlled demo, here is a fictional hacked college. The cloud refuses lab targets on purpose, so this one is local." |
| 10. Scroll to **Three truths** (desktop, Googlebot, phone). Then **Differences**, click **Show the changed sentences**. | "Same URL, three visitors. Googlebot gets casino spam, the phone gets a redirect, the desktop sees a clean page. The sentence diff highlights what only Google sees." |
| 11. Scroll to the red verdict box and the risk score. | "A red verdict with a risk score out of 100, in plain language." |

### 2:50-3:15. Evidence and measured detection (R2.1-R2.4) [screenshots 09, 10]

| Click | Say |
|---|---|
| 12. Switch to the live tab. Click **Evidence**. Open one finding: point at the screenshot and the diff. | "Page-level findings carry up to three screenshots and a diff. DNS and search findings are text evidence." |
| 13. Open the scan's findings data and point at the `classifier` block (`p_spam`, label, language) for each view. Cut to `docs/EVALUATION_CLASSIFIER.md`: the test table and confusion matrix. Then show `data/classifier/error_review.csv`. | "A classifier scores every view in every scan. On 100 real pages from sites it never trained on, 50 hacked and 50 clean: precision 0.940, recall 0.940, against targets of 0.90 and 0.85. The precision interval is 0.83 to 0.98, so I will not oversell it. All real test pages were English; Hindi and Telugu are trained on synthetic text. All seven errors are reviewed in this file." |

### 3:15-3:45. Disclosure: CERT-In PDF, root causes, watchlist (R3.1-R3.4) [screenshots 06, 07, 08]

| Click | Say |
|---|---|
| 14. On the live scan's verdict page click **PDF report**. Scroll to section 5 (Description), 8 (Likely root cause), 9 (Remediation). Point at "DRAFT, not submitted". | "A CERT-In incident draft with evidence, the likely cause with a confidence level, and numbered fix steps for the site admin. The e-mail to CERT-In is written to a file. Kavach never sends it. A person does." |
| 15. Click **Root causes**. Point at "Type of compromise", "Most likely way in", "Why they stayed hacked". | "Pathfinder asks how each site was probably broken into, from public evidence only. We have 78 traces. Only the site's own logs can confirm a cause." |
| 16. Click **Watchlist**. Point at "Sites watched" (40). Click **Re-check now** on a row **already marked Reported**. The button changes to "Scan started". | "Every red site stays on the watchlist. A green full scan clears it with a dated note; an inconclusive scan leaves it unchanged." |

### 3:45-4:15. Roles, audit log, rate limit, wrong role (R4.1-R4.8) [screenshots 12, 13]

| Click | Say |
|---|---|
| 17. Click **Admin**. Show **Users** (no password hash column), then the **Audit log** with the `start_scan`, `login_success` rows. | "Admins see who did what, when, and from which IP. The database role can only add rows, never edit or delete them." |
| 18. In **Rate-limit demo** click **Trigger rate-limit demo**. Wait for "Rate limit hit after N requests". | "Rate limits return 429 with a Retry-After header: ten scans a minute, five failed logins a minute. I hit one on purpose and it is logged." |
| 19. Open **Scan**, type `192.168.0.1` in **Target**, click **Start scan**. Expect an error message and no scan. | "Input is validated, and private addresses are refused on every fetch." |
| 20. Sign out. Sign in as the **analyst**. Type `/admin` in the address bar. The page says "The admin role is needed". Click **Ask the API anyway**. | "An analyst gets 403 on admin routes, and that refusal is audited too." |

### 4:15-4:45. Language, alert, phone, accessibility (R5.1-R5.5) [screenshots 14, 15, 16, 17, 18, 19]

| Click | Say |
|---|---|
| 21. Open the local lab verdict tab. Click **తె** in the language switch. Then **हि**. Switch back to **EN**. | "Every screen is in English, Telugu and Hindi, with parity checked at build time." |
| 22. Reload the lab verdict in Telugu. The red banner shows an icon, a colour and text; the buzzer sounds; the verdict is spoken in Telugu. Click the mute button. | "Danger comes with an icon, a colour, a buzzer and a spoken message in the user's language. It can be muted." |
| 23. Click **Take the tour**. Show "Step 1 of 5". Close it. | "The five-step tour can be replayed." |
| 24. Open DevTools device mode, width 360. Scroll the home page once. | "At 360 pixels there is no sideways scroll on any of the 14 screens." |
| 25. Switch to the Lighthouse tab (`docs/evidence/LIGHTHOUSE.md`). | "Lighthouse accessibility: 14 screens at 100, the watchlist at 96, fixed after the run." |

### 4:45-5:00. Tests, scorecard, close (NFR.1-NFR.4) [screenshots 20, 23, 21]

| Click | Say |
|---|---|
| 26. Cut to the terminal: the last lines of `bash scripts/test.sh` (1,009 passed, coverage 87.6%). | "One command runs 1,009 tests with 87.6 percent coverage, gate at 60, plus an end-to-end test of the whole main flow." |
| 27. Switch to `docs/evidence/SCORECARD.md`: PASS/FAIL per requirement. | "A self-check re-verifies every requirement from the repo's evidence files." |
| 28. Show `docs/evidence/SCAN_TIME.md` for two seconds. | "Setup is one script. Kavach is passive, drafts but never sends reports, and tells you where it is weak. Thank you." |

## Cautions while recording

- **Rate-limit demo side effect.** The demo uses up your own 300-per-minute request budget, so the dashboard can show
  "Too many requests" for up to a minute. Do it as the last admin action (step 18) and wait it out.
- **Lock-out side effect.** Do not demonstrate wrong passwords on the live site. Behind Caddy the API may see one shared
  address (`THREAT_MODEL.md`, T-10), so a lock-out could affect everyone for a minute.
- **Re-check now is a real scan.** It spends about 4 search calls and some model calls (free plan: 250 a month). Pick a
  site already marked Reported.
- **No secrets on screen.** Do not open `.env` or the browser's saved-password list.
- **Blind evaluation.** The video must show no team, member, college or university names, no GitHub username, and no
  personal folder paths. Check the browser bookmarks bar, tab titles, terminal prompt and window titles before recording.
- **Measured lines only.** Say only numbers that appear in `EVIDENCE.md`.

## If something fails on the day

| Problem | Do this |
|---|---|
| Live VM is off or slow | Use a Quick scan recorded earlier for 0:45-2:20 and say it is a recording. Or run the whole demo against a local API with the two seed users |
| Live scan misses 2 minutes | Say so, show the measured table in `docs/evidence/SCAN_TIME.md` (5 of 5 under 2 minutes), and continue |
| Local lab scan not ready | Use a pre-recorded clip of the lab verdict for 2:20-2:50 and say it is a recording |
| Desktops not connected | The scan still runs over HTTP and says the live desktop is offline; record the verdict and diff anyway and mention it |
| No Telugu voice | Show the Telugu text and the buzzer; say the browser speaks with the voices installed on the device |
| Over 6:00 | Drop step 7 (hunt) and step 19 (bad input) first, then shorten step 13 |
