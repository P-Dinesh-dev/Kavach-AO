# Kavach: finding hacked Indian official websites that hide spam from their owners

**Project report for the HackWithAditya 2026 grand finale**

| | |
|---|---|
| Team code | **HWA26-9NWF** |
| Date | 19 December 2026 |
| Dashboard (live) | <https://kavach-ao.vercel.app> |
| API (live) | <https://kavach-ao.centralindia.cloudapp.azure.com> (health: `/api/health`) |
| Source | The public repository, tag `phase2-final` |
| Evidence index | [`../EVIDENCE.md`](../EVIDENCE.md) |
| Demo video | `HWA26-9NWF_demo.mp4` (5 minutes, script in [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)) |

---

## 1 Executive summary

**The problem.** When a government or college website is hacked to carry gambling spam, the attacker often hides it. The site
shows gambling pages to Googlebot and to people arriving from a Google search, and a clean page to everyone else. The owner
opens the site, sees nothing wrong, and the spam can stay for a long time.

**What Kavach does.** Kavach is a team of AI agents that checks one site the way three different visitors would see it: a
desktop user, Googlebot, and a phone user arriving from Google. It opens each view in a real browser, shows the three
screenshots and the changed sentences side by side, checks what Google has indexed, looks for how the attacker probably got
in, and drafts a CERT-In incident report and a plain-language fix list in English and Telugu. It is **passive**: it only reads
public pages, and a person sends every report.

**Headline results.**

| Measure | Result | Source |
|---|---|---|
| Compromised official hosts found in 10 days (9 to 19 Dec 2026) | **62 distinct hosts**: 11 `.gov.in` / `.nic.in`, 49 `.ac.in` / `.edu.in` / `.res.in` | Live database: 174 runs (84 full scans, 22 hunts), 962 findings |
| By technique | 25 cloaking, 26 redirect hijack, 21 injected spam, 31 indexed spam pages | Live database |
| Root-cause traces / watchlist | 78 / 40 domains | Live database |
| Classifier precision, recall (100 held-out real pages) | **0.922** (95% CI 0.833-0.982), **0.940** (CI 0.863-1.000); ROC-AUC 0.979 | [`EVALUATION_CLASSIFIER.md`](EVALUATION_CLASSIFIER.md) |
| Tests | **1,009 passed**, coverage **87.6%** (gate 60%) | `scripts/test.sh` |
| Quick scan time | **5 of 5 under 2 minutes** (p50 94 s, max 107 s) | [`evidence/SCAN_TIME.md`](evidence/SCAN_TIME.md) |
| Deep scan time (default) | p50 144 s, max 175 s | [`evidence/SCAN_TIME.md`](evidence/SCAN_TIME.md) |
| Lighthouse accessibility (360 x 780, 15 screens) | 14 at 100, watchlist 96 (then fixed) | [`evidence/LIGHTHOUSE.md`](evidence/LIGHTHOUSE.md) |
| Languages | English, Telugu, Hindi | `apps/web/locales/` |

A manual cross-check on 19 December found a live casino link farm injected into a state government page. It led to new
European casino terms in the Hunter (commit "catch European casino spam"). Real findings improved the tool.

Every requirement is traced to code, tests, a screenshot and a video time in [`../EVIDENCE.md`](../EVIDENCE.md).

---

## 2 The problem

### Why cloaking hides spam from site owners

A web server decides what to send by looking at the request: the `User-Agent` header, the `Referer`, the IP address. An
attacker who has planted spam code can say: *if the visitor is Googlebot, send the gambling page; if the visitor came from a
Google search on a phone, redirect to the betting site; otherwise send the normal page*. The owner, the IT team and the
auditor all browse as normal visitors. They see the real site. Only Google, and the people Google sends, see the spam.

Search engines then index the spam under the trusted domain. That is the point: a `.gov.in` or `.ac.in` address carries
trust, so the planted pages rank.

### Why government and education sites

- **Trust.** Search engines tend to trust `.gov.in`, `.nic.in`, `.ac.in`, `.edu.in` and `.res.in` sites. Spam on them can rank, and looks legitimate to a citizen.
- **Many small sites, thin IT teams.** Many department, college and institute sites are small, and some run old CMS versions that are rarely patched.
- **Nobody is looking.** Because the spam is hidden from the owner, no alert fires. The cause can stay unfixed.
- **Real harm.** Citizens are sent to betting and scam sites from a page that carries a government or university name.

### What we found

Using Kavach for 10 days (9 to 19 December 2026) on the live system, we found **62 distinct compromised official hosts**:
11 under `.gov.in` or `.nic.in` and 49 under `.ac.in`, `.edu.in` or `.res.in`. By technique: 25 cloaking, 26 redirect
hijack, 21 injected spam and 31 indexed spam pages (some hosts show more than one). The database holds 962 findings from 174
runs and 78 root-cause traces. These are not a lab test. They are real, public sites.

---

## 3 What is new

Kavach does not replace malware scanners. It adds a check they were not built for: **compare what different visitors
receive, and prove the difference.**

What existing tools mostly do is fetch one view of a page and flag malware, phishing or known-bad URLs. Search Console
sees more, but only for a verified owner. What Kavach adds:

1. **Three views, one verdict.** Desktop, Googlebot and phone-from-Google, fetched over HTTP and opened in 3 live headed browsers. Screenshots and a sentence-level diff are the evidence.
2. **Google's index.** The Librarian searches for spam pages under the domain and re-fetches each one, so stale results do not count.
3. **How it was hacked.** Pathfinder reads public evidence (software versions against NVD, end-of-life data, Wayback, certificate logs, DNS) and says the most likely way in, why it stayed hacked, and gives an owner checklist.
4. **A report a person can send.** A CERT-In incident format PDF, an evidence ZIP, a draft e-mail that is never sent, and plain-language steps in English and Telugu.
5. **Closing the loop.** The watchlist re-scans and clears a site only after a green full scan.
6. **Reach.** A dashboard in English, Telugu and Hindi, with spoken alerts, that works at 360 px.

### Comparison

The problem Kavach targets is **cloaking**: a hacked site shows spam to Googlebot (or to a phone arriving from Google)
and a clean page to everyone else, including its own owner. To see it, a tool has to fetch the same URL as more than one
visitor and compare.

The tools below are good at what they were built for. Most of them look at one view of a page and flag malware, phishing
or known-bad URLs. That is a different job. This table is written from each tool's public description. **We did not run
these tools on our 62 hosts, so we make no claim about how they would score them.**

| | Google Safe Browsing | VirusTotal URL scan | Sucuri SiteCheck | Google Search Console | **Kavach** |
|---|---|---|---|---|---|
| Main purpose | Warn users about malware, phishing and unwanted software, using Google's lists | Combine many antivirus engines and URL blocklists into one verdict for a URL | Free remote scan of a site for malware, blocklist status and injected content | Owner's view of how Google sees their own site, including security issues | Find hacked official sites that hide spam from the owner, trace the cause, draft the CERT-In report |
| Who can use it | Anyone (lookup API needs a key) | Anyone | Anyone, for any public URL | **Verified owners only** | Analysts and admins (hosted or self-hosted) |
| Fetches the page as a desktop visitor | Lookup against lists; not a fetch of the live page | Yes, from its own scanners | Yes | Google's own crawl | Yes |
| Fetches as Googlebot **and** as a phone from Google, then compares | Not what it does | Not what it does | Not documented as a multi-view comparison | Shows Google's rendering to the owner | **Yes: three views, sentence-level diff, screenshots** |
| Opens the page in a real browser and records JavaScript redirects | No | Some engines render pages | Not documented | Rendering through Google's crawler | **Yes: 3 live headed Chromium desktops, streamed** |
| Finds spam pages Google has indexed under the domain | No | No | No | Yes, for the owner | **Yes: `site:` searches for spam terms, results re-fetched live** |
| Reads sitemaps and `robots.txt` for planted spam URLs | No | No | Not documented | The owner's own sitemap report | **Yes, including attacker-added sitemaps** |
| Traces how the site was probably hacked | No | No | Reports found malware, not the way in | No | **Yes: software versions against NVD, end-of-life data, Wayback, certificate logs, DNS** |
| Drafts a CERT-In format incident report | No | No | No | No | **Yes: PDF plus evidence ZIP, e-mail drafted and never sent** |
| Re-checks until fixed | No | You rerun it | You rerun it | Owner requests review | **Watchlist re-scan; a green full scan clears the flag with a dated note** |
| Telugu and Hindi interface and spoken alerts | No | No | No | Interface languages vary | **Yes: EN, TE, HI, buzzer and voice alert** |
| Works on sites you do not own | Yes | Yes | Yes | **No** | Yes (passive only) |

