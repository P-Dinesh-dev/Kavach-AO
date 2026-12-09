# Kavach classifier (distilled spam model)

A small local model that learns the LLM teacher's spam/clean labels, so most pages can be screened without a model call.

| Step | Module | What it does |
|---|---|---|
| 1. label | `label.py` | `llm_label(pages, llm)` asks the strong/fast model for `spam` or `clean` (schema `LabelVerdict`) |
| 2. train | `train.py` | TF-IDF (char 3-5 grams + word 1-2 grams) + LogisticRegression, stratified split, prints precision/recall, saves `data/models/kavach_clf.joblib` |
| 3. predict | `predict.py` | `SpamClassifier().predict_proba(text)` returns P(spam), or `None` when no model has been trained |

Run training: `python -m agents.classifier.train` (add `--data labelled.jsonl` for extra rows in the same `{"text", "label"}` format).

`seed_data.jsonl` is **synthetic**: 30 gambling-spam snippets (English, Indonesian, Hinglish) and 30 ordinary government and college notices, written for offline training. It contains no real sites.

**Planned, not done:** ONNX export with `skl2onnx` so the model can run in the browser or on a small server without scikit-learn. `skl2onnx` is not installed and is not in `pyproject.toml`.
