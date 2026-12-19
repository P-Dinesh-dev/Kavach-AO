# ADR 0006: A distilled classifier in front of the LLM judge (cascade)

Status: accepted.

## Context

Judging every page text with a hosted model is slow, uses free-tier quota, and is hard to measure. The requirement asks for
measured precision (at least 90%) and recall (at least 85%) on 50 compromised and 50 clean pages, in English, Hindi and
Telugu. A small trained model can be tested exactly, runs offline, and gives a number with a confidence interval.

## Decision

Train a small text classifier (`agents/classifier/`): TF-IDF over characters (2 to 5) and words (1 to 2), logistic regression
with balanced classes, sigmoid calibration. Text is normalised first (leetspeak, zero-width characters, homoglyphs) and tagged
by script (en / hi / te / mixed). Use it as a **cascade** (`agents/classifier/predict.py`, `classify_with_cascade`): a score of
0.85 or more is spam, 0.15 or less is clean, and the middle goes to an LLM judge if one is supplied. A judge failure is
"unknown", never clean.

The model scores every view (desktop, Googlebot, phone) in every Chameleon scan and stores `p_spam`, label, language and
top n-grams in `finding.data["classifier"]`. It is advisory: it does not change the verdict.

Evaluation (`agents/classifier/evaluate.py`): 361 real pages (192 spam, 169 clean) from 42 sites; test set of 100 held-out
pages (50 / 50) from 13 sites, split **by site** so no site is in both train and test; threshold chosen on out-of-fold validation.

## Alternatives considered

| Option | Why not |
|---|---|
| LLM judge only | Not reproducible, uses quota, no confidence interval to report |
| Term-list rules only | Cannot be measured as a model and misses spam with new words. We keep the rule layer as a second line (`tools/scoring.py`) |
| A large fine-tuned transformer | No GPU; a local model was ruled out (ADR 0003); the small model already meets both targets |
| Random split of pages | Leaks a site's boilerplate into the test set and inflates scores. Split by site instead |

## Consequences

- Precision 0.922 (95% CI 0.833-0.982), recall 0.940 (CI 0.863-1.000), ROC-AUC 0.979, PR-AUC 0.984. Both targets met on the
  sample; the precision interval lower bound is under 0.90 (`docs/EVALUATION_CLASSIFIER.md`).
- Recall is unchanged (0.94) under leetspeak, zero-width and homoglyph perturbations. A separator trick was not designed
  against and is a known gap.
- All 100 real test pages are English. Hindi and Telugu are trained on synthetic text only (`docs/MODEL_CARD.md`, `docs/DATA_CARD.md`).
- 7 errors (4 false positives, 3 false negatives) are each reviewed with a reason in `data/classifier/error_review.csv`.
- The page text and model file are git-ignored (third-party text). A fresh clone reads the report and rebuilds the data with
  `scripts/build_classifier_dataset.py` to re-run it.