#### Notes

- **Google Safe Browsing** is the right tool to protect a visitor's browser. It is a list lookup. A spam page that is not yet on
  a list, or that a normal visitor never sees, is not something a lookup can find.
- **VirusTotal** is strong at "is this URL or file known to be bad". It fetches from its own infrastructure. It is not
  designed to compare what different visitors receive.
- **Sucuri SiteCheck** is a useful free check for the site's visible code. Like any remote scanner it sees what its own
  request is given. We have not tested whether it varies the user agent, so we do not say it cannot catch cloaking.
- **Google Search Console** sees the most (it is Google), but only for a verified owner. In our setting the owner often does
  not know the site is hacked, so nobody opens the report. Kavach can check a site without the owner. Planned work lets a
  verified owner link Search Console to Kavach (see [`FUTURE_SCOPE.md`](FUTURE_SCOPE.md)).

#### Where Kavach is weaker

- Kavach does not scan for malware or phishing kits. Use Safe Browsing and VirusTotal for that.
- Kavach does not see inside the server. Search Console and a host's own scanner can.
- Kavach is passive: it does not request unlinked paths ([`adr/0002-passive-only.md`](adr/0002-passive-only.md)).
- Its real-page accuracy is measured on English pages only ([`LIMITATIONS.md`](LIMITATIONS.md)).

---

## 4 Architecture

Kavach has a Next.js dashboard on Vercel, a FastAPI API on an Azure VM in Central India, a LangGraph orchestrator that
runs the agents, three live headed-Chromium desktops streamed with noVNC, and Supabase Postgres. Models are hosted
(Groq, Gemini, OpenRouter through LiteLLM); there are no local models. Full description:
[`ARCHITECTURE.md`](ARCHITECTURE.md). Why it is built this way: [`adr/`](adr/).

### Component diagram

```mermaid
flowchart LR
  subgraph Client["Browser"]
    UI["Next.js 16 dashboard<br/>apps/web (EN / TE / HI)"]
  end
  subgraph Vercel["Vercel"]
    UI
  end
  subgraph Azure["Azure VM, Central India (docker-compose.cloud.yml)"]
    CADDY["Caddy 2<br/>TLS, only ports 80/443<br/>infra/cloud/Caddyfile"]
    API["FastAPI API<br/>apps/api/kavach_api/main.py<br/>auth, rate limit, audit middleware"]
    ORCH["LangGraph orchestrator<br/>orchestrator.py"]
    AG["Agents<br/>agents/*"]
    TOOLS["Tools (plain code)<br/>tools/*"]
    D1["Desktop 1<br/>headed Chromium + noVNC"]
    D2["Desktop 2<br/>headed Chromium + noVNC"]
    D3["Desktop 3<br/>headed Chromium + noVNC"]
    REDIS[("Redis<br/>provisioned, not yet used by code")]
    GOFETCH["Go fetcher<br/>services/fetcher-go"]
  end
  SUPA[("Supabase Postgres<br/>supabase/migrations")]
  LLM["Hosted LLMs via LiteLLM<br/>Groq, Gemini, OpenRouter"]
  EXT["Public sources<br/>target site, Google (SerpAPI), crt.sh,<br/>DNS, RDAP, Wayback, NVD, endoflife.date,<br/>Common Crawl, Safe Browsing"]
  TG["Telegram alert (optional)"]

  UI -->|"HTTPS + WebSocket, Bearer token"| CADDY
  CADDY --> API
  CADDY -->|"/vnc/N after ticket check"| D1 & D2 & D3
  API --> ORCH --> AG --> TOOLS
  AG --> LLM
  TOOLS --> EXT
  AG -->|"Playwright websocket"| D1 & D2 & D3
  D1 & D2 & D3 -->|"render the target page"| EXT
  API --> SUPA
  API --> REDIS
  TOOLS -.->|"FASTFETCH_URL"| GOFETCH
  API -.-> TG
```

### The same diagram as text (fallback)

```
 Browser ──► Next.js dashboard (Vercel, EN / TE / HI)
                 │ HTTPS + WebSocket (Bearer token)
                 ▼
 ┌───────────── Azure VM, Central India (Docker Compose) ───────────────┐
 │  Caddy (TLS, ports 80/443 only)                                       │
 │     ├──► FastAPI API (auth, rate limit, audit)                        │
 │     │        └──► LangGraph orchestrator ──► Agents ──► Tools         │
 │     │                                          │            │         │
 │     │                                          │            └──► public sources
 │     │                                          │                 (site, Google, crt.sh, DNS,
 │     │                                          │                  RDAP, Wayback, NVD ...)
 │     │                                          └──► hosted LLMs (Groq, Gemini, OpenRouter)
 │     └──► /vnc/N (ticket check) ──► Desktop 1..3: headed Chromium + noVNC
 │  Redis (provisioned, not yet used by code)   Go fetcher (optional)    │
 └───────────────────────────────────────────────────────────────────────┘
                 │
                 ▼
        Supabase Postgres (+ pgvector), row level security on every table
```

### The scan flow

`POST /api/scans` creates a scan row and an audit entry, then starts the graph. **Chameleon, Librarian, Locksmith and
the Victim Simulator run in parallel. Pathfinder waits for all of them. Translator writes the verdict and the reports.**
Each agent runs under a step and time budget; a timeout is `retry_later`, never "clean". Only a red verdict on an official
domain adds the site to the watchlist.

### Agents

| Agent | Folder | Job | Output |
|---|---|---|---|
| Hunter | `agents/hunter` | Finds new suspect sites: rotating search grid, certificate logs, scoring, AI judge, rotating state portals | `suspect_url` leads, re-checked live before being reported |
| Chameleon | `agents/chameleon` | Fetches one URL as three visitors, opens live browsers, diffs, classifies | `cloaking`, `redirect_hijack`, `injected_spam`, `clean`, `retry_later`; screenshots and diff |
| Librarian | `agents/librarian` | Finds spam pages Google has indexed under the domain; planted Search Console owners | `indexed_spam`, `ownership_token` |
| Locksmith | `agents/locksmith` | DNS, certificates, subdomains, software, sitemaps, inner pages | `suspicious_subdomain`, `dangling_subdomain`, `outdated_software`, `entry_point` |
| Victim simulator | `agents/victim_sim` | Visits like a phone user from Google; up to five safe actions | `redirect_hijack` or `clean`, hop chain |
| Pathfinder | `agents/pathfinder` | Likely way in, where the malware sits, why it stayed hacked, owner checklist | Root cause with confidence |
| Translator | `agents/translator` | Risk score, verdict, report in English and Telugu, CERT-In PDF, evidence ZIP | Verdict and files |
| Sweeper | `agents/sweeper` | Reads sites' own `robots.txt` and sitemaps for gambling-looking URLs, no search quota | Leads |
| Twin hunter | `agents/twin_hunter` | Look-alike domains of an official site | `lookalike_domain` |
| Classifier | `agents/classifier` | Distilled spam model, EN / HI / TE | `p_spam`, label, language |

---

## 5 R1. Multi-perspective scanning

### R1.1 Fetch as a normal user, Googlebot and a mobile user

