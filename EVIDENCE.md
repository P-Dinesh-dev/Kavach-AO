# Evidence: every requirement, its code, its test, its screenshot, its video time

Team code **HWA26-9NWF**. Phase 2 grand finale. This file is the index a reviewer can check line by line.
The long form is [`docs/PROJECT_REPORT.md`](docs/PROJECT_REPORT.md); the honest status words (Met, Partly met, Not
measured) per item are in [`docs/TRACEABILITY.md`](docs/TRACEABILITY.md).

## Summary (one screen)

**What Kavach is.** A team of AI agents that finds hacked Indian official websites (`.gov.in`, `.nic.in`, `.ac.in`,
`.edu.in`, `.res.in`) that show gambling spam only to Google. It looks at one URL as three visitors (a desktop user,
Googlebot, and a phone user arriving from Google), proves the difference with screenshots and a sentence diff, says how the
site was probably hacked, and drafts a CERT-In incident report. It is passive: it only reads public pages.

**Headline numbers** (each one comes from a file in this repo or from the live database):

| Measure | Result | Source |
|---|---|---|
| Compromised official hosts found in the real world (9 to 19 Dec 2026) | **62 distinct hosts** (11 `.gov.in` / `.nic.in`, 49 `.ac.in` / `.edu.in` / `.res.in`) | Live database; 174 runs (84 full scans, 22 hunts), 962 findings |
| Techniques seen | 25 cloaking, 26 redirect hijack, 21 injected spam, 31 indexed spam pages | Live database |
| Root-cause traces / domains on watchlist | 78 / 40 | Live database |
| Classifier precision / recall (100 held-out real pages, split by site) | **0.922** (95% CI 0.833-0.982) / **0.940** (CI 0.863-1.000), ROC-AUC 0.979 | `docs/EVALUATION_CLASSIFIER.md`, `data/classifier/eval_report.json` |
| Tests | **1,009 passed** (4 deselected: network and docker markers) | `scripts/test.sh` |
| Coverage (line + branch) | **87.6%**, gate `fail_under = 60` | `reports/coverage.xml`, `pyproject.toml` |
| Quick scan time, live API | **5 of 5 under 2 minutes** (54, 73, 94, 100, 107 s; p50 94 s) | `docs/evidence/SCAN_TIME.md` |
| Deep scan time (default mode) | p50 144 s, max 175 s | `docs/evidence/SCAN_TIME.md` |
| Lighthouse accessibility, 360 x 780, 15 screens | 14 at 100, watchlist 96 (then fixed) | `docs/evidence/LIGHTHOUSE.md` |
| 360 px layout | No horizontal scroll on all 14 UI 2 screens (scrollWidth = 360) | measured 19 Dec 2026 |
| Languages | English, Telugu, Hindi, 571+ keys per language on the screens plus main and admin files | `apps/web/locales/` |

**Verify everything in 3 commands.**

```bash
scripts/test.sh                          # 1. all offline tests + coverage gate (60%) + web type check
python scripts/requirements_check.py     # 2. self-check scorecard: re-verifies every requirement from the repo's
                                         #    evidence files, prints PASS/FAIL per requirement,
                                         #    and saves the output to docs/evidence/SCORECARD.md
```

3. Open the live dashboard: <https://kavach-ao.vercel.app> (API: <https://kavach-ao.centralindia.cloudapp.azure.com/api/health>).

PowerShell users run `.\scripts\test.ps1` for command 1. On a clean machine, `scripts/setup.sh` (or `setup.ps1`) comes first.

**Reading the tables.** Test names are `file::test`. "Screenshot" files are in `docs/screenshots/`. "Video time" is the
position in `HWA26-9NWF_demo.mp4`, following [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md). A dash means the item is proven by a
test or a file and is not shown on screen.

---

## R1. Multi-perspective scanning

