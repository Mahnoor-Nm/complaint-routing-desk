"""
Learn the keyword router's dictionaries and thresholds (version 2).

Uses ONLY development data: the cleaned complaints minus the 519
held-out evaluation complaints. The development data is split 80/20
into training and validation:
  - training:   count how often each term appears in each category
  - validation: choose dictionary size, minimum count, softmax
                temperature and the review threshold
After choosing, the dictionaries are re-counted on all development
data with the chosen settings and saved to models/router_9.json and
models/router_18.json.

Keyword weight (our own formula, smoothed log-odds):
    weight(term, c) = log( P(term appears | c) / P(term appears | not c) )
with add-one smoothing on document counts. Only terms with a positive
weight are kept, the strongest K per category.

Validation scores are weighted so every ORIGINAL category counts
equally, because the held-out test set is built the same way (30 per
category). Without this, thresholds tuned on the natural (very
unbalanced) data look far better than they are on the test set.

Run:  python build_router.py      (a few minutes)
"""

import json
import math
import os
import time
from collections import Counter, defaultdict

import pandas as pd

from category_mapping import add_normalized_column
from router import KeywordRouter
from text_processing import extract_terms


DATA_PATH = "dataset/cleaned_complaints.csv"
EVALUATION_PATH = "dataset/evaluation_30.csv"
SPLIT_PATH = "dataset/dev_split.csv"
MODEL_DIR = "models"
REPORT_PATH = "results/router_validation.txt"

TEXT = "Consumer complaint narrative"
ID = "Complaint ID"
SCHEMES = {"9": "Normalized product", "18": "Product"}

DICTIONARY_SIZES = [1000, 1500, 2500, 4000]   # 200 and 500 were clearly worse in the first run
MIN_COUNTS = [10, 20]                         # 50 was worse (experiments/router_variants.py)
TEMPERATURES = [1, 2, 3, 4, 6, 8, 12]
REVIEW_THRESHOLDS = [0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90]
TARGET_PRECISION = 0.85
MIN_SCORE = 1.0          # below this the evidence is too weak -> unassigned
MIN_CONFIDENCE = 0.20    # design choice: below this the scores are nearly even
                         # (1/9 = 0.11 would be a perfectly even split) -> unassigned

report_lines = []


def log(line=""):
    print(line, flush=True)
    report_lines.append(line)


def load_development_data():
    df = pd.read_csv(DATA_PATH, usecols=[ID, "Product", "Sub-product", TEXT])
    held_out = set(pd.read_csv(EVALUATION_PATH, usecols=[ID])[ID])
    df = df[~df[ID].isin(held_out)].copy()
    df = df.dropna(subset=[TEXT])
    df = add_normalized_column(df)

    # 80/20 split, stratified by original product, fixed seed.
    validation = (
        df.groupby("Product", group_keys=False)
        .apply(lambda g: g.sample(frac=0.2, random_state=42))
    )
    df["split"] = "train"
    df.loc[validation.index, "split"] = "validation"
    df[[ID, "split"]].to_csv(SPLIT_PATH, index=False)
    return df


def count_terms(texts, labels_by_scheme):
    """Document frequency of each term per category, for every scheme."""
    counts = {s: defaultdict(Counter) for s in SCHEMES}
    docs = {s: Counter() for s in SCHEMES}
    for i, text in enumerate(texts):
        terms = extract_terms(text)
        for scheme in SCHEMES:
            label = labels_by_scheme[scheme][i]
            counts[scheme][label].update(terms)
            docs[scheme][label] += 1
    return counts, docs


def learn_dictionaries(counts, docs, size, min_count):
    categories = sorted(docs)
    total_docs = sum(docs.values())
    totals = Counter()
    for category in categories:
        totals.update(counts[category])

    dictionaries = {}
    for category in categories:
        n_c = docs[category]
        n_o = total_docs - n_c
        weights = {}
        for term, df_c in counts[category].items():
            if df_c < min_count:
                continue
            df_o = totals[term] - df_c
            weight = math.log(((df_c + 1) / (n_c + 2)) / ((df_o + 1) / (n_o + 2)))
            if weight > 0:
                weights[term] = weight
        best = sorted(weights.items(), key=lambda item: -item[1])[:size]
        dictionaries[category] = {term: round(w, 4) for term, w in best}
    return dictionaries


def make_model(dictionaries, temperature=4.0, review=0.5, info=None):
    return {
        "categories": sorted(dictionaries),
        "dictionaries": dictionaries,
        "temperature": temperature,
        "min_score": MIN_SCORE,
        "min_confidence": MIN_CONFIDENCE,
        "review_threshold": review,
        "info": info or {},
    }


def macro_f1(true, pred, labels, weights):
    f1s = []
    for label in labels:
        tp = sum(w for t, p, w in zip(true, pred, weights) if t == label and p == label)
        fp = sum(w for t, p, w in zip(true, pred, weights) if t != label and p == label)
        fn = sum(w for t, p, w in zip(true, pred, weights) if t == label and p != label)
        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn) if tp + fn else 0
        f1s.append(2 * precision * recall / (precision + recall) if precision + recall else 0)
    return sum(f1s) / len(f1s)


def evaluate_settings(router, val_texts, true, weights, labels):
    """Best-guess macro-F1 on validation (balanced by original category)."""
    preds, all_scores = [], []
    for text in val_texts:
        scores, _ = router.score(text)
        all_scores.append(scores)
        preds.append(max(scores, key=scores.get))
    return macro_f1(true, preds, labels, weights), all_scores, preds