**How.** Three profiles in `tools/http.py` (`PROFILES`): `desktop`, `googlebot`, `mobile_google` (an Android user agent
with `Referer: google.com`). Chameleon fetches all three over HTTP, then opens each in a live headed Chromium on one of
three desktops (`tools/browser.py`).
**Evidence.** `agents/chameleon/agent.py`; tests `tests/chameleon/test_chameleon.py::test_cloaking_googlebot_sees_spam_desktop_does_not`, `::test_lab_pattern_reports_every_behaviour`, `::test_browser_available_takes_screenshots_and_records_js_hops`.
**Measured.** Three views on every scan. 25 cloaking hosts found live.

![Three views of one page, side by side, with the changed sentences highlighted](screenshots/04-three-views-diff.png)

### R1.2 Differences highlighted

**How.** A sentence-level diff of the Googlebot and phone views against the desktop view (`data.diffs`), with spam terms
flagged in the added text (`tools/textdiff.py`). The verdict page shows "Three truths" screenshots and "Differences"
(`ThreeTruths.tsx`, `DiffView.tsx`).
**Evidence.** `tests/tools/test_textdiff_phase2.py` (12 tests).
**Measured.** Every cloaking finding carries the diff.

### R1.3 Check search results for spam keywords

**How.** The Librarian runs `site:<domain>` searches with spam terms and a plain `site:` search, judges the results, and
opens passing results live (a snippet can miss words planted mid-paragraph). Results are re-fetched and marked live or
stale. The Hunter does the same without a site name to find new suspects. Without a search key the result is `retry_later`,
never clean. A quota guard stops at 230 live SerpAPI calls a month, with a 7-day cache.
**Evidence.** `agents/librarian/agent.py`, `agents/hunter/agent.py`, `tools/search.py`; `tests/librarian/test_librarian.py` (13 tests).
**Measured.** 31 indexed-spam findings in the live data; 22 hunts run.

![A hunt: how new suspect sites are found](screenshots/22-hunt.png)

### R1.4 Check sitemaps and common hidden paths

**How.** `robots.txt` and every sitemap it lists (including index sitemaps and a spam sitemap added by an attacker) are
read as Googlebot, and each URL is scored, not opened. Up to 80 inner pages linked from the homepage, and each live
subdomain's homepage, are checked (Locksmith). Pages found in Google are checked (Librarian). One made-up path tests for
soft 404s. `readme.html` and `CHANGELOG.txt` give software versions. **Guessed paths that nothing links to are not
requested:** this is the passive-only rule ([ADR 0002](adr/0002-passive-only.md)).
**Evidence.** `tools/sitemap.py`, `agents/sweeper/agent.py`, `agents/locksmith/agent.py`, `tools/soft404.py`; tests `tests/tools/test_tools_sources.py::test_sweep_follows_index_and_flags_spam_urls`, `tests/sweeper/test_sweeper.py::test_gambling_urls_are_never_requested`.
**Measured.** Sitemaps and linked and indexed hidden pages: yes. Unlinked guessed paths: deliberately not.

### R1.5 Live progress

**How.** Every agent step, tool call, screenshot and cursor move is an event. The dashboard opens a WebSocket and shows
one tile per agent (all agents always on stage), the live noVNC desktops, a live feed and the report streaming in.
Finished scans replay from the store.
**Evidence.** `agents/core/events.py`, `apps/api/kavach_api/sinks.py`, `apps/web/components/AgentTheatre.tsx`; tests `tests/api/test_app.py::test_scan_then_backlog_over_websocket_matches_replay_file`, `::test_websocket_live_subscription_sees_every_event_once`.
**Measured.** Three live desktops streamed during a scan.

![Agent theatre: every agent on stage, live desktops and the feed](screenshots/03-theatre-all-agents.png)

### R1.6 Scan under 2 minutes

**How.** Two modes. **Quick** gives every agent a budget that fits 2 minutes. **Deep** (default) keeps the full limits
([ADR 0005](adr/0005-deep-and-quick-scan-modes.md)).
**Evidence.** `agents/core/base.py` (`scan_budget`), `apps/api/kavach_api/orchestrator.py` (`run_scan(mode=)`), `scripts/perf_scan.py`.
**Measured on the live API.**

| Target (public site) | Mode | Time | Under 120 s |
|---|---|---|---|
| Site 1 | Quick | 107 s | yes |
| Site 2 | Quick | 100 s | yes |
| Site 3 | Quick | 94 s | yes |
| Site 4 | Quick | 54 s | yes |
| Site 5 | Quick | 73 s | yes |
| Site 1 | Deep | 175 s | no |
| Site 2 | Deep | 144 s | no |

Quick: 5 of 5 under 2 minutes, p50 94 s. Deep: p50 144 s, max 175 s. Sites are named in [`evidence/SCAN_TIME.md`](evidence/SCAN_TIME.md).

![Scan modes: Deep and Quick](screenshots/02-scan-modes.png)

![Measured scan times](screenshots/21-scan-time.png)

### R1.7 Demo with a cloaking test site

**How.** `lab/server.py` is a fictional hacked college. Googlebot gets casino spam, a phone arriving from Google gets a
JavaScript redirect, a desktop visitor gets a clean page with a hidden link farm, plus a spam sitemap and a soft-404 area.
The cloud deployment refuses lab targets (`ALLOW_LAB_TARGETS=false`), so the lab demo runs on a local API.
**Evidence.** `lab/server.py`, `tests/e2e/test_main_flow_e2e.py`, `tests/api/test_lab_targets.py`.
**Measured.** The end-to-end test finds a `cloaking` finding whose Googlebot view has casino terms and whose desktop view has none.

![The lab site: desktop, Googlebot and phone views with the diff](screenshots/04-three-views-diff.png)

---

## 6 R2. Measured detection

### R2.1 Detect betting/spam in English, Hindi, Telugu

**How.** A classifier (TF-IDF characters and words, logistic regression, calibrated) normalises obfuscation, tags script
(en / hi / te / mixed) and was trained on English, Hindi and Telugu rows. It runs in every scan: Chameleon scores the desktop,
Googlebot and phone views and stores `p_spam`, label, language and top n-grams in `finding.data["classifier"]`.
**Evidence.** `agents/classifier/`, `agents/chameleon/agent.py` (`_classify`); tests `tests/classifier/test_classifier_phase2.py::test_script_detection_english_hindi_telugu_and_mixed`, `tests/chameleon/test_chameleon.py::test_every_view_is_scored_by_the_trained_classifier`.
**Measured.** English on real pages: see R2.2. **Hindi and Telugu are in synthetic training data only; all 100 real test pages are English.** The rule layer holds Latin-script terms. We say so in [`MODEL_CARD.md`](MODEL_CARD.md).

![Classifier scores for the three views of a finding](screenshots/10-classifier-scores.png)

### R2.2 On 50 compromised + 50 clean pages: precision >= 90%, recall >= 85%

**How.** 361 real pages (192 spam, 169 clean) from 42 sites. The test set is 100 pages (50 and 50) from 13 sites, split
**by site**: no site is in both training and test. The decision threshold (0.1882) was chosen on out-of-fold validation.
**Evidence.** `data/classifier/eval_report.json`, [`EVALUATION_CLASSIFIER.md`](EVALUATION_CLASSIFIER.md), [`MODEL_CARD.md`](MODEL_CARD.md); `tests/classifier/test_classifier_phase2.py` (31 tests, leakage and grouping checks).
**Measured.**

| Metric | Value | 95% bootstrap CI |
|---|---|---|
| Precision | **0.922** | 0.833-0.982 |
| Recall | **0.940** | 0.863-1.000 |
| F1 | 0.931 | |
| ROC-AUC / PR-AUC | 0.979 / 0.984 | |
| Confusion | TP 47, FP 4, FN 3, TN 46 | |
| Recall under leetspeak, zero-width, homoglyph | 0.940 (unchanged) | |

Both targets are met on this sample. The precision interval's lower bound (0.833) is under 0.90, so we call it met, not
proven. The figure is for the classifier on page text, not for the whole pipeline.

### R2.3 Every finding has a screenshot and a diff

