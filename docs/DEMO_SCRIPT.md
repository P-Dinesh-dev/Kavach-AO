# Demo video script (3 minutes)

Order follows the requirements: R1 scanning, R2 measured detection, R3 disclosure, R4 roles and protection, R5 language
and accessibility, NFR. Every number said aloud below is one that [TRACEABILITY.md](TRACEABILITY.md) checks against a file.
Button names are the English labels from `apps/web/locales/`.

## Before you record (10 minutes)

**Two places are used, because the fictional hacked site only exists on a local stack.** The public cloud refuses lab
targets (`ALLOW_LAB_TARGETS=false` in `docker-compose.cloud.yml`).

| Part | Where | Why |
|---|---|---|
| A. The scan, verdict and the language demo (0:35 to 1:35 and 2:05 to 2:25) | Local stack: dashboard `http://localhost:3000`, API `http://localhost:8001`, lab and three desktops from `docker compose` | Needs the lab and `ALLOW_LAB_TARGETS=true` |
| B. Everything else | Live: dashboard `https://kavach-ao.vercel.app`, API `https://kavach-ao.centralindia.cloudapp.azure.com` | Shows the deployed system, roles and audit log |

Local stack for part A (from `README.md`, "Running on this PC"; check each command works before recording):

1. `docker compose up -d desktop1 desktop2 desktop3 lab redis` (ports are bound to 127.0.0.1; the API defaults to
   `ws://127.0.0.1:3001-3003`). On this PC the desktops run on the remote Docker host, so open the tunnel first with
   `bash scripts/tunnel.sh`.
2. In your local `.env` set `ALLOW_LAB_TARGETS=true`, `BROWSER_URL_ALIASES=127.0.0.1:8088=lab.kavach.test:8088`, and the
   admin and analyst seed users (`KAVACH_ADMIN_USER`, `KAVACH_ADMIN_PASSWORD`, `KAVACH_ANALYST_USER`,
   `KAVACH_ANALYST_PASSWORD`; passwords at least 10 characters). Never show `.env` on screen.
3. `bash scripts/py -m apps.api.kavach_api.cli serve --port 8001` and, in a second terminal,
   `NEXT_PUBLIC_API_URL=http://localhost:8001 pnpm --dir apps/web dev`.
4. Scan target to type: `http://127.0.0.1:8088/`.

Also prepare:

- A **clean browser profile** (or a private window) so the first-run tour appears. The seen-flag is `kavach.onboarded` in
  `localStorage`.
- Both account names and passwords in a password manager. Type them off camera or blur the field. They are never said aloud.
- The live VM is on a schedule and shuts down at 19:30 UTC (`HANDOVER.md`). Start it first, and ask the owner before
  starting it. Open `https://kavach-ao.centralindia.cloudapp.azure.com/api/health` and see `"status":"ok"`.
- **Pre-record the scan.** A real scan takes about one to three minutes (the one measured real scan took 2 min 53 s). Record
  it once and speed up the waiting part, with a small on-screen label "sped up". Do not say the scan took under two
  minutes unless you have measured it (`scripts/perf_scan.py`); if you have, put the measured p95 on a card.
- Do not show names of real hacked sites. The watchlist screen in part B will list real sites: crop or blur the domain
  column, or show only rows already marked "Reported" (`SECURITY.md`, rule 4).
- Browser zoom 100 %, window 1280 wide, device-mode ready for the 360 px shot (DevTools, "Responsive", width 360).
- A voice for Telugu in the OS (Windows: Settings, Time and language, Speech) so the spoken alert plays in Telugu.
  Without it the browser uses its default voice.

## Minute by minute

### 0:00 to 0:20. The problem and the answer (no clicks)

| Screen | Say |
|---|---|
| Sign-in page of the live dashboard, `https://kavach-ao.vercel.app/login` (it shows the pitch "Kavach checks what Google sees, and what your visitors get") | "Hacked government and college websites often show gambling spam only to Google, so the owner never sees it. Kavach is a team of agents that looks at one site three ways, proves the difference with screenshots, explains how it was probably hacked, and drafts the CERT-In report. It is passive: it only reads public pages." |