| Requirement | Where in code | Test(s) | Screenshot | Video time | Measured result |
|---|---|---|---|---|---|
| R1.1 Fetch as a normal user, Googlebot and a mobile user | `tools/http.py` (`PROFILES`: `desktop`, `googlebot`, `mobile_google` with Google referer), `agents/chameleon/agent.py`, `tools/browser.py` | `tests/chameleon/test_chameleon.py::test_cloaking_googlebot_sees_spam_desktop_does_not`, `::test_lab_pattern_reports_every_behaviour`, `::test_browser_available_takes_screenshots_and_records_js_hops` | `04-three-views-diff.png`, `03-theatre-all-agents.png` | 1:00-1:40, 2:20-2:50 | 3 views on every scan, also opened in 3 live headed browsers. 25 cloaking hosts found live |
| R1.2 Differences highlighted | `tools/textdiff.py`, `agents/chameleon/agent.py` (`_view_diffs`), `apps/web/components/DiffView.tsx`, `ThreeTruths.tsx` | `tests/tools/test_textdiff_phase2.py` (12 tests) | `04-three-views-diff.png` | 2:20-2:50 | Sentence-level diff, spam terms highlighted |
| R1.3 Check search results for spam keywords | `agents/librarian/agent.py`, `tools/search.py`, `agents/hunter/agent.py` | `tests/librarian/test_librarian.py` (13 tests), e.g. `::test_spam_results_become_indexed_spam_with_next_victims`, `::test_no_search_key_and_no_results_is_retry_later` | `22-hunt.png` | 1:00-1:40, 1:40-2:00 | 31 indexed-spam findings live; quota guard 230 live searches per month |
| R1.4 Check sitemaps and common hidden paths | `tools/sitemap.py`, `agents/sweeper/agent.py`, `agents/locksmith/agent.py`, `tools/soft404.py` | `tests/tools/test_tools_sources.py::test_sweep_follows_index_and_flags_spam_urls`, `tests/sweeper/test_sweeper.py::test_gambling_urls_are_never_requested`, `tests/tools/test_tools_soft404.py` | `03-theatre-all-agents.png` | 1:00-1:40 | Sitemaps, inner pages and subdomains: yes. Guessing unlinked paths: not done, by design (ADR 0002) |
| R1.5 Live progress | `agents/core/events.py`, `apps/api/kavach_api/sinks.py`, `main.py` (`scan_socket`), `apps/web/components/AgentTheatre.tsx`, `LiveFeed.tsx` | `tests/api/test_app.py::test_scan_then_backlog_over_websocket_matches_replay_file`, `::test_websocket_live_subscription_sees_every_event_once`, `tests/api/test_auth.py::test_websocket_with_media_ticket_or_session_streams` | `03-theatre-all-agents.png` | 1:00-1:40 | One tile per agent, all agents always on stage, 3 noVNC desktops |
| R1.6 Scan under 2 minutes | `agents/core/base.py` (`scan_budget`), `apps/api/kavach_api/orchestrator.py` (`run_scan(mode=)`), `scripts/perf_scan.py --mode` | `docs/evidence/SCAN_TIME.md` (live run) | `02-scan-modes.png`, `21-scan-time.png` | 0:45-2:20, 4:55-5:00 | Quick: **5/5 under 2 min** (54, 73, 94, 100, 107 s; p50 94 s). Deep: p50 144 s, max 175 s |
| R1.7 Demo with a cloaking test site | `lab/server.py`, `lab/Dockerfile` | `tests/e2e/test_main_flow_e2e.py`, `tests/api/test_lab_targets.py` | `04-three-views-diff.png` | 2:20-2:50 | Lab: Googlebot sees casino spam, phone gets a JS redirect, desktop sees a clean page. Cloud refuses lab targets by design |

## R2. Measured detection