**How.** Page-level findings (cloaking, redirect hijack, injected spam) carry up to three screenshots and the diff; the
evidence page and the CERT-In pack include them. DNS, certificate and search findings are text evidence. When no live
desktop is free, Chameleon falls back to HTTP and says there is no screenshot.
**Evidence.** `agents/chameleon/agent.py` (`_evidence`), `agents/translator/certin.py`, `apps/web/app/evidence/page.tsx`; tests `tests/chameleon/test_chameleon.py::test_browser_offline_uses_plain_http_and_says_so`.
**Measured.** All page-level findings carry both. Text-only for the other kinds, stated.

![Evidence page: screenshots and diffs for a finding](screenshots/09-evidence.png)

### R2.4 False positives reviewed and listed

**How.** All 7 errors on the test set (4 false positives, 3 false negatives) are listed with URL, site, score, top terms and a
written reason. False positives were vocabulary overlap ("download the app", "register") and a short e-mail-protection notice.
False negatives were a few planted words inside a long genuine page (dilution); the rule layer and the view diff still catch those.
**Evidence.** `data/classifier/error_review.csv`, [`EVALUATION_CLASSIFIER.md`](EVALUATION_CLASSIFIER.md).
**Measured.** 7 of 7 errors reviewed.

---

## 7 R3. Responsible disclosure

### R3.1 CERT-In format report

**How.** The Translator builds an A4 PDF with 10 numbered sections (reporter and organisation, incident type, affected system,
date and time, description, evidence with screenshots, indicators of compromise, likely root cause, remediation, status and
re-scan note), an English annex and a Telugu annex, plus a ZIP evidence pack with a **draft** e-mail to CERT-In. The e-mail
is written to a file and never sent. The PDF is labelled "DRAFT, not submitted" and the reporter fields are placeholders. The sections
follow the CERT-In incident form; an exact field-by-field match with CERT-In's current form has not been checked.
**Evidence.** `agents/translator/pdf.py`, `agents/translator/certin.py`, `data/samples/certin_sample.pdf`; `tests/translator/test_pdf_certin_phase2.py` (19 tests).
**Measured.** A sample PDF is in the repo.

![CERT-In incident report PDF](screenshots/06-certin-pdf.png)

### R3.2 Step-by-step remediation for the site admin

**How.** Numbered "What to do now" steps chosen by the finding kinds: change all admin, hosting, FTP and database passwords;
remove unknown files and users; inspect `.htaccess`, `wp-config.php` and theme `functions.php`; remove unknown Search Console
owners; delete dangling DNS records; update CMS and plugins; request a Google review. Pathfinder adds a root-cause checklist
used in PDF section 9. A public `/guide` page gives the same steps.
**Evidence.** `agents/translator/fallback.py` (`fix_steps`), `agents/pathfinder/reasoning.py`, `apps/web/app/guide/page.tsx`; `tests/translator/test_pdf_certin_phase2.py::test_remediation_uses_the_root_cause_checklist_or_the_default`.
**Measured.** 78 root-cause traces in the live data.

![Verdict and report with numbered fix steps](screenshots/05-verdict-report.png)

![Root causes: type of compromise, most likely way in, why it stayed hacked](screenshots/07-rootcauses.png)

### R3.3 Re-scans track whether fixed

**How.** The watchlist "Re-check now" starts a full scan. A green full scan of a listed site clears its flag with a dated
note; an inconclusive scan leaves it unchanged. An optional scheduler re-checks the whole watchlist (`KAVACH_SCHEDULER=1`).
**Evidence.** `apps/api/kavach_api/orchestrator.py` (`_mark_red`, `_clear_on_recheck`), `scheduler.py`; tests `tests/api/test_graph.py::test_recheck_clears_a_site_that_is_now_green`, `tests/api/test_orchestrator_round13.py::test_green_rescan_clears_the_compromised_flag_with_a_dated_note`.
**Measured.** 40 domains on the watchlist. A real cleaned-and-cleared site has not yet been observed; the path is covered by tests.

![Watchlist: every red site, status and re-check](screenshots/08-watchlist.png)

### R3.4 Dashboard lists all domains and status

**How.** The home page shows totals, risk levels, a suffix breakdown, a timeline, an India map and recent scans. The
watchlist lists every red site with risk score, headline, last scan, reported date, re-check and owner verification.
**Evidence.** `apps/web/app/page.tsx`, `apps/web/app/watchlist/page.tsx`; `tests/api/test_stats.py`.
**Measured.** 62 hosts found; 40 on the watchlist.

![Home dashboard](screenshots/01-home.png)

---

## 8 R4. Roles and protection

### R4.1 Login as analyst or admin, 403 for the wrong role

**How.** Roles `analyst` and `admin`. A signed session token (HMAC-SHA256, 12 hours) names user and role. Admin-only routes: audit
log, users, mark reported, re-check, ownership, root-cause backfill. An analyst gets `403 {"detail":"This action needs the admin role"}`.
**Evidence.** `apps/api/kavach_api/auth.py`, `users.py`; tests `tests/api/test_rbac_ratelimit_audit.py::test_analyst_is_refused_admin_routes`, `::test_admin_passes_admin_routes`, and the end-to-end test.
**Measured.** 26 tests in `tests/api/test_rbac_ratelimit_audit.py`.

![Login page](screenshots/11-login.png)

![An analyst is refused an admin page with 403](screenshots/13-analyst-403.png)

### R4.2 Inputs validated

**How.** Pydantic models with length, pattern and range limits on every body. Targets go through `normalize_target`
(domain syntax, http or https only). Evidence and report routes accept only UUIDs and paths inside the data folder.
Validation errors never echo a password, key or token. Private and internal addresses are refused on every fetch hop.
**Evidence.** `apps/api/kavach_api/main.py`, `orchestrator.py`, `tools/http.py`; tests `::test_bad_input_is_rejected_and_secrets_are_not_echoed`, `tests/api/test_app.py::test_bad_target_is_400_and_unknown_scan_is_404`, `tests/tools/test_http_ssrf_default.py`.

### R4.3 Rate limits (429)

**How.** Sliding window per user (per IP when signed out): 10 per minute for scans, hunts and sweeps; 20 per minute for the
public link check and login; 300 per minute otherwise. 5 failed logins per minute per IP lock that IP. Every 429 carries
`Retry-After` and is audited.
**Evidence.** `apps/api/kavach_api/ratelimit.py`, `auth.py`; tests `::test_heavy_route_returns_429_with_retry_after`, `::test_login_attempts_are_limited_per_ip`.
**Measured.** The admin page has a live demo button that triggers the limit.
Limits are held in process memory: fine for one API instance, not shared across several.

![Admin page: audit log and the rate-limit demo](screenshots/12-admin-audit-ratelimit.png)

### R4.4 Errors never crash

**How.** An outer error boundary turns an unhandled exception into `500 {"detail":"Internal error"}` and logs only the type and path.
Background jobs catch their own failures. A broken agent is unavailable, not fatal. Network failures become `retry_later`.
**Evidence.** `main.py` (`ErrorBoundary`), `registry.py`, `agents/core/base.py`; tests `::test_unexpected_error_is_500_json_and_the_app_survives`.

### R4.5 Passwords hashed

**How.** bcrypt, cost 12, per-user salt. Login takes the same time for unknown users and returns the same message.
**Evidence.** `apps/api/kavach_api/users.py`; tests `::test_password_hashing_and_verification`, `::test_wrong_password_and_unknown_user_are_401_with_the_same_message`.

### R4.6 Secrets only in `.env`

**How.** All settings come from the environment or `.env` (`agents/core/settings.py`). `.env` and `.env.*` are git-ignored; only
`.env.example` and `.env.cloud.example` are tracked. Tests read no `.env`.
**Evidence.** `.gitignore`, `.env.example`. A secret scan of the whole git history was not run.

### R4.7 Sensitive fields not exposed

