"""
EXPERIMENTAL ML second opinion (TF-IDF + linear classifier).

Not the assessed routing method: the app's decision always comes from
the keyword router (router.py). This model only provides a comparison
prediction so a reviewer can spot disagreements.

The model is trained once by build_ml.py and loaded from
models/ml_9.joblib; it is never retrained inside the app.
"""

import os

import joblib

from text_processing import without_contacts


MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "ml_9.joblib")


class MLSecondOpinion:
    def __init__(self, bundle):
        self.vectorizer = bundle["vectorizer"]
        self.model = bundle["model"]
        self.threshold = bundle["threshold"]
        self.info = {k: v for k, v in bundle.items() if k not in ("vectorizer", "model")}

    @classmethod
    def load(cls, path=MODEL_PATH):
        return cls(joblib.load(path))

    def predict(self, text):
        if not isinstance(text, str) or not text.strip():
            return None
        probabilities = self.model.predict_proba(self.vectorizer.transform([without_contacts(text)]))[0]
        ranked = sorted(zip(self.model.classes_, probabilities), key=lambda item: -item[1])
        category, confidence = ranked[0]
        return {
            "category": str(category),
            "confidence": float(confidence),
            "confident": bool(confidence >= self.threshold),
            "top_alternatives": [(str(c), float(p)) for c, p in ranked[:3]],
        }
