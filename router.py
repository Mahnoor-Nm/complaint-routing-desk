"""
Weighted keyword router, version 2 (used by the app).

Each category has an explicit dictionary of keywords and two-word
phrases with weights, stored in models/router_9.json (current CFPB
categories) or models/router_18.json (original 18 labels). The
dictionaries are learned from training complaints only by
build_router.py, using our own counting code (no ML package).

Routing a complaint:
  1. Leave out e-mail addresses, then extract its words and two-word phrases (text_processing.py).
  2. Each category's score = sum of the weights of its dictionary
     terms found in the complaint (each term counted once).
  3. Scores become a confidence with a softmax (temperature chosen on
     validation data).
  4. Decision:
       empty       - no text
       unassigned  - too little evidence (top score below a minimum,
                     or confidence below min_confidence: scores almost even)
       tie         - two categories share the top score
       review      - confidence below the review threshold
       assigned    - otherwise
The "decisive keywords" are the highest-weight terms that matched the
winning category.

Version 1 (hand-written keyword lists) is kept in router_v1.py.
"""

import json
import math
import os

from text_processing import extract_terms, without_contacts


MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
DEFAULT_MODEL = os.path.join(MODEL_DIR, "router_9.json")


class KeywordRouter:
    def __init__(self, model):
        self.categories = model["categories"]
        self.dictionaries = model["dictionaries"]   # category -> {term: weight}
        self.temperature = model["temperature"]
        self.min_score = model["min_score"]
        self.min_confidence = model.get("min_confidence", 0.0)
        self.review_threshold = model["review_threshold"]
        self.info = model.get("info", {})

        # Inverted index: term -> [(category, weight), ...] for fast lookup.
        self.index = {}
        for category, terms in self.dictionaries.items():
            for term, weight in terms.items():
                self.index.setdefault(term, []).append((category, weight))

    @classmethod
    def load(cls, path=DEFAULT_MODEL):
        with open(path, encoding="utf-8") as file:
            return cls(json.load(file))

    def score(self, text):
        """Return ({category: score}, {category: [(term, weight), ...]})."""
        scores = {category: 0.0 for category in self.categories}
        matches = {category: [] for category in self.categories}
        for term in extract_terms(without_contacts(text)):
            for category, weight in self.index.get(term, ()):
                scores[category] += weight
                matches[category].append((term, weight))
        for category in matches:
            matches[category].sort(key=lambda item: -item[1])
        return scores, matches

    def confidences(self, scores):
        """Softmax of scores / temperature -> values that sum to 1."""
        top = max(scores.values())
        exps = {c: math.exp((s - top) / self.temperature) for c, s in scores.items()}
        total = sum(exps.values())
        return {c: value / total for c, value in exps.items()}

    def decide(self, scores, confidence):
        ranked = sorted(scores.items(), key=lambda item: -item[1])
        (best, best_score), (_, second_score) = ranked[0], ranked[1]
        if best_score < self.min_score:
            return "unassigned", None
        if self.confidences(scores)[best] < self.min_confidence:
            return "unassigned", None   # evidence spread almost evenly
        if best_score == second_score:
            tied = [c for c, s in ranked if s == best_score]
            return "tie", tied
        if confidence[best] < self.review_threshold:
            return "review", best
        return "assigned", best

    def route(self, text):
        if not isinstance(text, str) or not text.strip():
            return {
                "complaint": text, "status": "empty", "category": None,
                "confidence": 0.0, "scores": {}, "confidences": {},
                "matched_keywords": {}, "top_alternatives": [],
            }

        scores, matches = self.score(text)
        confidence = self.confidences(scores)
        status, category = self.decide(scores, confidence)
        best = max(confidence, key=confidence.get)
        alternatives = sorted(confidence.items(), key=lambda item: -item[1])[:3]

        return {
            "complaint": text,
            "status": status,
            "category": category,
            "best_guess": best,
            "confidence": confidence[best],
            "scores": {c: round(s, 3) for c, s in scores.items()},
            "confidences": confidence,
            "matched_keywords": {
                c: [term for term, _ in terms] for c, terms in matches.items()
            },
            "matched_terms": matches,
            "top_alternatives": alternatives,
        }


_default_router = None


def get_router():
    global _default_router
    if _default_router is None:
        _default_router = KeywordRouter.load()
    return _default_router


def route_complaint(complaint):
    """Route one complaint with the default (9-category) router."""
    return get_router().route(complaint)