**How.** `GET /api/users` never returns the hash. Audit details are scrubbed of keys named password, token, key, secret, hash,
ticket, cookie, authorization. Health reports only whether a provider key is set. Personal details are masked before text reaches a hosted model.
**Evidence.** `users.py`, `audit.py`, `agents/core/pii.py`; tests `::test_users_list_never_contains_a_password_hash`, `::test_audit_scrub_removes_secret_looking_keys_and_limits_length`, `tests/core/test_pii.py`.

### R4.8 Audit log (user, time, action) viewable by admin

**How.** Rows hold time, user, role, action, target, IP, status and detail. It records logins (success and failure), scans, hunts,
user changes, marking reported, re-checks, and every 403 and 429. Admin-only `GET /api/audit` and the Admin page. In Postgres the app
role can insert and select only: update, delete and truncate are revoked.
**Evidence.** `apps/api/kavach_api/audit.py`, `supabase/migrations/0003_users_audit.sql`; tests `::test_audit_records_logins_refusals_and_actions_and_is_admin_only`.

---

## 9 R5. Telugu / Hindi and accessibility

### R5.1 All screens in EN / TE / HI with a switch

**How.** A language switch (EN, తె, हि) in the top bar; the choice is remembered. Every page uses the translation hook. English,
Telugu and Hindi hold 571+ keys each for the screens, plus the main and admin files. The build fails if a Telugu or Hindi file lacks a
key that English has (`tsc`). Reports are English plus Telugu. The translations are not checked by a native speaker.
**Evidence.** `apps/web/lib/i18n.tsx`, `apps/web/components/LanguageSwitch.tsx`, `apps/web/locales/`; `pnpm exec tsc --noEmit` (run by `scripts/test.sh`).

![The verdict screen in Telugu](screenshots/14-telugu.png)

![The verdict screen in Hindi](screenshots/15-hindi.png)

### R5.2 Alerts with icon, colour and buzzer or voice

**How.** Verdict and link-check cards show an icon, a colour and visible text for danger, caution and all clear. A Web Audio buzzer
(three beeps for danger, one for caution, a rising tone for OK) is followed by the text spoken with Web Speech in `en-IN`, `te-IN` or
`hi-IN`. A replay button and a mute switch are provided. Speech depends on the voices installed on the device.
**Evidence.** `apps/web/lib/alerts.ts`, `apps/web/components/AlertBanner.tsx`. No automated UI test; checked by hand.

![Alert banner with icon, colour and text](screenshots/16-alert-banner.png)

### R5.3 360 px phone without horizontal scroll

**How.** Responsive layout; on phones the navigation becomes a menu.
**Measured.** All 14 UI 2 screens: scrollWidth = 360, no horizontal scroll (measured 19 Dec 2026; the script output is not committed).

![The dashboard at 360 px](screenshots/18-mobile-360.png)

### R5.4 Lighthouse accessibility >= 90

**How.** Lighthouse 13.9.0, mobile, 360 x 780, accessibility category, on all 15 screens (19 Dec 2026).
**Measured.** **14 screens at 100, watchlist 96** (its one contrast item was then fixed with `--color-ok-ink`). Every screen is above 90. See [`evidence/LIGHTHOUSE.md`](evidence/LIGHTHOUSE.md).

![Lighthouse accessibility results](screenshots/19-lighthouse.png)

### R5.5 First-run onboarding in at most 5 steps, replayable

**How.** A five-step tour on the first visit (what Kavach does; check a link or scan; the agent theatre; verdict and report; re-scan and
watchlist). Skip, Back, Next and Finish; focus stays in the dialog. The seen-flag is `kavach.onboarded` in `localStorage`; "Take the tour" in the top bar replays it.
**Evidence.** `apps/web/components/Onboarding.tsx`. No automated UI test.

![First-run onboarding, step 1 of 5](screenshots/17-onboarding.png)

---

## 10 NFR. Non-functional requirements

### NFR.1 Scan under 2 minutes

Quick mode: 5 of 5 under 2 minutes (p50 94 s, max 107 s). Deep (default): p50 144 s, max 175 s. Details in R1.6 and
[`evidence/SCAN_TIME.md`](evidence/SCAN_TIME.md).

### NFR.2 Coverage >= 60% and tests with one command

`scripts/test.sh` (or `scripts/test.ps1`) runs pytest with coverage, then `tsc --noEmit` for the dashboard. **1,009 passed**, 4
deselected (network and docker markers). Coverage **87.6%** line and branch (13,274 of 15,149), gate `fail_under = 60`. CI
(`.github/workflows/ci.yml`) also runs ruff, mypy, web lint and build, and a Docker image build. ruff is clean, mypy is clean (119
source files), TypeScript strict and ESLint are clean. The web app has type checks only, no unit-test coverage.

![Test run and coverage](screenshots/20-coverage.png)

### NFR.3 End-to-end test of the main flow

`tests/e2e/test_main_flow_e2e.py` serves the lab on a loopback port, logs in as analyst, posts a scan, runs the real FastAPI app and
LangGraph graph with the real Chameleon and Translator, and checks: a `cloaking` finding whose Googlebot view has casino terms and
desktop view has none, a red verdict, a report on disk, the event stream ending `done`, an analyst 403 on `/api/audit`, and the
admin's audit entry. Librarian, Locksmith and Pathfinder are stand-ins, models are `FakeLLM`, and there is no live desktop, so
the screenshot path is not part of this test. About 15 s.

### NFR.4 One-command setup and README

`scripts/setup.sh` (or `setup.ps1`) checks Python 3.14+, uv, Node and pnpm, creates `.env` from `.env.example` without
overwriting, and installs both sides. The README lists every environment variable, the test commands and the run commands. The
setup script was not re-run on a clean machine for this report.

![Self-check scorecard: PASS or FAIL per requirement](screenshots/23-scorecard.png)

---

## 11 Responsible disclosure and ethics

Kavach finds sites that someone else has hacked. The people running them are the victims. The rules below are in the code and
in [`../SECURITY.md`](../SECURITY.md); the reasoning is in [`ETHICS.md`](ETHICS.md).

1. **Passive evidence only.** Public pages and public data. No exploitation, logins, password guessing, form submission, port scans, or probing of unlinked paths.
2. **Minimal evidence.** A screenshot, the text difference, the redirect chain and public indicators. No personal data from the hacked site.
3. **Tell the owner and CERT-In first.** A finding becomes a plain-language report for the site's IT team and a CERT-In draft. The e-mail is drafted, never sent. A person reviews and sends it.
4. **Close the loop.** Reported sites stay on the watchlist until a later full scan finds them clean.
5. **Say what we do not know.** A timeout is "retry later", never "clean". The way in is "likely" with a confidence level.
6. **Fix mistakes openly.** A wrongly flagged clean site is corrected and the cause recorded (`data/classifier/error_review.csv`).
7. **Stop on request.** A site owner who asks is removed from future hunts and sweeps. This is a team commitment; there is no automated opt-out list in the code yet.
8. **Hosted models see masked data.** E-mails, phones, Aadhaar, PAN, cards, UPI IDs and IFSC codes are masked before text reaches a model (`agents/core/pii.py`).
9. **Unreported sites are not named** in demos or in this report. We count hosts and name none.

False positives can hurt an institution's name. That is why the classifier threshold is chosen for precision first, why a finding
needs evidence a person can read, and why nothing goes to CERT-In without a person.

---

## 12 Security

