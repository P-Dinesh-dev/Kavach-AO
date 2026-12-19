# Classifier evaluation (real)

> **REAL PAGES, grouped by site, held out**

Generated 2026-12-19T17:58:05+00:00 (sklearn 1.9.1, seed 42).

## Test set

| Item | Value |
|---|---|
| Real pages in file | 361 ({'spam': 192, 'clean': 169}) |
| Test pages | 100 (spam 50, clean 50) |
| Test sites | 13 |
| Test languages | {'en': 100} |
| Target 50 spam + 50 clean met | yes |
| Dev pages (validation + training) | 261 from 29 sites |
| Synthetic training rows (never scored) | 1020 |
| Site overlap dev/test | 0 |

## Threshold

Threshold **0.1961**, chosen on out-of-fold validation predictions to keep precision >= 0.9 with the highest recall. Target met on validation: True.

## Test metrics

| Metric | Value | 95% bootstrap CI |
|---|---|---|
| Precision (spam) | 0.940 | [0.865, 1.000] |
| Recall (spam) | 0.940 | [0.863, 1.000] |
| F1 | 0.940 | |
| Accuracy | 0.940 | |
| ROC-AUC | 0.980 | |
| PR-AUC | 0.985 | |

Confusion matrix (rows = truth, columns = predicted):

| | predicted spam | predicted clean |
|---|---|---|
| **truth spam** | 47 (TP) | 3 (FN) |
| **truth clean** | 3 (FP) | 47 (TN) |

## Targets

| Target | Met |
|---|---|
| Precision >= 0.90 | yes |
| Recall >= 0.85 | yes |
| 50 spam and 50 clean real test pages | yes |

## Per language (test)

| Language | n | spam | clean | precision | recall | F1 |
|---|---|---|---|---|---|---|
| en | 100 | 50 | 50 | 0.940 | 0.940 | 0.940 |
| hi | 0 | | | | | |
| te | 0 | | | | | |
| mixed | 0 | | | | | |

## Adversarial robustness (test spam, same threshold)

Recall on unperturbed test spam: 0.940.

| Perturbation | Recall | Change vs. unperturbed |
|---|---|---|
| leetspeak | 0.940 | 0.000 |
| zero_width | 0.940 | 0.000 |
| homoglyph | 0.940 | 0.000 |
| separator_not_designed_against | 0.940 | 0.000 |

`leetspeak`, `zero_width` and `homoglyph` are the substitutions the feature folding was written for, so
they test that folding, not generalisation. `separator_not_designed_against` was not planned for and shows
a real gap.

## Error review

False positives: 3. False negatives: 3. Each one is listed in the review CSV with a `reason` column for the reviewer to fill in.
