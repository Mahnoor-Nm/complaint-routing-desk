"""
Train the EXPERIMENTAL ML "second opinion" (TF-IDF + linear classifier).

This model is NOT the assessed routing method. The app shows it next
to the keyword router as a labelled second opinion only.

Uses the same development data and the same 80/20 train/validation
split as build_router.py (dataset/dev_split.csv, so run that first).
The 519 held-out complaints are never used.

  1. Try a few configurations on train, compare on validation
     (macro-F1, validation weighted so each original category counts
     equally, like the held-out test set).
  2. Choose the auto-routing confidence threshold on validation.
  3. Refit the chosen configuration on all development data and save
     models/ml_9.joblib and models/ml_18.joblib.

Run:  python build_ml.py      (several minutes)
"""

import os
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.metrics import f1_score
from sklearn.naive_bayes import ComplementNB

from category_mapping import add_normalized_column


DATA_PATH = "dataset/cleaned_complaints.csv"
SPLIT_PATH = "dataset/dev_split.csv"
MODEL_DIR = "models"
REPORT_PATH = "results/ml_validation.txt"

TEXT = "Consumer complaint narrative"
ID = "Complaint ID"
SCHEMES = {"9": "Normalized product", "18": "Product"}
THRESHOLDS = [0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90]
TARGET_PRECISION = 0.85

CONFIGS = {
    "sgd_logloss_a1e-5": lambda: SGDClassifier(
        loss="log_loss", alpha=1e-5, max_iter=20, tol=1e-3, early_stopping=True,
        validation_fraction=0.1, n_iter_no_change=3, random_state=42,
        n_jobs=-1, class_weight="balanced"),
    "sgd_logloss_a3e-6": lambda: SGDClassifier(
        loss="log_loss", alpha=3e-6, max_iter=20, tol=1e-3, early_stopping=True,
        validation_fraction=0.1, n_iter_no_change=3, random_state=42,
        n_jobs=-1, class_weight="balanced"),
    "sgd_logloss_a3e-5": lambda: SGDClassifier(
        loss="log_loss", alpha=3e-5, max_iter=20, tol=1e-3, early_stopping=True,
        validation_fraction=0.1, n_iter_no_change=3, random_state=42,
        n_jobs=-1, class_weight="balanced"),
    "complement_nb": lambda: ComplementNB(alpha=0.3),
}

report_lines = []


def log(line=""):
    print(line, flush=True)
    report_lines.append(line)


def make_vectorizer():
    return TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=200000,
                           sublinear_tf=True, strip_accents="unicode")


def choose_threshold(probabilities, predictions, true, weights):
    confidence = probabilities.max(axis=1)
    correct = predictions == true
    rows = []
    log(f"    {'threshold':>9} {'bal. precision':>15} {'bal. coverage':>14}")
    for t in THRESHOLDS:
        accepted = confidence >= t
        precision = (weights * (accepted & correct)).sum() / max((weights * accepted).sum(), 1e-12)
        coverage = (weights * accepted).sum() / weights.sum()
        rows.append((t, precision, coverage))
        log(f"    {t:>9.2f} {precision * 100:>14.2f}% {coverage * 100:>13.2f}%")
    ok = [r for r in rows if r[1] >= TARGET_PRECISION]
    return max(ok, key=lambda r: r[2]) if ok else max(rows, key=lambda r: r[1])


def main():
    start = time.time()
    os.makedirs(MODEL_DIR, exist_ok=True)

    df = pd.read_csv(DATA_PATH, usecols=[ID, "Product", "Sub-product", TEXT])
    split = pd.read_csv(SPLIT_PATH)
    df = df.merge(split, on=ID, how="inner")   # held-out complaints are not in the split file
    df = add_normalized_column(df.dropna(subset=[TEXT]))
    train = df[df["split"] == "train"]
    val = df[df["split"] == "validation"]
    log(f"Training: {len(train):,}  Validation: {len(val):,}")

    per_product = val["Product"].value_counts()
    weights = np.array([1.0 / per_product[p] for p in val["Product"]])

    vectorizer = make_vectorizer()
    X_train = vectorizer.fit_transform(train[TEXT])
    X_val = vectorizer.transform(val[TEXT])
    log(f"TF-IDF features: {X_train.shape[1]:,} ({time.time() - start:.0f}s)")

    for scheme, column in SCHEMES.items():
        log("\n" + "=" * 70)
        log(f"{scheme}-CATEGORY ML MODEL ({column})")
        log("=" * 70)
        y_train, y_val = train[column].to_numpy(), val[column].to_numpy()

        best = None
        for name, build in CONFIGS.items():
            model = build().fit(X_train, y_train)
            predictions = model.predict(X_val)
            f1 = f1_score(y_val, predictions, average="macro", sample_weight=weights)
            log(f"    {name:<20} validation macro-F1 {f1 * 100:.2f}%")
            if best is None or f1 > best[0]:
                best = (f1, name, model)
        f1, name, model = best
        log(f"  chosen: {name} (macro-F1 {f1 * 100:.2f}%)")

        threshold, precision, coverage = choose_threshold(
            model.predict_proba(X_val), model.predict(X_val), y_val, weights)
        log(f"  chosen threshold {threshold:.2f} "
            f"(validation precision {precision * 100:.2f}%, coverage {coverage * 100:.2f}%)")

        # Refit on all development data with the chosen configuration.
        final_vectorizer = make_vectorizer()
        X_all = final_vectorizer.fit_transform(df[TEXT])
        final_model = CONFIGS[name]().fit(X_all, df[column].to_numpy())
        path = os.path.join(MODEL_DIR, f"ml_{scheme}.joblib")
        joblib.dump({
            "vectorizer": final_vectorizer,
            "model": final_model,
            "threshold": threshold,
            "config": name,
            "label_column": column,
            "validation_macro_f1": round(f1, 4),
            "trained_on": f"{len(df):,} development complaints (519 held-out excluded)",
        }, path, compress=3)
        log(f"  saved: {path} ({os.path.getsize(path) / 1e6:.1f} MB, {time.time() - start:.0f}s)")

    with open(REPORT_PATH, "w", encoding="utf-8") as file:
        file.write("\n".join(report_lines) + "\n")


if __name__ == "__main__":
    main()
