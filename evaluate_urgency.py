"""
Evaluate the urgency detector separately (as the assignment asks),
on two sets of 30 hand-written test sentences:
  set 1: dataset/urgency_test_cases.csv
  set 2: dataset/urgency_test_cases_2.csv (saved before it was scored)

Compares the real detector (with negation handling) against a
simple baseline: the same phrase list WITHOUT negation handling.

Run from the project folder:
    python evaluate_urgency.py
"""

import re

import pandas as pd

from urgency import URGENCY_PHRASES, detect_urgency


CASE_SETS = [
    ("Set 1: 30 cases written on 17 December, after the detector",
     "dataset/urgency_test_cases.csv"),
    ("Set 2: 30 fresh cases written on 23 December, before any further change",
     "dataset/urgency_test_cases_2.csv"),
]


def detect_without_negation(text):
    text = text.lower()
    for phrase in URGENCY_PHRASES:
        if re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text):
            return "High"
    return "Normal"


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
    without_negation = [detect_without_negation(text) for text in cases["text"]]

    print("=" * 72)
    print(title)
    print(f"URGENCY DETECTION ({len(cases)} hand-written cases, "
          f"{expected.count('High')} High / {expected.count('Normal')} Normal)")
    print("=" * 72)
    print(f"{'Method':<36}{'Accuracy':>9}{'Prec.':>9}{'Recall':>9}{'F1':>9}")
    for name, predicted in [
        ("Baseline: phrases, no negation", without_negation),
        ("Detector with negation handling", with_negation),
    ]:
        acc, p, r, f1 = scores(expected, predicted)
        print(f"{name:<36}{acc * 100:>8.1f}%{p * 100:>8.1f}%{r * 100:>8.1f}%{f1 * 100:>8.1f}%")

    print("\nCases the detector gets wrong:")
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


if __name__ == "__main__":
    main()
