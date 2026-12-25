"""
Evaluate the urgency detector separately (as the assignment asks), on
hand-written test sentences:
  set 1: dataset/urgency_test_cases.csv
  set 2: dataset/urgency_test_cases_2.csv
  set 3: dataset/urgency_test_cases_final.csv (the final set of version 2)
  fresh: dataset/urgency_test_cases_v3.csv (still to be written by the team)

Version 3 was improved after its author had seen sets 1, 2 and 3, so its results
on them show progress only. Only the fresh set can say how good version 3 is.

Compares version 3 with version 2 and with a simple baseline: the same phrases
and situations WITHOUT negation handling.

Run from the project folder:
    python evaluate_urgency.py
"""

import os

import pandas as pd

import urgency_v2
from urgency import PATTERNS, detect_urgency


CASE_SETS = [
    ("Set 1 (seen during development)", "dataset/urgency_test_cases.csv"),
    ("Set 2 (seen during development)", "dataset/urgency_test_cases_2.csv"),
    ("Set 3: a fair test for version 2 only. Version 3 was improved with its mistakes",
     "dataset/urgency_test_cases_final.csv"),
]
FRESH_SET = ("Fresh set: 30 cases written by the team without seeing version 3's output",
             "dataset/urgency_test_cases_v3.csv")


def detect_without_negation(text):
    text = text.lower()
    return "High" if any(pattern.search(text) for _, pattern in PATTERNS) else "Normal"


def scores(expected, predicted):
    tp = sum(e == "High" and p == "High" for e, p in zip(expected, predicted))
    fp = sum(e == "Normal" and p == "High" for e, p in zip(expected, predicted))
    fn = sum(e == "High" and p == "Normal" for e, p in zip(expected, predicted))
    correct = sum(e == p for e, p in zip(expected, predicted))
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    return correct / len(expected), precision, recall, f1


def report(title, path):
    cases = pd.read_csv(path)
    expected = cases["expected"].tolist()

    with_negation = [detect_urgency(text)[0] for text in cases["text"]]
    version_2 = [urgency_v2.detect_urgency(text)[0] for text in cases["text"]]
    without_negation = [detect_without_negation(text) for text in cases["text"]]

    print("=" * 72)
    print(title)
    print(f"URGENCY DETECTION ({len(cases)} hand-written cases, "
          f"{expected.count('High')} High / {expected.count('Normal')} Normal)")
    print("=" * 72)
    print(f"{'Method':<36}{'Accuracy':>9}{'Prec.':>9}{'Recall':>9}{'F1':>9}")
    for name, predicted in [
        ("Baseline: no negation handling", without_negation),
        ("Version 2", version_2),
        ("Version 3 (used by the app)", with_negation),
    ]:
        acc, p, r, f1 = scores(expected, predicted)
        print(f"{name:<36}{acc * 100:>8.1f}%{p * 100:>8.1f}%{r * 100:>8.1f}%{f1 * 100:>8.1f}%")

    print("\nCases version 3 gets wrong:")
    wrong = [
        (text, exp, pred)
        for text, exp, pred in zip(cases["text"], expected, with_negation)
        if exp != pred
    ]
    if not wrong:
        print("  (none)")
    for text, exp, pred in wrong:
        print(f"  expected {exp:<6} got {pred:<6} | {text}")
    print()


def main():
    for title, path in CASE_SETS:
        report(title, path)
    title, path = FRESH_SET
    if os.path.exists(path):
        report(title, path)
    else:
        print(f"Fresh set: still to be written ({path}).")


if __name__ == "__main__":
    main()