### 0:20 to 0:35. Sign in as analyst, first-run tour (R4.1, R5.5)

| Click | Say |
|---|---|
| 1. Open `http://localhost:3000/login` (local stack, part A), enter the analyst username and password, click **Sign in** | "I sign in as an analyst. Passwords are bcrypt-hashed, and five wrong tries in a minute lock the login." |
| 2. The five-step tour opens: point at "Step 1 of 5", click **Next** once, then **Skip tour** | "First run opens a five-step tour. It can be replayed any time from the top bar." |

### 0:35 to 1:10. Scan the cloaking lab site, live (R1.1, R1.5, R1.7) [local stack, part A]

| Click | Say |
|---|---|
| 3. Still signed in as the analyst, click **Scan** in the left menu. In **Target** type `http://127.0.0.1:8088/`, click **Start scan** | "This is a fictional hacked college. Normal visitors see a clean page. Google gets casino spam. A phone from Google gets redirected." |
| 4. The agent theatre opens at `/scan/<id>`. Pan over the tiles (Chameleon, Librarian, Locksmith, Victim Simulator, Pathfinder, Translator), the live noVNC desktops, and the **Live feed** | "Four checkers run in parallel. You are watching real headed Chromium browsers on three remote desktops, plus the live event stream. Every step and tool call is logged." |
| 5. (Cut: sped up) wait for "All agents finished" | "Pathfinder waits for all of them, then the Translator writes the report." |

### 1:10 to 1:35. Three views, the diff, the verdict, the CERT-In PDF (R1.2, R2.3, R3.1, R3.2)

| Click | Say |
|---|---|
| 6. Click **Open verdict page** | "Red verdict with a risk score out of 100." |
| 7. Scroll to **Three truths** (desktop, Googlebot, phone), then **Differences** and click **Show the changed sentences** | "Same URL, three visitors. The screenshots and the sentence diff show the spam only Google sees. Findings from DNS or search have text evidence rather than screenshots." |
| 8. Click **PDF report**; scroll the PDF to sections 5 (Description), 8 (Likely root cause) and 9 (Remediation steps); note the "DRAFT, not submitted" title | "A CERT-In incident draft with evidence, the likely cause with a confidence level, and numbered fix steps for the site administrator. The e-mail to CERT-In is written to a file. Kavach never sends it. A person does." |

### 1:35 to 1:50. Measured detection (R2)

| Screen | Say |
|---|---|
| Cut to a prepared card or `docs/EVALUATION_CLASSIFIER.md` on GitHub: the Test metrics table and confusion matrix, then `data/classifier/error_review.csv` | "The classifier was tested on 50 spam and 50 clean real pages from sites it never trained on: precision 0.922, recall 0.940, against targets of 0.90 and 0.85. The interval for precision is 0.83 to 0.98, so I will not oversell it. All real test pages were English; Hindi and Telugu are trained on synthetic text only. All seven errors are reviewed in the CSV." |

### 1:50 to 2:05. Root causes and the watchlist re-scan (R3.3, R3.4) [live, part B]

| Click | Say |
|---|---|
| 9. Open `https://kavach-ao.vercel.app`, sign in as the **admin** (close the first-run tour with **Skip tour**), click **Root causes** in the menu; point at "Type of compromise", "Most likely way in", "Why they stayed hacked" | "Pathfinder asks how each site was probably broken into and why it stayed hacked, from public evidence only." |
| 10. Click **Watchlist**; point at "Sites watched", the Reported count and a row (domain column hidden); click **Re-check now** on one row; the button changes to "Scan started" | "Every red site stays on the watchlist. An admin can mark it reported, or re-check it. A green full scan clears it with a dated note." |

### 2:05 to 2:25. Telugu and Hindi, with voice alert and onboarding replay (R5.1, R5.2, R5.5) [local stack, part A]

