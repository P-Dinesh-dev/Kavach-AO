# Ethics

Kavach looks at websites that other people own and that someone else has already hacked. The aim is to help their
owners fix the problem. This page says what Kavach will and will not do, what data it handles, and where it can be
wrong. The matching security policy is [SECURITY.md](../SECURITY.md); the misuse analysis is
[THREAT_MODEL.md](THREAT_MODEL.md).

## 1. Passive-only rules

These are rules of the code (`CONTRACT.md`, "Ground rules"), not only intentions.

| Rule | How it is enforced |
|---|---|
| Public pages and public search results only | The only sources are the page itself, Google results (SerpAPI, Brave), certificate logs (crt.sh), DNS, RDAP, Common Crawl, Wayback, NVD and endoflife.date. No private feeds, no scraping behind a login |
| No exploitation, no vulnerability testing | No module sends an exploit, a payload, a fuzz string or a credential. Pathfinder only matches a version string already visible on the page to public advisories, and says its conclusion is a likely cause with a confidence level (`agents/pathfinder/agent.py`) |
| No login to a target, no form submission | Victim Simulator picks from a fixed menu (wait, scroll, tap a same-site link, stop); the code has no form or credential action (`agents/victim_sim/agent.py`) |
| No guessing of hidden paths, no port scans, no brute force | Pages come from the home page, its links, sitemaps and search results. One made-up path is requested for the soft-404 check; `readme.html` and `CHANGELOG.txt` are read for a version (`tools/soft404.py`, `tools/fingerprint.py`) |
| No binary downloads | `tools/http.py` refuses `.apk`, `.exe`, `.zip` and other binary types, by URL and by content type |
| Hacked pages are rendered only in remote desktops | Screenshots come from headed Chromium in three containers, never from an analyst's own browser (`tools/browser.py`, `infra/desktop`) |
| Gambling links are not crawled | They are recorded as domains. The Sweeper never requests the gambling URLs it flags (`tests/sweeper/test_sweeper.py::test_gambling_urls_are_never_requested`) |
| Be polite to every site | At least 2 s between requests to one host (`PER_DOMAIN_MIN_INTERVAL_S`), a cap of 3 MB per page, step and time budgets per agent, 10 scan starts per minute per user |
| Never send a report on our own | The CERT-In e-mail is a draft file; the PDF says "DRAFT, not submitted" with blank reporter fields (`agents/translator/certin.py`, `pdf.py`) |
| Never call a failed check "clean" | A timeout, a block or a refusal is `retry_later`; if the report step fails the verdict is `unknown` (`orchestrator.py` `_final_verdict`) |

## 2. Data Kavach handles

| Data | Source | Kept where | Notes |
|---|---|---|---|
| Public page text, titles, URLs, redirect chains | The scanned site | Findings in Supabase; screenshots and reports in `DATA_DIR` | Evidence of the hack. Page text is capped (classifier data: 4,000 characters per page) |
| Screenshots of the three visitor views | Remote desktops | `DATA_DIR/evidence/<scan_id>/` | Served only to a signed-in user, by ticket |
| DNS, certificate, registration, archive and vulnerability data | Public services | Findings | Public by nature |
| Search queries (`site:domain` plus spam words) | Sent to SerpAPI / Brave | Provider logs; 7-day local cache | Contains the domain being checked |
| Staff accounts: username, role, bcrypt hash | Admin creates them | `users` table | No e-mail, no phone, no real name is required |
| Audit log: user, time, action, target, IP | The API | `audit_log` table | Admin-only |
| Links typed into the public "Check a link" page | A member of the public | Not written to the database (no write found in `apps/api/kavach_api/check.py`) | The URL is sent to Google Safe Browsing and fetched once as a phone visitor, with private addresses blocked |

**No personal data is collected from the scanned sites on purpose.** Page text can still contain a name, e-mail or
phone number of an official or student. Before any text goes to a hosted model, emails, Indian mobile numbers,
Aadhaar numbers (checksum-verified), PAN, payment cards (Luhn-verified), UPI IDs and IFSC codes are replaced with
placeholders and restored in the answer (`agents/core/pii.py`, `KAVACH_PII_GUARD`). Logs, events and the tracing
service get counts only. The mask works on patterns; a name written in free text is not masked. How often it
triggers in real scans has not been measured (`HANDOVER.md` says it was not seen in a real scan).

Test data: `lab/server.py` is fictional (a made-up college, `.example` spam domains).

## 3. Hosted language models

Kavach uses hosted providers only (Groq, Gemini, OpenRouter through LiteLLM; the model ids are in
`agents/core/settings.py`). No local or self-hosted model is used.

- What is sent: public page excerpts, titles, snippets, finding summaries, and in the report step the findings of
  one scan, after personal-data masking. No credentials, no staff data.