| Requirement | Where in code | Test(s) | Screenshot | Video time | Measured result |
|---|---|---|---|---|---|
| R2.1 Detect betting/spam in English, Hindi, Telugu | `agents/classifier/` (`features.py`, `train.py`, `predict.py`, `augment.py`), `tools/scoring.py`, `agents/chameleon/agent.py` (`_classify`) | `tests/classifier/test_classifier_phase2.py::test_script_detection_english_hindi_telugu_and_mixed`, `::test_augment_is_deterministic_labelled_and_covers_three_languages`, `tests/chameleon/test_chameleon.py::test_every_view_is_scored_by_the_trained_classifier` | `10-classifier-scores.png` | 2:50-3:15 | Runs in every scan (desktop, Googlebot, phone views). Real test pages are English only; Hindi and Telugu are in synthetic training data. Stated openly |
| R2.2 On 50 compromised + 50 clean pages: precision >= 90%, recall >= 85% | `agents/classifier/evaluate.py` | `tests/classifier/test_classifier_phase2.py` (31 tests, leakage and site-grouping checks); command `bash scripts/py -m agents.classifier.evaluate` | `10-classifier-scores.png` | 2:50-3:15 | Precision **0.922** (CI 0.833-0.982), recall **0.940** (CI 0.863-1.000), F1 0.931, ROC-AUC 0.979, PR-AUC 0.984. TP 47, FP 4, FN 3, TN 46. Site overlap train/test: 0. Robustness to leetspeak, zero-width, homoglyph: recall unchanged 0.94 |
| R2.3 Every finding has a screenshot and a diff | `agents/chameleon/agent.py` (`_evidence`), `agents/victim_sim/agent.py`, `agents/translator/certin.py`, `apps/web/app/evidence/page.tsx` | `tests/chameleon/test_chameleon.py::test_browser_offline_uses_plain_http_and_says_so`, `tests/tools/test_textdiff_phase2.py::test_chameleon_diffs_attach_to_spam_kinds_only` | `09-evidence.png`, `04-three-views-diff.png` | 2:20-3:15 | Page-level findings carry up to 3 screenshots and a diff. DNS, certificate and search findings are text evidence |
| R2.4 False positives reviewed and listed | `data/classifier/error_review.csv`, `docs/EVALUATION_CLASSIFIER.md` | (file check; `scripts/requirements_check.py`) | `10-classifier-scores.png` | 3:05-3:15 | All 7 errors (4 FP, 3 FN) listed with URL, score, top terms and a written reason |

## R3. Responsible disclosure

| Requirement | Where in code | Test(s) | Screenshot | Video time | Measured result |
|---|---|---|---|---|---|
| R3.1 CERT-In format report | `agents/translator/pdf.py`, `agents/translator/certin.py`, `data/samples/certin_sample.pdf`, route `GET /api/reports/{scan_id}.pdf` | `tests/translator/test_pdf_certin_phase2.py` (19 tests), e.g. `::test_builds_a_pdf_with_the_draft_header_and_all_sections`, `::test_reporter_fields_are_placeholders` | `06-certin-pdf.png` | 3:15-3:30 | 10-section A4 PDF with screenshots, indicators, root cause, remediation, plus evidence ZIP and a drafted e-mail that is never sent |
| R3.2 Step-by-step remediation for the site admin | `agents/translator/fallback.py` (`fix_steps`), `agents/translator/prompts.py`, `agents/pathfinder/reasoning.py`, `apps/web/app/guide/page.tsx` | `tests/translator/test_pdf_certin_phase2.py::test_remediation_uses_the_root_cause_checklist_or_the_default`, `tests/translator/test_translator_report.py` | `05-verdict-report.png`, `07-rootcauses.png` | 3:15-3:30 | Numbered steps in English and Telugu; 78 root-cause traces with an owner checklist |
| R3.3 Re-scans track whether fixed | `apps/api/kavach_api/orchestrator.py` (`_mark_red`, `_clear_on_recheck`), `scheduler.py`, `main.py` (`/api/watchlist/{domain}/recheck`) | `tests/api/test_graph.py::test_recheck_clears_a_site_that_is_now_green`, `::test_recheck_keeps_inconclusive_sites_unchanged`, `tests/api/test_orchestrator_round13.py::test_green_rescan_clears_the_compromised_flag_with_a_dated_note`, `tests/api/test_round13_routes.py::test_recheck_starts_a_full_scan_of_a_watched_domain` | `08-watchlist.png` | 3:30-3:45 | "Still compromised" or cleared with a dated note. 40 domains on the watchlist |
| R3.4 Dashboard lists all domains and status | `apps/web/app/page.tsx`, `apps/web/app/watchlist/page.tsx`, `apps/web/components/RegionTable.tsx`, `main.py` (`/api/scans`, `/api/watchlist`, `/api/stats`) | `tests/api/test_stats.py`, `tests/api/test_round13_routes.py` | `01-home.png`, `08-watchlist.png` | 0:00-0:25, 3:30-3:45 | 62 hosts, 40 watched; list shows domain, kind, status, date |

## R4. Roles and protection

