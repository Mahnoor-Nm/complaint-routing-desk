"""
FINAL evaluation on the 519 held-out complaints (dataset/evaluation_30.csv).

Run this ONCE, after all models are built. Nothing here changes any
model, dictionary, threshold or mapping: those were all chosen on the
development data (see build_router.py, build_ml.py).

Methods compared, for both label sets (18 original, 9 normalized):
  - Baseline: always the most frequent category in the development data
  - Keyword router v1 (hand-written lists, 18 labels; its predictions
    are mapped to the 9 normalized labels for the 9-category table)
  - Keyword router v2 (learned dictionaries; the app's engine)
  - ML second opinion (experimental; not the app's decision maker)

Two ways to score the routers:
  - "best guess": every complaint counts with the router's top category
  - "automatic only": complaints sent to review/tie/unassigned count as
    not routed (wrong), which is what the app does without a reviewer

Outputs: results/final_evaluation_output.txt, results/final_evaluation_summary.csv,
results/final_confusion_<method>_<labels>.csv, results/final_predictions.csv

Run:  python evaluate_final.py
"""

import os

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

import router_v1
from category_mapping import PRODUCT_MAP, add_normalized_column
from ml_model import MLSecondOpinion
from router import KeywordRouter


DATA_PATH = "dataset/cleaned_complaints.csv"
EVALUATION_PATH = "dataset/evaluation_30.csv"
RESULTS = "results"
TEXT = "Consumer complaint narrative"
ID = "Complaint ID"
NOT_ROUTED = "(not routed)"
LABELS = {"18": "Product", "9": "Normalized product"}

# Router v1 predicts original labels without a sub-product. For the
# 9-label table, the three split products go to their largest share
# in the development data (Consumer Loan: 6,041 vehicle vs 3,360 other).
V1_TO_NORMALIZED = dict(PRODUCT_MAP, **{
    "Consumer Loan": "Vehicle loan or lease",
    "Other financial service": "Money transfer, virtual currency, or money service",
    "Prepaid card": "Credit card or prepaid card",
})

lines = []


def log(text=""):
    print(text, flush=True)
    lines.append(text)


def scores(true, pred, labels):
    p, r, f, _ = precision_recall_fscore_support(true, pred, labels=labels,
                                                 average="macro", zero_division=0)
    return accuracy_score(true, pred), p, r, f


