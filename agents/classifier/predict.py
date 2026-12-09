"""Runtime use of the distilled classifier. Lazy: loads the joblib file on first use.

If no model has been trained yet, `predict_proba` returns None (callers must treat that as "no model",
not as clean).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agents.classifier.train import POSITIVE, default_model_path


class SpamClassifier:
    def __init__(self, path: Path | None = None):
        self._path = path
        self._model: Any = None

    @property
    def path(self) -> Path:
        return self._path or default_model_path()

    def load(self) -> bool:
        """True when a model is loaded. Looks for the file again on each call until one exists."""
        if self._model is not None:
            return True
        if not self.path.is_file():
            return False
        import joblib

        self._model = joblib.load(self.path)
        return True

    def predict_proba(self, text: str) -> float | None:
        """Probability that `text` is spam (0..1), or None when no model has been trained."""
        if not self.load():
            return None
        classes = list(self._model.classes_)
        probabilities = self._model.predict_proba([text])[0]
        return float(probabilities[classes.index(POSITIVE)])