- Telugu text: Sarvam AI is used when a key is set (the English report text is sent to it); otherwise the language
  model translates (`agents/translator/telugu.py`).
- Cost and quota are recorded per call (`tools/usage.py`). Free tiers bill nothing, list prices are shown.
- Providers may keep prompts under their own terms. Kavach does not control that.
- The model is not the only judge: plain rules run first and can overrule it, and every verdict shows its evidence.
  A model failure falls back to rules, never to "clean".

## 4. Limits and known false-positive classes

What Kavach can get wrong, with where each is recorded.

| Class | What happens | Source |
|---|---|---|
| Honest pages that use betting words | News about a lottery or a sports event, "download the app" on an accessibility page, "register" and sign-up text can score as spam. The classifier flagged two NCERT pages and two nbu.ac.in pages this way | `data/classifier/error_review.csv` (4 false positives) |
| Boilerplate | A Cloudflare e-mail-protection notice is short and generic and scored 0.42 | `data/classifier/error_review.csv` |
| Words inside other words | URL words that straddle separators once flagged press-release pages ("celebration**s-at-ta**nk" read as "satta"). Fixed: words now match inside one URL token or as whole tokens; the false rows were deleted and the user told | `HANDOVER.md` (14 Dec), `tools/scoring.py` |
| Spam diluted by genuine text | A few planted words in a long real page keep the classifier score low (3 false negatives). The rule layer and the view difference still catch these | `data/classifier/error_review.csv` (3 false negatives) |
| Soft-404 sites | A site that returns 200 for any path can echo a spam-looking path in its own title. Kavach requests a made-up path and ignores echoed words | `tools/soft404.py`, `tests/chameleon/test_chameleon.py::test_soft_404_echo_of_spam_path_is_not_flagged` |
| Sites that block bots | A fake Googlebot may get a 403 or a challenge. Kavach falls back to the phone view and records the caveat; a site that refuses every view is `retry_later` | `tests/chameleon/test_chameleon.py::test_waf_blocked_googlebot_with_no_spam_is_clean_with_caveat` |
| Stale search results | Google may still show pages already removed. Each result is fetched again and marked live or stale | `agents/librarian/agent.py` |
| Languages | Real-page accuracy is measured on English only. Hindi and Telugu spam is covered by synthetic training text written by the authors, not checked by a native speaker; the rule word lists are Latin script | `docs/MODEL_CARD.md`, `docs/TRACEABILITY.md` (R2.1) |
| Adversarial spam | The separator trick (letters split by dots) was not designed against and is a known gap in the classifier | `docs/EVALUATION_CLASSIFIER.md` (robustness) |
| Small test set | 100 pages from 13 sites. Precision 0.922 with a 95 % interval of 0.833 to 0.982. Labels come from the same word list the model partly learns | `docs/EVALUATION_CLASSIFIER.md`, `docs/DATA_CARD.md` |
| Cause of the hack | Pathfinder reports the most likely way in with a confidence. Only the site's own logs can confirm it | `agents/pathfinder/reasoning.py` |
| A "green" result | Means the checks that finished found nothing. It is not a clearance: a site can be hacked after the check | `agents/translator/fallback.py` ("Why it matters") |

A false positive can hurt an institution's name. For that reason the classifier threshold is chosen for precision
first, a finding needs evidence a person can read, nothing is sent to CERT-In by the software, and a flagged clean site
is corrected and recorded.

## 5. What the team does with findings

1. **Confirm.** A lead from the Hunter or Sweeper is not reported until Chameleon re-checks it live and shows the three
   views.
2. **Draft.** Translator writes a plain-language report (English and Telugu) with numbered fix steps, and a CERT-In
   incident draft with screenshots, indicators and the likely cause.
3. **Review and send by a person.** A team member reads the evidence and sends the CERT-In draft and the owner notice
   themselves. The software never sends them. An admin then marks the site "reported" with the date.
4. **Keep the site private until notice.** Names appear only to signed-in users; public pages show counts. See
   `SECURITY.md` for the policy and for the places in the public repository that do not yet follow it.
5. **Re-check.** The watchlist re-scans a reported site. A green full scan clears it with a dated note.
6. **Keep records.** Every action by a staff member is in the audit log.
7. **Correct mistakes.** A wrong finding is deleted and the reason recorded.

Open actions (owner: the team):

- Confirm that owners or CERT-In were notified for the sites named in the public repository, or replace the names with
  placeholders, before the project is shown more widely (`SECURITY.md`).
- Decide whether `data/classifier/real_pages.jsonl` (third-party page text, currently git-ignored) will ever be
  shared; share the aggregate report instead.
- Have a native Hindi and Telugu speaker review the interface text, the synthetic training phrases and the Telugu
  report.
- Add the opt-out list promised in `SECURITY.md`, rule 8.