| Area | What it does | Where |
|---|---|---|
| Roles | `analyst` and `admin`; admin-only routes give 403 to an analyst; disabling a user ends their session at once | `apps/api/kavach_api/auth.py`, `users.py` |
| Sessions | HMAC-SHA256 tokens, 12 hours; separate 1-hour media tickets for images, reports and the live stream | `auth.py` |
| Passwords | bcrypt cost 12, per-user salt; same answer and time for unknown user and wrong password | `users.py` |
| Rate limits | 10 per minute for scans, 20 for login and link check, 300 otherwise; 5 failed logins per minute per IP; `429` with `Retry-After` | `ratelimit.py`, `auth.py` |
| Audit log | Time, user, role, action, target, IP, status; append-only for the database role | `audit.py`, `supabase/migrations/0003_users_audit.sql` |
| Input validation | Length and pattern limits on every body; domains normalised; UUID and path checks; errors never echo secrets | `main.py` |
| SSRF guard | Private and internal addresses refused on every fetch hop | `tools/http.py`, `tests/tools/test_http_ssrf_default.py` |
| Secrets | Only in environment variables or `.env` (git-ignored); tests read no `.env` | `agents/core/settings.py`, `.gitignore` |
| Personal data to models | Masked before text reaches a hosted model | `agents/core/pii.py` |
| Edge | TLS and HSTS at Caddy; only ports 80 and 443 published; live-desktop stream needs a ticket and is view-only; security headers on the dashboard | `infra/cloud/Caddyfile`, `apps/web/next.config.ts` |
| Stored evidence | Served only from inside the data folder; HTML and SVG sent as plain text; report HTML sandboxed; hacked pages rendered only in remote desktops | `main.py`, `tools/browser.py` |
| Database | Row level security on every table; the browser has no policy | `supabase/migrations/` |
| Errors | Unexpected error becomes `500 {"detail":"Internal error"}`; only the type and path are logged | `main.py` (`ErrorBoundary`) |

Open items are listed in [`THREAT_MODEL.md`](THREAT_MODEL.md): a content security policy for the dashboard, named admin
accounts in place of the shared access key, and a dependency vulnerability check in CI. A secret scan of the full git
history was not run. A vulnerability in Kavach can be reported privately: [`../SECURITY.md`](../SECURITY.md).

---

## 13 Known limitations and how we handle them

Kavach tells you where it is weak. Each limit below has its impact, what is in place today, and the roadmap item that
closes it. The same list drives the "Known gaps" in [`TRACEABILITY.md`](TRACEABILITY.md).

| # | Limitation | Impact | Mitigation in place | Roadmap |
|---|---|---|---|---|
| 1 | **Real test pages are English only.** All 100 held-out pages are English (`per_language`: hi 0, te 0). Hindi and Telugu are covered by synthetic training text written by the team, not checked by a native speaker. The rule layer (`tools/scoring.py`) holds Latin-script terms only | Precision and recall for Hindi or Telugu pages on real sites are unknown. Spam written only in Devanagari or Telugu script could be missed by the rule layer | The classifier tags script (en / hi / te / mixed) and runs on every view; the view diff and redirect checks do not depend on language; the model card and `EVIDENCE.md` say the number is English-only (`docs/MODEL_CARD.md`, `docs/DATA_CARD.md`) | Collect a real Hindi and Telugu set with native-speaker labels (see Future scope) |
| 2 | **Deep scan takes longer than 2 minutes.** Deep (the default) has p50 144 s, max 175 s | A user who picks Deep waits 2.5 to 3 minutes | **Quick scan** exists and is measured: 5 of 5 under 2 minutes (p50 94 s, max 107 s). Every Quick shortcut is stated in the findings (`docs/evidence/SCAN_TIME.md`, ADR 0005) | Parallelise more of Deep; cache certificate and DNS lookups |
| 3 | **Passive only: unlinked paths are not probed.** Kavach never guesses hidden paths, never logs in, never submits forms | A spam page that no sitemap, link or Google result mentions is not found by a scan | Sitemaps (including index sitemaps and attacker-added ones), up to 80 inner pages, subdomains and Google's own index are all read. Cloaking is found from the pages that are linked (ADR 0002) | Verified-owner mode through the Search Console API, where the owner has granted access (see Future scope) |
| 4 | **LLM dependence.** Agents use hosted models (Groq, Gemini, OpenRouter via LiteLLM) on free tiers | A provider outage or quota stop slows or weakens judging and report writing | Every AI step has a rule-based fallback; a model failure gives "unknown", never "clean"; three providers in fallback order; personal data is masked before text reaches a model (ADR 0003, `agents/core/llm.py`, `agents/core/pii.py`) | Fine-tune a small model for the judging steps; optional paid backup key is already supported |
| 5 | **The root cause is "likely", not certain.** Pathfinder uses public evidence only: software versions against NVD, end-of-life data, Wayback, certificate logs, DNS and ASN | Without the server's logs the way in cannot be proven. A wrong guess could send an owner to fix the wrong thing first | Every cause carries a confidence level and the report says only the site's own logs can confirm it; the owner checklist covers all common entry points, not only the top guess (`agents/pathfinder/reasoning.py`) | Ask the owner for access-log excerpts through an optional upload on the report page |
| 6 | **Free-tier quotas.** SerpAPI free plan is 250 searches a month (a hunt uses 8 to 12, a Deep scan 1 to 3); LLM free tiers rate-limit; Supabase and Vercel are free tiers | Heavy use can exhaust search quota; hunts stop for the month | Quota guard stops at 230 live searches; 7-day cache; the free Sweeper uses sitemaps and no search quota; no search key gives "retry later", never "clean" (`tools/search.py`) | Paid search plan or Brave key at national scale (see Feasibility) |
| 7 | **Classifier test set is small.** 100 pages from 13 sites. Precision CI lower bound 0.833 is under 0.90 | The 0.90 target is met on this sample, not proven. Labels come from the same term list the model partly learns | Split by site (0 overlap), threshold chosen on out-of-fold validation, bootstrap CIs published, every one of 7 errors reviewed (`docs/EVALUATION_CLASSIFIER.md`, `data/classifier/error_review.csv`) | Grow the real set; add independent human labels |
| 8 | **Separator trick is a known gap.** Spam with letters split by dots was not designed against | A determined attacker could lower the classifier score | The rule layer and the three-view diff do not depend on the classifier; the classifier is advisory and does not change the verdict (`docs/EVALUATION_CLASSIFIER.md`, robustness) | Add separator folding to feature extraction |
| 9 | **A real cleaned-and-cleared site has not been observed.** The re-check path is tested, not seen on a real fixed site | We cannot yet quote a time-to-fix | `tests/api/test_graph.py::test_recheck_clears_a_site_that_is_now_green` and three more tests; inconclusive scans never clear a flag | Track real sites after disclosure and publish time-to-fix |
| 10 | **No automated browser UI tests.** The dashboard has type checks, lint, Lighthouse and manual checks | A UI regression in alerts or onboarding would not fail CI | `tsc --noEmit` fails on a missing translation key; Lighthouse run on all 15 screens | Add Playwright UI tests for alerts and onboarding |
| 11 | **Rate limits and the lab demo are single-instance.** Limits live in process memory; the cloud refuses lab targets | A second API instance would not share counters | One API instance today; Redis is provisioned for this | Move counters to Redis when a second instance is added |
| 12 | **Reports are English and Telugu only.** The dashboard is English, Telugu and Hindi; API error messages are English | A Hindi-speaking admin reads the report in English or Telugu | The `/guide` page and the dashboard are in all three languages | Add a Hindi report (see Future scope) |

### Things that are not limitations of detection but are worth knowing

- A **green** result means the checks that finished found nothing. It is not a clearance: a site can be hacked after the check.
- A false positive can hurt an institution's name. So the classifier threshold is chosen for precision first, a finding needs
  evidence a person can read, nothing is sent to CERT-In by the software, and a wrongly flagged clean site is corrected and
  recorded (`docs/ETHICS.md`, section 4).
- Network failures and timeouts become `retry_later`, never "clean".

---

## 14 Feasibility

Kavach is already running. This page says what it costs, what limits it, and how it could move into CERT-In, NIC or a
state IT department. Every number comes from the team's own deployment and measurements.

### Technical feasibility