| Requirement | Where in code | Test(s) | Screenshot | Video time | Measured result |
|---|---|---|---|---|---|
| R4.1 Login as analyst or admin, 403 for the wrong role | `apps/api/kavach_api/auth.py` (`ADMIN_ROUTES`, `AuthMiddleware`), `users.py` | `tests/api/test_rbac_ratelimit_audit.py::test_analyst_is_refused_admin_routes`, `::test_analyst_is_admitted_to_normal_routes`, `::test_admin_passes_admin_routes`, `::test_created_user_logs_in_and_disabled_user_cannot`, `tests/e2e/test_main_flow_e2e.py` | `11-login.png`, `13-analyst-403.png` | 0:25-0:45, 3:55-4:15 | Analyst gets `403 {"detail":"This action needs the admin role"}`; refusal is audited |
| R4.2 Inputs validated | `apps/api/kavach_api/main.py` (`_validation_failed`, `_plain_domain`), `orchestrator.py` (`normalize_target`), `tools/http.py` (SSRF guard) | `tests/api/test_rbac_ratelimit_audit.py::test_bad_input_is_rejected_and_secrets_are_not_echoed`, `tests/api/test_app.py::test_bad_target_is_400_and_unknown_scan_is_404`, `tests/tools/test_http_ssrf_default.py`, `tests/api/test_lab_targets.py` | `12-admin-audit-ratelimit.png` | 3:45-3:55 | Length and pattern limits on every body; private addresses refused on every fetch hop; errors never echo passwords |
| R4.3 Rate limits (429) | `apps/api/kavach_api/ratelimit.py`, `auth.py` (`LoginLimiter`), `apps/web/app/admin/page.tsx` (demo button) | `tests/api/test_rbac_ratelimit_audit.py::test_heavy_route_returns_429_with_retry_after`, `::test_login_attempts_are_limited_per_ip`, `tests/api/test_auth.py::test_login_rate_limit_blocks_after_five_failures` | `12-admin-audit-ratelimit.png` | 3:55-4:05 | Scans 10/min, link check 20/min/IP, login 5 failures/min, 300/min general; `429` with `Retry-After` |
| R4.4 Errors never crash | `main.py` (`ErrorBoundary`, `_background`), `registry.py`, `agents/core/base.py` (`run_with_limits`) | `tests/api/test_rbac_ratelimit_audit.py::test_unexpected_error_is_500_json_and_the_app_survives`, `tests/chameleon/test_chameleon.py::test_all_views_timed_out_gives_retry_later_never_clean` | - | - | `500 {"detail":"Internal error"}`, no stack trace; a timeout is "retry later", never "clean" |
| R4.5 Passwords hashed | `apps/api/kavach_api/users.py` | `tests/api/test_rbac_ratelimit_audit.py::test_password_hashing_and_verification`, `::test_wrong_password_and_unknown_user_are_401_with_the_same_message` | `11-login.png` | 0:25-0:45 (spoken) | bcrypt cost 12, per-user salt, same answer for unknown user and wrong password |
| R4.6 Secrets only in `.env` | `agents/core/settings.py`, `.gitignore`, `.env.example` | `scripts/requirements_check.py` (secret-file checks) | - | - | `.env` and `.env.*` git-ignored; only `.env.example` and `.env.cloud.example` tracked; tests read no `.env` |
| R4.7 Sensitive fields not exposed | `users.py` (`public_user`), `audit.py` (`scrub`), `main.py` (`health`), `agents/core/pii.py` | `tests/api/test_rbac_ratelimit_audit.py::test_users_list_never_contains_a_password_hash`, `::test_audit_scrub_removes_secret_looking_keys_and_limits_length`, `tests/core/test_pii.py` | `12-admin-audit-ratelimit.png` | 3:45-3:55 | No hash in the users list; secret-looking keys scrubbed from audit details; personal details masked before text reaches a hosted model |
| R4.8 Audit log (user, time, action) viewable by admin | `apps/api/kavach_api/audit.py`, `supabase/migrations/0003_users_audit.sql`, `apps/web/app/admin/page.tsx` | `tests/api/test_rbac_ratelimit_audit.py::test_audit_records_logins_refusals_and_actions_and_is_admin_only`, `::test_audit_is_newest_first`; e2e finds the `start_scan` entry | `12-admin-audit-ratelimit.png` | 3:45-3:55 | Append-only: the database role cannot update or delete. Records every login, scan, 403 and 429 |

R4 test file `tests/api/test_rbac_ratelimit_audit.py` holds 26 tests.

## R5. Telugu / Hindi and accessibility