def main():
    os.makedirs(RESULTS, exist_ok=True)
    evaluation = pd.read_csv(EVALUATION_PATH)
    full = pd.read_csv(DATA_PATH, usecols=[ID, "Product", "Sub-product"])
    evaluation = evaluation.merge(full[[ID, "Sub-product"]], on=ID, how="left")
    evaluation = add_normalized_column(evaluation)

    dev = add_normalized_column(full[~full[ID].isin(evaluation[ID])])
    texts = evaluation[TEXT].tolist()

    log("=" * 78)
    log(f"FINAL EVALUATION - {len(evaluation)} held-out complaints")
    log("=" * 78)
    log("Normalized label counts in the held-out set:")
    log(evaluation["Normalized product"].value_counts().to_string())

    # Router v1 predictions (original labels).
    v1 = [router_v1.route_complaint(t) for t in texts]
    v1_guess = [r["category"] if r["status"] == "assigned"
                else (r["category"][0] if r["status"] == "review" else NOT_ROUTED) for r in v1]
    v1_auto = [r["category"] if r["status"] == "assigned" else NOT_ROUTED for r in v1]

    summary, predictions = [], {ID: evaluation[ID]}

    for scheme, column in LABELS.items():
        true = evaluation[column].tolist()
        labels = sorted(set(true))
        log("\n" + "#" * 78)
        log(f"# {scheme} {'ORIGINAL' if scheme == '18' else 'NORMALIZED'} CATEGORIES")
        log("#" * 78)

        router = KeywordRouter.load(f"models/router_{scheme}.json")
        ml = MLSecondOpinion.load(f"models/ml_{scheme}.joblib")
        v2 = [router.route(t) for t in texts]
        ml_out = [ml.predict(t) for t in texts]

        convert = (lambda x: x) if scheme == "18" else (
            lambda x: x if x == NOT_ROUTED else V1_TO_NORMALIZED[x])
        most_frequent = dev[column].value_counts().idxmax()

        methods = {
            f"Baseline (always '{most_frequent}')": [most_frequent] * len(true),
            "Keyword router v1 - best guess": [convert(x) for x in v1_guess],
            "Keyword router v1 - automatic only": [convert(x) for x in v1_auto],
            "Keyword router v2 - best guess": [r["best_guess"] for r in v2],
            "Keyword router v2 - automatic only": [
                r["category"] if r["status"] == "assigned" else NOT_ROUTED for r in v2],
            "ML second opinion (experimental)": [m["category"] for m in ml_out],
        }

        log(f"\n{'Method':<46}{'Accuracy':>9}{'Macro P':>9}{'Macro R':>9}{'Macro F1':>10}")
        for name, pred in methods.items():
            acc, p, r, f = scores(true, pred, labels)
            log(f"{name:<46}{acc * 100:>8.2f}%{p * 100:>8.2f}%{r * 100:>8.2f}%{f * 100:>9.2f}%")
            summary.append({"Labels": scheme, "Method": name,
                            "Accuracy": round(acc * 100, 2), "Macro precision": round(p * 100, 2),
                            "Macro recall": round(r * 100, 2), "Macro F1": round(f * 100, 2)})
            predictions[f"{scheme}: {name}"] = pred

        # Per-category F1.
        log("\nPer-category F1:")
        table = pd.DataFrame({"Support": pd.Series(true).value_counts()}).loc[labels]
        for name in ["Keyword router v1 - best guess", "Keyword router v2 - best guess",
                     "Keyword router v2 - automatic only", "ML second opinion (experimental)"]:
            table[name.replace("Keyword router ", "Router ").replace(" (experimental)", "")] = \
                np.round(f1_score(true, methods[name], labels=labels, average=None, zero_division=0), 2)
        log(table.to_string())

        # Confusion matrices.
        for key, name in [("router_v2", "Keyword router v2 - best guess"),
                          ("ml", "ML second opinion (experimental)")]:
            matrix = pd.DataFrame(confusion_matrix(true, methods[name], labels=labels),
                                  index=[f"true: {l}" for l in labels], columns=labels)
            matrix.to_csv(f"{RESULTS}/final_confusion_{key}_{scheme}.csv")
        log(f"Confusion matrices saved: {RESULTS}/final_confusion_*_{scheme}.csv")

        # Routing status, precision and coverage.
        status = pd.Series([r["status"] for r in v2]).value_counts()
        log("\nRouter v2 routing status: " + ", ".join(f"{k} {v}" for k, v in status.items()))
        auto = [(r["category"], t) for r, t in zip(v2, true) if r["status"] == "assigned"]
        if auto:
            precision = sum(c == t for c, t in auto) / len(auto)
            log(f"Router v2 automatic routing (review threshold {router.review_threshold:.2f}, "
                f"chosen on validation): precision {precision * 100:.2f}%, "
                f"coverage {len(auto) / len(true) * 100:.2f}%")

        log("For information only (NOT used to choose anything) - other thresholds:")
        log(f"  {'threshold':>9} {'router prec.':>13} {'router cov.':>12} {'ML prec.':>10} {'ML cov.':>9}")
        r_conf = np.array([r["confidence"] for r in v2])
        r_pred = np.array([r["best_guess"] for r in v2])
        m_conf = np.array([m["confidence"] for m in ml_out])
        m_pred = np.array([m["category"] for m in ml_out])
        y = np.array(true)
        for t in [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]:
            ra, ma = r_conf >= t, m_conf >= t
            rp = (r_pred[ra] == y[ra]).mean() * 100 if ra.any() else 0
            mp = (m_pred[ma] == y[ma]).mean() * 100 if ma.any() else 0
            log(f"  {t:>9.2f} {rp:>12.2f}% {ra.mean() * 100:>11.2f}% {mp:>9.2f}% {ma.mean() * 100:>8.2f}%")
        ml_auto = m_conf >= ml.threshold
        log(f"ML automatic routing (threshold {ml.threshold:.2f}, chosen on validation): "
            f"precision {(m_pred[ml_auto] == y[ml_auto]).mean() * 100:.2f}%, "
            f"coverage {ml_auto.mean() * 100:.2f}%")

        agree = (r_pred == m_pred).mean()
        both_right = ((r_pred == y) & (m_pred == y)).mean()
        log(f"Router v2 and ML agree on {agree * 100:.1f}% of complaints "
            f"(both correct on {both_right * 100:.1f}%).")

    pd.DataFrame(summary).to_csv(f"{RESULTS}/final_evaluation_summary.csv", index=False)
    pd.DataFrame(predictions).to_csv(f"{RESULTS}/final_predictions.csv", index=False)
    with open(f"{RESULTS}/final_evaluation_output.txt", "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    log(f"\nSaved: {RESULTS}/final_evaluation_output.txt and final_evaluation_summary.csv")


if __name__ == "__main__":
    main()
