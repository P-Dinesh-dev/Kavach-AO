"""Runtime use of the distilled classifier. Lazy: loads the joblib file on first use.

If no model has been trained yet, `predict_proba` and `predict` return None. Callers must treat that as
"no model", not as clean.

    clf = SpamClassifier()
    clf.predict(text)  # {"p_spam", "label", "lang", "top_terms": [(ngram, weight), ...]} or None

`classify_with_cascade` puts the classifier in front of an LLM judge: confident answers stay local, and only
the uncertain middle band is sent to the judge.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal

from agents.classifier.features import detect_script, model_texts
from agents.classifier.train import DEFAULT_THRESHOLD, POSITIVE, default_model_path

HIGH_CONFIDENCE = 0.85  # p_spam at or above this: spam, no judge call
LOW_CONFIDENCE = 0.15  # p_spam at or below this: clean, no judge call

Cascade = Literal["classifier", "llm", "undecided", "no_model", "llm_error"]
Judge = Callable[[str], Awaitable[str]]


def _unwrap(loaded: Any) -> tuple[Any, dict[str, Any]]:
    """(pipeline, metadata) from a dict artifact, or a bare pipeline from an older file."""
    if isinstance(loaded, dict) and "pipeline" in loaded:
        return loaded["pipeline"], dict(loaded.get("metadata") or {})
    return loaded, {}


def _artifact_threshold(loaded: Any) -> float:
    if isinstance(loaded, dict) and "threshold" in loaded:
        return float(loaded["threshold"])
    return DEFAULT_THRESHOLD


def _mean_coefficients(pipeline: Any) -> Any:
    """Linear weights for the spam class, averaged over the calibrated fold models."""
    import numpy as np

    calibrated = pipeline.named_steps["clf"].calibrated_classifiers_
    coefs = [np.asarray(c.estimator.coef_[0]) for c in calibrated]
    return np.mean(coefs, axis=0)


def top_terms_for(pipeline: Any, text: str, k: int = 5) -> list[tuple[str, float]]:
    """Top-k n-grams that push `text` towards spam: feature value x averaged spam weight, positives only.

    Explanations come from the linear part of the model, so they show what the classifier actually used.
    They are not a causal account."""
    import numpy as np

    weights = _mean_coefficients(pipeline)
    x = pipeline.named_steps["features"].transform(model_texts([text]))
    contributions = np.asarray(x.multiply(weights).toarray()[0])
    names = list(pipeline.named_steps["features"].get_feature_names_out())
    order = np.argsort(-contributions)
    out: list[tuple[str, float]] = []
    for index in order[: max(k * 4, k)]:
        value = float(contributions[index])
        if value <= 0:
            break
        name = names[index].split("__", 1)[-1]
        out.append((name, round(value, 4)))
        if len(out) == k:
            break
    return out


class SpamClassifier:
    def __init__(self, path: Path | None = None):
        self._path = path
        self._model: Any = None
        self._pipeline: Any = None
        self._threshold: float = DEFAULT_THRESHOLD
        self._metadata: dict[str, Any] = {}

    @property
    def path(self) -> Path:
        return self._path or default_model_path()

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def metadata(self) -> dict[str, Any]:
        return dict(self._metadata)

    def load(self) -> bool:
        """True when a model is loaded. Looks for the file again on each call until one exists."""
        if self._model is not None:
            return True
        if not self.path.is_file():
            return False
        import joblib

        loaded = joblib.load(self.path)
        self._model = loaded
        self._pipeline, self._metadata = _unwrap(loaded)
        self._threshold = _artifact_threshold(loaded)
        return True

    def predict_proba(self, text: str) -> float | None:
        """Probability that `text` is spam (0..1), or None when no model has been trained."""
        if not self.load():
            return None
        classes = list(self._pipeline.classes_)
        probabilities = self._pipeline.predict_proba([text])[0]
        return float(probabilities[classes.index(POSITIVE)])

    def predict(self, text: str, k: int = 5) -> dict[str, Any] | None:
        """Label, probability, detected language and explanation for one text. None when there is no model."""
        p_spam = self.predict_proba(text)
        if p_spam is None:
            return None
        return {
            "p_spam": round(p_spam, 4),
            "label": POSITIVE if p_spam >= self._threshold else "clean",
            "lang": detect_script(text),
            "top_terms": top_terms_for(self._pipeline, text, k=k),
        }


_DEFAULT: SpamClassifier | None = None


def _default_classifier() -> SpamClassifier:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = SpamClassifier()
    return _DEFAULT


async def classify_with_cascade(
    text: str,
    llm_judge: Judge | None = None,
    *,
    classifier: SpamClassifier | None = None,
    hi: float = HIGH_CONFIDENCE,
    lo: float = LOW_CONFIDENCE,
) -> dict[str, Any]:
    """Local classifier first; the LLM judge only for p_spam between `lo` and `hi`.

    `llm_judge(text)` is async and returns "spam" or "clean". Returns
    {"label": "spam" | "clean" | "unknown", "p_spam", "stage", "lang"}.
    `stage` says which step decided: "classifier", "llm", "undecided" (no judge and an uncertain score),
    "no_model", or "llm_error" (the judge raised, so the result is "unknown", never clean).
    """
    clf = classifier or _default_classifier()
    result = clf.predict(text)
    lang = detect_script(text)
    if result is None:
        if llm_judge is None:
            return {"label": "unknown", "p_spam": None, "stage": "no_model", "lang": lang}
        return await _judge(text, llm_judge, None, lang)

    p_spam = float(result["p_spam"])
    if p_spam >= hi:
        return {"label": "spam", "p_spam": p_spam, "stage": "classifier", "lang": lang}
    if p_spam <= lo:
        return {"label": "clean", "p_spam": p_spam, "stage": "classifier", "lang": lang}
    if llm_judge is None:
        return {"label": "unknown", "p_spam": p_spam, "stage": "undecided", "lang": lang}
    return await _judge(text, llm_judge, p_spam, lang)


async def _judge(text: str, llm_judge: Judge, p_spam: float | None, lang: str) -> dict[str, Any]:
    try:
        verdict = await llm_judge(text)
    except Exception:  # the judge is an external call; any failure must leave the page undecided, not clean
        return {"label": "unknown", "p_spam": p_spam, "stage": "llm_error", "lang": lang}
    label = verdict if verdict in (POSITIVE, "clean") else "unknown"
    return {
        "label": label,
        "p_spam": p_spam,
        "stage": "llm" if label != "unknown" else "llm_error",
        "lang": lang,
    }