def choose_temperature(router, all_scores, true, weights):
    best = None
    for t in TEMPERATURES:
        router.temperature = t
        loss = 0.0
        for scores, label, w in zip(all_scores, true, weights):
            p = router.confidences(scores)[label]
            loss -= w * math.log(max(p, 1e-12))
        loss /= sum(weights)
        log(f"    temperature {t:>4}: balanced log-loss {loss:.4f}")
        if best is None or loss < best[1]:
            best = (t, loss)
    return best[0]


def choose_review_threshold(router, all_scores, true, weights):
    log(f"    {'threshold':>9} {'bal. precision':>15} {'bal. coverage':>14}")
    rows = []
    total = sum(weights)
    for threshold in REVIEW_THRESHOLDS:
        router.review_threshold = threshold
        assigned_w = correct_w = 0.0
        for scores, label, w in zip(all_scores, true, weights):
            status, category = router.decide(scores, router.confidences(scores))
            if status == "assigned":
                assigned_w += w
                correct_w += w * (category == label)
        precision = correct_w / assigned_w if assigned_w else 0
        coverage = assigned_w / total
        rows.append((threshold, precision, coverage))
        log(f"    {threshold:>9.2f} {precision * 100:>14.2f}% {coverage * 100:>13.2f}%")
    ok = [r for r in rows if r[1] >= TARGET_PRECISION]
    choice = max(ok, key=lambda r: r[2]) if ok else max(rows, key=lambda r: r[1])
    return choice[0], choice[1], choice[2]


def main():
    start = time.time()
    os.makedirs(MODEL_DIR, exist_ok=True)
    os.makedirs("results", exist_ok=True)

    df = load_development_data()
    train = df[df["split"] == "train"]
    val = df[df["split"] == "validation"]
    log(f"Development complaints (519 held-out removed): {len(df):,}")
    log(f"  training:   {len(train):,}")
    log(f"  validation: {len(val):,}")

    log("\nCounting terms in training data...")
    train_counts, train_docs = count_terms(
        train[TEXT].tolist(), {s: train[c].tolist() for s, c in SCHEMES.items()}
    )
    log("Counting terms in validation data (for the final re-count)...")
    val_counts, val_docs = count_terms(
        val[TEXT].tolist(), {s: val[c].tolist() for s, c in SCHEMES.items()}
    )
    log(f"  done in {time.time() - start:.0f}s")

    # Balanced weights: each ORIGINAL category has equal total weight.
    per_product = val["Product"].value_counts()
    weights = [1.0 / per_product[p] for p in val["Product"]]
    val_texts = val[TEXT].tolist()

    for scheme, column in SCHEMES.items():
        log("\n" + "=" * 70)
        log(f"{scheme}-CATEGORY ROUTER ({column})")
        log("=" * 70)
        true = val[column].tolist()
        labels = sorted(set(true))

        log("Dictionary size / minimum count -> validation macro-F1 (best guess):")
        best = None
        for size in DICTIONARY_SIZES:
            for min_count in MIN_COUNTS:
                dictionaries = learn_dictionaries(
                    train_counts[scheme], train_docs[scheme], size, min_count
                )
                router = KeywordRouter(make_model(dictionaries))
                f1, all_scores, _ = evaluate_settings(router, val_texts, true, weights, labels)
                log(f"    size {size:>5}, min count {min_count:>3}: macro-F1 {f1 * 100:.2f}%")
                if best is None or f1 > best[0]:
                    best = (f1, size, min_count, router, all_scores)

        f1, size, min_count, router, all_scores = best
        log(f"  chosen: size {size}, min count {min_count} (macro-F1 {f1 * 100:.2f}%)")

        log("Softmax temperature (lowest balanced log-loss):")
        temperature = choose_temperature(router, all_scores, true, weights)
        router.temperature = temperature
        log(f"  chosen temperature: {temperature}")

        log(f"Review threshold (highest coverage with >= {TARGET_PRECISION:.0%} balanced precision):")
        review, precision, coverage = choose_review_threshold(router, all_scores, true, weights)
        log(f"  chosen review threshold: {review:.2f} "
            f"(validation precision {precision * 100:.2f}%, coverage {coverage * 100:.2f}%)")

        # Re-count on ALL development data with the chosen settings.
        all_counts = defaultdict(Counter)
        all_docs = Counter()
        for part_counts, part_docs in [(train_counts[scheme], train_docs[scheme]),
                                       (val_counts[scheme], val_docs[scheme])]:
            for category, counter in part_counts.items():
                all_counts[category].update(counter)
            all_docs.update(part_docs)
        dictionaries = learn_dictionaries(all_counts, all_docs, size, min_count)

        model = make_model(dictionaries, temperature, review, info={
            "label_column": column,
            "dictionary_size": size,
            "min_count": min_count,
            "trained_on": f"{len(df):,} development complaints (519 held-out excluded)",
            "validation_macro_f1_best_guess": round(f1, 4),
            "validation_balanced_precision": round(precision, 4),
            "validation_balanced_coverage": round(coverage, 4),
            "built": time.strftime("%Y-%m-%d %H:%M"),
        })
        path = os.path.join(MODEL_DIR, f"router_{scheme}.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump(model, file, indent=1)
        log(f"  saved: {path}")

    with open(REPORT_PATH, "w", encoding="utf-8") as file:
        file.write("\n".join(report_lines) + "\n")
    log(f"\nValidation report saved to {REPORT_PATH} ({time.time() - start:.0f}s total)")


if __name__ == "__main__":
    main()