| Question | Answer | Evidence |
|---|---|---|
| Does it work on real sites? | Yes. 62 distinct compromised official hosts found in 10 days (9-19 Dec 2026): 11 `.gov.in` / `.nic.in`, 49 `.ac.in` / `.edu.in` / `.res.in`. 174 runs (84 full scans, 22 hunts), 962 findings | Live database |
| Can it be checked by someone else? | One command runs 1,009 offline tests at 87.6% coverage; an end-to-end test covers the main flow; CI runs ruff, mypy, pytest, web lint and build, and a Docker build | `scripts/test.sh`, `tests/e2e/test_main_flow_e2e.py`, `.github/workflows/ci.yml` |
| Is the detection accurate? | Precision 0.922, recall 0.940 on 100 held-out real pages (English), with confidence intervals and every error reviewed | `docs/EVALUATION_CLASSIFIER.md` |
| Is it fast enough? | Quick scan: 5 of 5 under 2 minutes (p50 94 s). Deep scan: p50 144 s | `docs/evidence/SCAN_TIME.md` |
| Does it depend on hard-to-get parts? | No local models and no GPU. Hosted models (Groq, Gemini, OpenRouter) with rule-based fallbacks; Postgres on Supabase; plain Docker | `agents/core/llm.py`, `docker-compose.cloud.yml` |
| What breaks if a provider fails? | The agent falls back to rules, or reports "unknown" or "retry later". It never reports "clean" because something failed | `agents/core/base.py`, ADR 0003 |

### Operational feasibility

- **One small VM.** The API, Caddy, Redis, three headed-Chromium desktops with noVNC and a fast-fetch worker run in Docker
  Compose on an Azure B2as_v2 VM in Central India (`docker-compose.cloud.yml`).
- **Auto-shutdown at night** keeps the bill down; the dashboard on Vercel stays up and reads the database.
- **Deploy is scripted** (`scripts/deploy-cloud.sh`, `infra/README.md`, `HANDOVER.md`).
- **Staffing.** Disclosure stays human: a person reviews the evidence and sends the CERT-In e-mail. The software drafts it and never sends it.
- **Roles and audit.** Analysts scan; admins manage users and reports; every action is in an append-only audit log.

### Cost

| Item | Cost per month | Basis |
|---|---|---|
| Azure B2as_v2 VM | About INR 8 per hour while running. At 12 hours a day: about INR 2,900. Always on: about INR 5,800 | Facts: ~INR 8/hour with night auto-shutdown. The two totals are 8 x 360 h and 8 x 720 h |
| Vercel (dashboard) | INR 0 | Free tier |
| Supabase (Postgres + pgvector) | INR 0 | Free tier |
| LLMs (Groq, Gemini, OpenRouter) | INR 0 | Free tiers |
| SerpAPI | INR 0 | Free plan, 250 searches a month |

| Per action | Search calls | Money | Basis |
|---|---|---|---|
| Quick or Deep scan of one site | 1 to 3 (Deep) | INR 0 extra. VM share about INR 0.2 (94 s) to 0.4 (175 s) | Derived: 8 / 3600 x seconds |
| Hunt (finds new sites) | 8 to 12 | INR 0 extra within the free plan | Facts |
| Free sitemap sweep | 0 | INR 0 extra | `agents/sweeper` reads only the site's own files |

Within 250 searches a month, that is roughly 20 to 30 hunts, or 80 to 250 Deep scans, or a mix. A paid search plan removes
the limit; the quota guard (`tools/search.py`) stops at 230 live calls so the free plan is never exceeded.

### Scaling path

1. **Today.** One VM, three live desktops, one API instance. Enough for this team's checks.
2. **More throughput.** Add desktops (each is one container, `infra/desktop/Dockerfile`) and fetch workers in other regions (`infra/fetch-worker/`). The Go fetcher (`services/fetcher-go/`) already batches fetches.
3. **More than one API instance.** Move the rate-limit counters from process memory to Redis (already provisioned) and run workers behind Caddy.
4. **Search quota.** Use the free Sweeper (sitemaps, no search quota) for breadth, and a paid search plan for the Librarian and Hunter.
5. **Database.** Supabase Postgres scales with the plan; the schema is plain SQL (`supabase/migrations/`).

### Deployment path for CERT-In, NIC and state IT departments

| Option | What the department runs | What they get |
|---|---|---|
| **A. Hosted by the team, department as a user** | Nothing. Staff get analyst or admin accounts | Dashboard, reports, watchlist, immediately |
| **B. Self-hosted in a government cloud** | `docker compose` from the repo on a VM (`docker-compose.cloud.yml`), their own Postgres, their own model keys | Data stays inside the department. The same code, the same tests |
| **C. Feed into an existing SOC** | Read-only API: `GET /api/watchlist`, `/api/scans`, and STIX 2.1 export `GET /api/stix/{scan_id}` | Findings in the department's own tooling |

Steps for A or B: create accounts (`KAVACH_ADMIN_USER`, `KAVACH_ANALYST_USER`), set model and search keys in `.env`, set `KAVACH_SECRET`, run the setup script, and turn on the re-check scheduler (`KAVACH_SCHEDULER=1`). Everything else is in the README.

### Legal and ethical feasibility of passive scanning

- **What Kavach sends.** GET requests that any visitor or crawler could send: a normal browser, Googlebot's user agent, and a phone arriving from Google. One request per server every 2 seconds. No logins, no password guessing, no exploitation, no form submission, no APK downloads, no port scans, no probing of unlinked paths (`tools/http.py`, ADR 0002).
- **What it stores.** A screenshot, the text difference, the redirect chain and public indicators. No personal data is collected from the hacked site. Personal details are masked before text reaches a hosted model (`agents/core/pii.py`).
- **Who decides.** A confirmed finding becomes a report for a person to review. The CERT-In e-mail is a draft that is never sent by the software.
- **Stopping on request.** A site owner who asks us to stop is removed from future hunts and sweeps. This is a team commitment; there is no automated opt-out list in the code yet.
- **A caution.** The Googlebot user agent is sent from our own address, not Google's. Some sites may serve it something different from real Googlebot. We record this caveat when a site blocks it (`docs/ETHICS.md`, section 4).
- **Not legal advice.** We have not had the approach reviewed by a lawyer. A department adopting Kavach should confirm the legal basis for scanning public pages under its own rules.

Full reasoning: [`ETHICS.md`](ETHICS.md), [`../SECURITY.md`](../SECURITY.md), [`THREAT_MODEL.md`](THREAT_MODEL.md).

---

## 15 Future scope

Each item names the gap in [`LIMITATIONS.md`](LIMITATIONS.md) it closes and the part of the code it would touch.
None of this is claimed as done.

| # | Item | What it adds | Closes | Where it would plug in |
|---|---|---|---|---|
| 1 | **Search Console API for verified owners** | A site owner who has proven ownership (the DNS TXT check already exists) grants read access. Kavach then reads the owner's own security issues and indexed URLs, and can see spam pages that nothing public links to | Limit 3 (unlinked paths); passive-only rule stays for everyone else | `apps/api/kavach_api` ownership routes (`/api/domains/{domain}/ownership`), `agents/librarian` |
| 2 | **CERT-In API or feed** | If CERT-In offers a submission interface, send the reviewed draft through it. A person still approves every report | Manual e-mailing of the draft | `agents/translator/certin.py`; keep the human approval step |
| 3 | **More Indian languages** | Tamil, Kannada, Bengali and Marathi first, because they are among the most widely spoken Indian languages after Hindi and Telugu. The language switch, the alert voices (`ta-IN`, `kn-IN`, `bn-IN`, `mr-IN`) and the report translator are built per language | Limit 12 | `apps/web/locales/`, `agents/translator`, `agents/classifier/augment.py` |
| 4 | **Browser extension** | Warn a visitor before they open a watchlisted or look-alike site. A Chrome extension exists (`extensions/chrome/`, lists matched locally); this adds Firefox and a store release | Citizen reach | `extensions/chrome/` |
| 5 | **National dashboard** | One view per state and department: counts, time-to-fix, repeat offenders, shared attacker infrastructure (the campaign graph exists in `apps/api/kavach_api/campaigns.py`) | Today one dashboard for one team | `apps/web/app/campaigns`, `apps/api/kavach_api/stats` routes |
| 6 | **Scheduled sweeps of all `.gov.in`** | The free Sweeper already reads each site's own `robots.txt` and sitemaps with no search quota. Run it on a schedule across every `.gov.in`, `.nic.in`, `.ac.in`, `.edu.in` and `.res.in` host, at the 2 s politeness gap | Limit 6 (quota) | `agents/sweeper`, `apps/api/kavach_api/scheduler.py` |
| 7 | **Real Hindi and Telugu dataset** | Collect real pages in both scripts, labelled by native speakers, and publish the aggregate numbers as we did for English | Limit 1 | `data/classifier/`, `scripts/build_classifier_dataset.py`, `docs/DATA_CARD.md` |
| 8 | **LLM fine-tuning** | Fine-tune a small open model on the labelled pages so judging does not depend on free-tier providers. This is a later, optional step; the rule fallbacks stay | Limit 4 | `agents/core/llm.py`, `agents/classifier/` |
| 9 | **Alerts to NIC** | Send the reviewed notice to the National Informatics Centre contact for `.gov.in` and `.nic.in` hosts, next to the CERT-In draft | Slower disclosure | `apps/api/kavach_api/alerts.py`, `agents/translator` |
| 10 | **Owner log upload for root cause** | Let an owner share access-log excerpts so Pathfinder can move "likely" to "confirmed" | Limit 5 | `agents/pathfinder`, report page |
| 11 | **Time-to-fix tracking** | Follow reported sites until cleared and publish the median time | Limit 9 | `apps/api/kavach_api/orchestrator.py` (`_clear_on_recheck`) |
| 12 | **Automated UI tests** | Playwright tests for alerts, onboarding and language switch | Limit 10 | `apps/web`, `.github/workflows/ci.yml` |

