"""
Experiment (development data only): compare keyword-router variants on
the VALIDATION split. The 519 held-out complaints are not loaded.

Run from the project folder:  python experiments/router_variants.py
"""

import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

import build_router as br  # noqa: E402
from text_processing import extract_terms  # noqa: E402


def learn(counts, docs, size, min_count, cap):
    dictionaries = br.learn_dictionaries(counts, docs, size, min_count)
    if cap:
        dictionaries = {c: {t: min(w, cap) for t, w in d.items()} for c, d in dictionaries.items()}
    return dictionaries


def main():
    start = time.time()
    df = pd.read_csv(br.DATA_PATH, usecols=[br.ID, "Product", "Sub-product", br.TEXT])
    split = pd.read_csv(br.SPLIT_PATH)
    df = br.add_normalized_column(df.merge(split, on=br.ID).dropna(subset=[br.TEXT]))
    train, val = df[df.split == "train"], df[df.split == "validation"]

    counts, docs = br.count_terms(train[br.TEXT].tolist(),
                                  {s: train[c].tolist() for s, c in br.SCHEMES.items()})
    val_terms = [extract_terms(t) for t in val[br.TEXT]]
    per_product = val["Product"].value_counts()
    weights = [1.0 / per_product[p] for p in val["Product"]]
    print(f"prepared in {time.time() - start:.0f}s", flush=True)

    for scheme, column in br.SCHEMES.items():
        true = val[column].tolist()
        labels = sorted(set(true))
        for size in [1500, 2500]:
            for min_count in [20, 50]:
                for cap in [None, 3.0]:
                    dictionaries = learn(counts[scheme], docs[scheme], size, min_count, cap)
                    index = {}
                    for c, d in dictionaries.items():
                        for t, w in d.items():
                            index.setdefault(t, []).append((c, w))
                    preds = []
                    for terms in val_terms:
                        scores = dict.fromkeys(labels, 0.0)
                        for t in terms:
                            for c, w in index.get(t, ()):
                                scores[c] += w
                        preds.append(max(scores, key=scores.get))
                    f1 = br.macro_f1(true, preds, labels, weights)
                    print(f"{scheme:>3} cats | size {size:>5} | min {min_count:>3} | cap {cap} "
                          f"| macro-F1 {f1 * 100:.2f}%", flush=True)


if __name__ == "__main__":
    main()
