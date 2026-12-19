# Classifier evaluation (synthetic_only)

> **SYNTHETIC ONLY - NOT THE REAL TEST. Numbers measure the pipeline, not the classifier's accuracy on real pages.**

Generated 2026-12-19T05:14:46+00:00 (sklearn 1.9.1, seed 42).

## Test set

| Item | Value |
|---|---|
| Real pages in file | 0 ({}) |
| Test pages | 334 (spam 148, clean 186) |
| Test sites | 16 |
| Test languages | {'en': 113, 'hi': 132, 'te': 89} |
| Target 50 spam + 50 clean met | n/a |
| Dev pages (validation + training) | 686 from 35 sites |
| Synthetic training rows (never scored) | 0 |
| Site overlap dev/test | 0 |

## Threshold

Threshold **0.8741**, chosen on out-of-fold validation predictions to keep precision >= 0.9 with the highest recall. Target met on validation: True.

## Test metrics

| Metric | Value | 95% bootstrap CI |
|---|---|---|
| Precision (spam) | 1.000 | [1.000, 1.000] |
| Recall (spam) | 1.000 | [1.000, 1.000] |
| F1 | 1.000 | |
| Accuracy | 1.000 | |
| ROC-AUC | 1.000 | |
| PR-AUC | 1.000 | |

Confusion matrix (rows = truth, columns = predicted):

| | predicted spam | predicted clean |
|---|---|---|
| **truth spam** | 148 (TP) | 0 (FN) |
| **truth clean** | 0 (FP) | 186 (TN) |

## Targets

| Target | Met |
|---|---|
| Precision >= 0.90 | n/a |
| Recall >= 0.85 | n/a |
| 50 spam and 50 clean real test pages | n/a |

## Per language (test)

| Language | n | spam | clean | precision | recall | F1 |
|---|---|---|---|---|---|---|
| en | 113 | 33 | 80 | 1.000 | 1.000 | 1.000 |
| hi | 132 | 55 | 77 | 1.000 | 1.000 | 1.000 |
| te | 89 | 60 | 29 | 1.000 | 1.000 | 1.000 |
| mixed | 0 | | | | | |

## Adversarial robustness (test spam, same threshold)

Recall on unperturbed test spam: 1.000.

| Perturbation | Recall | Change vs. unperturbed |
|---|---|---|
| leetspeak | 1.000 | 0.000 |
| zero_width | 1.000 | 0.000 |
| homoglyph | 1.000 | 0.000 |
| separator_not_designed_against | 0.946 | -0.054 |

`leetspeak`, `zero_width` and `homoglyph` are the substitutions the feature folding was written for, so
they test that folding, not generalisation. `separator_not_designed_against` was not planned for and shows
a real gap.

## Error review

False positives: 0. False negatives: 0. Each one is listed in the review CSV with a `reason` column for the reviewer to fill in.
