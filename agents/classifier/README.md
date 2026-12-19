# Kavach classifier (distilled spam model)

A small local model that learns spam/clean labels, so most pages can be screened without an LLM call.
Phase 2 adds normalisation for obfuscated text, Hindi and Telugu, grouped evaluation on real pages, and a cascade.

| Step | Module | What it does |
|---|---|---|
| 1. label | `label.py` | `llm_label(pages, llm)` asks the strong/fast model for `spam` or `clean` (schema `LabelVerdict`) |
| 2. features | `features.py` | NFKC, lower-case, zero-width removal; a folded view (leetspeak, Latin look-alikes) kept as a separate signal; script tag en / hi / te / mixed |
| 3. synthetic | `augment.py` | Template spam, clean notices and hard negatives in English, Hindi and Telugu. Training only (`"source": "synthetic"`). |
| 4. train | `train.py` | TF-IDF char_wb 2-5 + word 1-2 -> LogisticRegression (balanced, C by CV) -> calibrated (sigmoid). Saves `{"pipeline", "threshold", "metadata"}` to `data/models/kavach_clf.joblib` |
| 5. evaluate | `evaluate.py` | Site-grouped split on real pages, 50 spam + 50 clean test, threshold from out-of-fold validation (precision >= 0.90), bootstrap CIs, per-language, robustness, error review |
| 6. predict | `predict.py` | `SpamClassifier().predict(text)` -> `p_spam`, `label`, `lang`, `top_terms`; `None` when no model exists. `classify_with_cascade` sends only the uncertain band (0.15-0.85) to an LLM judge |

## Commands

```
bash scripts/py -m agents.classifier.augment --out data/classifier/synthetic_train.jsonl
bash scripts/py -m agents.classifier.train --data data/classifier/synthetic_train.jsonl
bash scripts/py -m agents.classifier.evaluate --synthetic-only   # pipeline check, labelled NOT the real test
bash scripts/py -m agents.classifier.evaluate                    # real pages (needs data/classifier/real_pages.jsonl)
bash scripts/py scripts/build_classifier_dataset.py --export <export.json>   # builds real pages (network, cloud host)
```

Outputs: `data/classifier/eval_report.json`, `data/classifier/error_review.csv` (false positives and negatives, with a
`reason` column to fill in), `docs/EVALUATION_CLASSIFIER.md`, and the metrics block in `docs/MODEL_CARD.md`.

## Data

- `seed_data.jsonl`: 60 synthetic rows (30 gambling spam in English, Indonesian and Hinglish, 30 notices). Unchanged.
- `data/classifier/synthetic_train.jsonl`: generated, training only.
- `data/classifier/real_pages.jsonl`: built from Kavach's evidence. Not yet built.

See `docs/DATA_CARD.md` and `docs/MODEL_CARD.md` for the sources, labelling rules, limitations, and the status of the
real evaluation.

**Planned, not done:** ONNX export with `skl2onnx` so the model can run in the browser or on a small server without
scikit-learn. `skl2onnx` is not installed and is not in `pyproject.toml`.
