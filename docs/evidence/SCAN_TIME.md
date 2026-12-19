# Scan time evidence (R1, NFR)

Measured with `scripts/perf_scan.py` against the live API (Azure, Central India) on 2026-12-19, one scan at a
time, wall-clock from `POST /api/scans` to status `done`. Raw output: `reports/perf_quick.json`, `reports/perf_deep.json`
(git-ignored; regenerate with the commands below).

Kavach has two scan modes (`POST /api/scans` body `mode`, and a choice on the Scan page):

- **Quick** - the same agents with time budgets that keep the whole scan under 2 minutes (fewer inner pages, shorter
  lookups, the template report when the AI is slow). Every shortcut is stated in the findings.
- **Deep** (default) - every check with the original limits.

| Target | Mode | Time | Under 120 s | Verdict |
|---|---|---|---|---|
| https://ciet.ncert.gov.in/betting/maxwin | quick | 107.03 s | yes | red |
| https://abss.ac.in/casino-related-play-games-online/ | quick | 100.09 s | yes | red |
| https://dietkandhamal.scert.odisha.gov.in/ | quick | 93.61 s | yes | amber |
| https://anits.org/ | quick | 53.98 s | yes | green |
| https://www.karnataka.gov.in/ | quick | 73.35 s | yes | green |
| https://ciet.ncert.gov.in/betting/maxwin | deep | 174.66 s | no | red |
| https://abss.ac.in/casino-related-play-games-online/ | deep | 143.95 s | no | red |

Quick: 5 scans, p50 93.61 s, max 107.03 s, all under 2 minutes.
Deep: 2 scans, p50 143.95 s, max 174.66 s.

```
bash scripts/py scripts/perf_scan.py --mode quick <targets...> --out reports/perf_quick.json
bash scripts/py scripts/perf_scan.py --mode deep  <targets...> --out reports/perf_deep.json
```