| Click | Say |
|---|---|
| 11. Go back to the local verdict page from step 6 (`http://localhost:3000/scan/<id>/verdict`, part A). Click **తె** in the language switch at the top: every label changes to Telugu | "Every screen is available in English, Telugu and Hindi." |
| 12. Reload the page. The red banner shows an icon, a colour and text; the buzzer sounds, then the verdict is spoken in Telugu. Click **Play the alert again** once, point at the mute button | "Danger comes with an icon, a colour, a buzzer and a spoken message in the user's language, and it can be muted." |
| 13. Click **हि**, then **Take the tour** (the question-mark button in the top bar). Show "Step 1 of 5" and close the tour with its close button. Switch back to **EN** | "Hindi too, and the tour can be replayed." |

### 2:25 to 2:35. Phone view (R5.3, R5.4)

| Click | Say |
|---|---|
| 14. Open DevTools, device toolbar, set the width to 360, reload `/`; scroll down once; then open `/check` | "At 360 pixels wide there is no sideways scroll. Lighthouse accessibility measured 100 on the home, login and check pages and 96 on the guide page, on a local run. The other pages are not yet measured." |

### 2:35 to 3:00. Admin audit log, rate limit, wrong role, tests (R4, NFR)

| Click | Say |
|---|---|
| 15. Signed in as admin, click **Admin**. Show **Users**, then the **Audit log** with the `start_scan`, `login_success` and `login_failure` rows | "Admins see who did what, when, and from which IP. The database role can only add rows, not edit or delete them." |
| 16. In **Rate-limit demo** click **Trigger rate-limit demo**; wait for "Rate limit hit after N requests" | "Rate limits return 429 with a Retry-After header. Here I hit it deliberately, and it is logged." |
| 17. Wait for the audit log to refresh (about a minute) and point at the `rate_limited` row. Then sign out, sign in as the **analyst**, type `/admin` in the address bar. The page says "The admin role is needed"; click **Ask the API anyway** | "An analyst gets 403 on admin routes, and that refusal is audited too." |
| 18. Cut to a terminal that already ran `bash scripts/test.sh`: show the last lines (tests passed, coverage total) | "One command runs 964 tests with 87.6 percent branch coverage, gate at 60, plus an end-to-end test of the whole main flow. Setup is one script. Kavach is passive, drafts but never sends reports, and tells you where it is weak. Thank you." |

## Cautions while recording

- **Rate-limit demo side effect.** The demo uses up your own 300-per-minute request budget, so the dashboard can show
  "Too many requests" for up to a minute. Wait it out; do not click around.
- **Lock-out side effect.** If you also demonstrate wrong passwords, five failures per minute lock that IP. Behind Caddy
  the API may see one shared address (`THREAT_MODEL.md`, T-10), so a lock-out might affect everyone for a minute. Do it
  once, off the live URL if possible.
- **Re-check now is a real scan.** On the live site it re-scans a real watchlist site and spends about 4 search calls and
  some model calls (SerpAPI free plan: 250 a month). Ask the owner first, and pick a site already marked reported.
- **No secrets on screen.** Do not open `.env`, `.env.logins`, or the browser's saved-password dropdown.
- **Watchlist names.** Hide real domains unless they are marked "Reported".
- **Honest lines.** Do not say "under two minutes", "all pages score 90 or more on Lighthouse", or "works in Hindi and Telugu
  on real pages". The documents say what is measured.

## If something fails on the day

| Problem | Do this |
|---|---|
| Local lab scan does not start | Use the pre-recorded scan clip for 0:35 to 1:10; say it is a recording |
| Desktops not connected | The scan still runs over HTTP and says the live desktop is offline; record the verdict and diff anyway and mention it |
| Live VM is off | Record part B against `localhost` with a local API and the two seed users |
| No Telugu voice | Show the Telugu text and the buzzer; say the browser speaks with the voices installed on the device |
