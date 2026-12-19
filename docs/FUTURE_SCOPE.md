# Future scope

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

## Order we would build them in

1. Items 7 and 12 first: they make what exists more trustworthy.
2. Items 6 and 9 next: they raise coverage and speed up disclosure.
3. Items 1 and 2 need agreements with Google verification flows and with CERT-In, so they depend on other parties.
4. Items 3, 4, 5, 8, 10 and 11 follow.
