"""
Finds complaints that seem to describe the same problem.

Each text becomes a list of words with weights (rare words weigh more, the usual
TF-IDF idea, in our own code). Two texts are compared with the cosine of their
weights: 1 means the same words, 0 means no shared words. A person always
decides whether it really is a duplicate.
"""

import math
from collections import Counter

from text_processing import tokenize


THRESHOLD = 0.5
MIN_WORDS = 4   # very short texts look alike by accident


def similar_pairs(texts, threshold=THRESHOLD, only=None):
    """{id: text} -> [(id, other id, similarity)], most similar first.
    With `only`, just the pairs that contain that id."""
    words = {key: set(tokenize(text)) for key, text in texts.items()}
    words = {key: found for key, found in words.items() if len(found) >= MIN_WORDS}
    counts = Counter(word for found in words.values() for word in found)
    weight = {word: math.log((1 + len(words)) / (1 + count)) + 1 for word, count in counts.items()}
    length = {key: math.sqrt(sum(weight[w] ** 2 for w in found)) for key, found in words.items()}

    holders = {}
    for key, found in words.items():
        for word in found:
            holders.setdefault(word, []).append(key)
    pairs = []
    for key in ([only] if only is not None else words):
        shared = Counter()
        for word in words.get(key, ()):
            for other in holders[word]:
                if other != key and (only is not None or other < key):
                    shared[other] += weight[word] ** 2
        for other, dot in shared.items():
            score = dot / (length[key] * length[other])
            if score >= threshold:
                pairs.append((key, other, score))
    return sorted(pairs, key=lambda pair: -pair[2])