| Requirement | Where in code | Test(s) | Screenshot | Video time | Measured result |
|---|---|---|---|---|---|
| R5.1 All screens in EN / TE / HI with a switch | `apps/web/lib/i18n.tsx`, `apps/web/components/LanguageSwitch.tsx`, `apps/web/locales/{en,te,hi}.json`, `locales/admin/`, `locales/screens/` | `pnpm exec tsc --noEmit` in `apps/web` (run by `scripts/test.sh`: fails if a key is missing) | `14-telugu.png`, `15-hindi.png` | 4:15-4:25 | 571+ keys per language on the screens plus main and admin files, parity checked; switch on every screen |
| R5.2 Alerts with icon, colour and buzzer or voice | `apps/web/lib/alerts.ts`, `apps/web/components/AlertBanner.tsx`, `VerdictBox.tsx`, `CheckVerdictCard.tsx` | Checked by hand and by type check; no automated UI test | `16-alert-banner.png` | 4:25-4:32 | Icon + colour + text, Web Audio buzzer, spoken in `te-IN`, `hi-IN` or `en-IN`, replay and mute |
| R5.3 360 px phone without horizontal scroll | `apps/web/components/Nav.tsx`, `apps/web/app/globals.css` | Measured by script on 19 Dec 2026 (not committed) | `18-mobile-360.png` | 4:32-4:40 | All 14 UI 2 screens: scrollWidth = 360, no horizontal scroll |
| R5.4 Lighthouse accessibility >= 90 | `apps/web/` (all screens), `lib/format.ts` (`--color-ok-ink` fix) | `docs/evidence/LIGHTHOUSE.md` (command and table), raw JSON in `reports/lighthouse/` | `19-lighthouse.png` | 4:40-4:45 | Lighthouse 13.9.0, mobile, 360 x 780, 15 screens: **14 at 100, watchlist 96** (contrast item then fixed) |
| R5.5 First-run onboarding in at most 5 steps, replayable | `apps/web/components/Onboarding.tsx` (`STEPS`, `replayTour`), `Nav.tsx` | Checked by hand; no automated UI test | `17-onboarding.png` | 0:25-0:45, 4:30 | 5 steps, Skip / Back / Next / Finish, replay from the top bar |

## NFR. Non-functional requirements

| Requirement | Where in code | Test(s) | Screenshot | Video time | Measured result |
|---|---|---|---|---|---|
| NFR.1 Scan under 2 minutes | `agents/core/base.py` (`scan_budget`), `orchestrator.py` (`run_scan(mode=)`), `scripts/perf_scan.py` | `docs/evidence/SCAN_TIME.md` (live API run) | `21-scan-time.png`, `02-scan-modes.png` | 0:45-2:20, 4:55-5:00 | Quick 5/5 under 2 min (p50 94 s, max 107 s). Deep (default) p50 144 s, max 175 s |
| NFR.2 Coverage >= 60% and tests with one command | `scripts/test.sh`, `scripts/test.ps1`, `pyproject.toml` (`[tool.coverage.*]`), `.github/workflows/ci.yml`, `docs/TESTING.md` | whole suite | `20-coverage.png` | 4:45-4:50 | **1,009 passed**, 4 deselected. Coverage **87.6%** line + branch, `fail_under = 60`. ruff clean, mypy clean (119 source files), TypeScript strict + ESLint clean |
| NFR.3 End-to-end test of the main flow | `tests/e2e/test_main_flow_e2e.py` | `::test_analyst_scans_a_cloaked_site_and_admin_finds_it_in_the_audit_log` | `20-coverage.png`, `23-scorecard.png` | 4:45-4:55 | Lab site in-process; analyst login, scan, cloaking finding, red verdict, report on disk, analyst 403 on audit, admin sees the scan. About 15 s |
| NFR.4 One-command setup and README | `scripts/setup.sh`, `scripts/setup.ps1`, `.env.example`, `README.md` | `scripts/requirements_check.py` | `23-scorecard.png` | 4:55-5:00 (spoken) | One script checks tools, creates `.env` without overwriting, installs both sides. README lists every env var and test command. Not re-run on a clean machine |

---

## What the evidence does not show

Stated here so a reviewer does not have to find it:

- All 100 real test pages are English. Hindi and Telugu are covered by synthetic training text only (R2.1).
- The precision interval's lower bound (0.833) is under 0.90: the target is met on this sample, not proven (R2.2).
- Quick scan meets 2 minutes. Deep scan, the default, does not (R1.6, NFR.1).
- A real, cleaned site that was then cleared by a re-check has not been observed (R3.3). The path is covered by tests.
- Alerts and onboarding have no automated UI test (R5.2, R5.5).

Full list with impact, mitigation and roadmap: [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).
