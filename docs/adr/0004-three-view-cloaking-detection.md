# ADR 0004: Detect cloaking by comparing three views

Status: accepted.

## Context

Cloaking means the server returns different content depending on who asks. The attacker wants Googlebot to index spam and the
owner to see a clean page. Typical rules: Googlebot's user agent gets spam; a phone arriving from a Google result gets a
JavaScript redirect; a desktop visitor gets the normal page. A single fetch sees only one of these.

## Decision

Fetch each URL as three profiles (`tools/http.py`, `PROFILES`): `desktop`, `googlebot`, and `mobile_google` (an Android
user agent with a `Referer` from Google). Chameleon (`agents/chameleon/agent.py`) then:

1. compares visible text, outbound domains and hidden blocks (`tools/diff.py`), and builds a sentence-level diff
   (`tools/textdiff.py`, `data.diffs`) with spam terms highlighted;
2. opens each view in a live headed Chromium on one of three desktops, takes screenshots and records JavaScript redirect
   hops (`tools/browser.py`);
3. scores each view with the classifier (`finding.data["classifier"]`);
4. asks a made-up path once to avoid soft-404 false alarms (`tools/soft404.py`);
5. lets an AI judge read a compact summary, with rule fallback and sanity check.

The dashboard shows the three screenshots side by side ("Three truths") and the changed sentences (`ThreeTruths.tsx`, `DiffView.tsx`).

## Alternatives considered

| Option | Why not |
|---|---|
| One desktop fetch plus a spam word list | Misses everything that only Googlebot or a phone sees. That is the whole problem |
| Render all views in a browser only | Slow and fragile. HTTP views run first and are cheap; the browser adds screenshots and late redirects |
| Fetch from Google's own network | Not possible. We cannot be Google. See consequences |

## Consequences

- A site that blocks fake Googlebots may answer 403. Kavach falls back to the phone view and records the caveat
  (`tests/chameleon/test_chameleon.py::test_waf_blocked_googlebot_with_no_spam_is_clean_with_caveat`).
- A cloaking rule keyed on Google's real IP ranges cannot be seen from our address. Multi-region comparison exists
  (`agents/multiregion`) but is not in the scan graph.
- Every page-level finding can show evidence a person understands: three screenshots and a diff.
- 25 cloaking hosts were found live in 10 days.