### Order we would build them in

1. Items 7 and 12 first: they make what exists more trustworthy.
2. Items 6 and 9 next: they raise coverage and speed up disclosure.
3. Items 1 and 2 need agreements with Google verification flows and with CERT-In, so they depend on other parties.
4. Items 3, 4, 5, 8, 10 and 11 follow.

---

## 16 Impact

- **For site owners.** A hacked site that hides its spam from its own owner gets found, with proof (three screenshots, a diff)
  and a numbered fix list in English or Telugu, without the owner having to know the site is hacked.
- **For CERT-In and NIC.** A ready draft in incident format, with indicators and a likely cause, that a person reviews and sends.
  The 62 hosts found in 10 days are a working list to start from.
- **For citizens.** Fewer people sent to betting sites from a page that carries a government or university name. A citizen link
  check and a Chrome extension (`extensions/chrome/`) warn before a click.
- **For the field.** The classifier, its evaluation (site-grouped, with confidence intervals and every error reviewed), and the
  lab site for cloaking are open in the repo for others to check and reuse.
- **Honest scope.** Kavach finds and drafts. It does not fix sites, and it does not replace the people who run them.

---

## Appendix A. Verification commands

```bash
# 1. All offline tests, coverage gate (60%) and web type check. Expect: 1,009 passed, coverage 87.6%.
scripts/test.sh                              # PowerShell: .\scripts\test.ps1

# 2. Self-check scorecard: PASS or FAIL per requirement. Output is also saved to docs/evidence/SCORECARD.md.
python scripts/requirements_check.py

# 3. The live system
#    Dashboard:  https://kavach-ao.vercel.app
#    API health: https://kavach-ao.centralindia.cloudapp.azure.com/api/health

# More
bash scripts/py -m pytest -q tests/e2e                              # main-flow test alone (about 15 s)
bash scripts/py -m pytest -q tests/api/test_rbac_ratelimit_audit.py # R4 (26 tests)
bash scripts/py -m agents.classifier.evaluate                       # R2 (needs the rebuilt dataset: scripts/build_classifier_dataset.py)
bash scripts/py scripts/perf_scan.py --mode quick <targets...>      # scan time (needs KAVACH_API and KAVACH_TOKEN)
```

Lighthouse: see the command in [`evidence/LIGHTHOUSE.md`](evidence/LIGHTHOUSE.md). Setup on a new machine: `scripts/setup.sh` or `scripts/setup.ps1`.

---

## Appendix B. Requirement traceability summary

Full table with code, tests, screenshot, video time and measured result per row: [`../EVIDENCE.md`](../EVIDENCE.md).
Status wording and caveats: [`TRACEABILITY.md`](TRACEABILITY.md).

| Requirement | Summary | Status | Screenshot | Details |
|---|---|---|---|---|
| R1.1 | Three views (desktop, Googlebot, phone from Google) | Met | 04 | EVIDENCE.md, R1 |
| R1.2 | Sentence-level diff, spam terms highlighted | Met | 04 | EVIDENCE.md, R1 |
| R1.3 | Google results checked for spam | Met | 22 | EVIDENCE.md, R1 |
| R1.4 | Sitemaps, inner pages, subdomains; unlinked paths not guessed | Partly met (by design) | 03 | EVIDENCE.md, R1 |
| R1.5 | Live progress over WebSocket | Met | 03 | EVIDENCE.md, R1 |
| R1.6 | Quick scan 5/5 under 2 minutes | Met (Quick mode) | 02, 21 | EVIDENCE.md, R1 |
| R1.7 | Cloaking lab site | Met (local) | 04 | EVIDENCE.md, R1 |
| R2.1 | EN / HI / TE detection | Partly met (English measured on real pages) | 10 | EVIDENCE.md, R2 |
| R2.2 | Precision 0.922, recall 0.940 on 100 real pages | Met (English) | 10 | EVIDENCE.md, R2 |
| R2.3 | Screenshot and diff per page-level finding | Partly met (text for other kinds) | 09, 04 | EVIDENCE.md, R2 |
| R2.4 | 7 errors reviewed | Met | 10 | EVIDENCE.md, R2 |
| R3.1 | CERT-In format PDF, draft e-mail | Met (draft) | 06 | EVIDENCE.md, R3 |
| R3.2 | Step-by-step remediation | Met | 05, 07 | EVIDENCE.md, R3 |
| R3.3 | Re-scans track fixes | Met in code and tests | 08 | EVIDENCE.md, R3 |
| R3.4 | Dashboard lists domains and status | Met | 01, 08 | EVIDENCE.md, R3 |
| R4.1 | Roles, 403 | Met | 11, 13 | EVIDENCE.md, R4 |
| R4.2 | Input validation | Met | 12 | EVIDENCE.md, R4 |
| R4.3 | Rate limits, 429 | Met | 12 | EVIDENCE.md, R4 |
| R4.4 | Errors never crash | Met | - | EVIDENCE.md, R4 |
| R4.5 | bcrypt passwords | Met | 11 | EVIDENCE.md, R4 |
| R4.6 | Secrets only in `.env` | Met (working tree) | - | EVIDENCE.md, R4 |
| R4.7 | Sensitive fields not exposed | Met | 12 | EVIDENCE.md, R4 |
| R4.8 | Audit log, admin only | Met | 12 | EVIDENCE.md, R4 |
| R5.1 | EN / TE / HI on all screens | Met (dashboard) | 14, 15 | EVIDENCE.md, R5 |
| R5.2 | Icon, colour, buzzer, voice | Met by inspection | 16 | EVIDENCE.md, R5 |
| R5.3 | 360 px, no horizontal scroll | Met | 18 | EVIDENCE.md, R5 |
| R5.4 | Lighthouse accessibility, all screens above 90 | Met | 19 | EVIDENCE.md, R5 |
| R5.5 | Five-step replayable onboarding | Met by inspection | 17 | EVIDENCE.md, R5 |
| NFR.1 | Scan under 2 minutes | Met (Quick) | 21, 02 | EVIDENCE.md, NFR |
| NFR.2 | Coverage 87.6%, one command | Met | 20 | EVIDENCE.md, NFR |
| NFR.3 | End-to-end main flow test | Met (offline) | 20, 23 | EVIDENCE.md, NFR |
| NFR.4 | One-command setup, README | Met by reading | 23 | EVIDENCE.md, NFR |

