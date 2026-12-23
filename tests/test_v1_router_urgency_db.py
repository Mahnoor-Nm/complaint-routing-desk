"""
Automated tests for the keyword router, urgency detector and SQLite
persistence. Run from the project folder:

    python -m pytest -v
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

from category_keywords import CATEGORY_KEYWORDS  # noqa: E402
from database import initialize_database, load_history, save_complaint  # noqa: E402
from router_v1 import choose_category, route_complaint  # noqa: E402  (version 1 router)
from urgency import detect_urgency  # noqa: E402


# ---------------- Keyword router: normal inputs ----------------

def test_clear_winner_is_assigned():
    result = route_complaint("My student loan payment is incorrect")
    assert result["status"] == "assigned"
    assert result["category"] == "Student loan"


def test_decisive_keywords_are_reported():
    result = route_complaint("The debt collector keeps calling about an alleged debt.")
    assert result["status"] == "assigned"
    assert result["category"] == "Debt collection"
    assert "debt collector" in result["matched_keywords"]["Debt collection"]
    assert "alleged debt" in result["matched_keywords"]["Debt collection"]


def test_case_and_punctuation_do_not_matter():
    result = route_complaint("HELP!!! My STUDENT LOAN payment, again, is wrong.")
    assert result["category"] == "Student loan"


def test_keyword_counted_once_and_longest_phrase_wins():
    # "credit card payment" (5) should absorb the shorter "credit card" (1).
    result = route_complaint("I missed a credit card payment")
    assert result["scores"]["Credit card"] == 5
    assert result["matched_keywords"]["Credit card"] == ["credit card payment"]

    # Repeating a keyword must not add its weight twice.
    result = route_complaint("student loan, student loan, student loan")
    assert result["scores"]["Student loan"] == 1


# ---------------- Keyword router: edge cases ----------------

def test_tie_is_detected():
    status, categories = choose_category({"Student loan": 10, "Mortgage": 10, "Debt collection": 0})
    assert status == "tie"
    assert set(categories) == {"Student loan", "Mortgage"}


def test_close_scores_go_to_review():
    status, categories = choose_category({"Mortgage": 5, "Student loan": 4})
    assert status == "review"
    assert categories == ["Mortgage"]


def test_unfamiliar_words_go_to_unassigned_queue():
    result = route_complaint("Zxqv blorf the weather is beautiful today")
    assert result["status"] == "unassigned"
    assert result["category"] is None


def test_empty_whitespace_and_none_input_do_not_crash():
    for value in ["", "     ", None, 12345]:
        result = route_complaint(value)
        assert result["status"] == "empty"
        assert result["category"] is None


def test_router_categories_match_dataset_labels():
    evaluation = pd.read_csv(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "dataset", "evaluation_30.csv"),
        usecols=["Product"],
    )
    assert set(CATEGORY_KEYWORDS) == set(evaluation["Product"].unique())


# ---------------- Urgency detector ----------------

def test_card_stolen_is_urgent():
    level, phrases = detect_urgency("My card was stolen yesterday.")
    assert level == "High"
    assert "stolen" in phrases


def test_card_not_stolen_is_not_urgent():
    level, phrases = detect_urgency("My card was not stolen, I just lost it at home.")
    assert level == "Normal"
    assert phrases == []


def test_negation_does_not_cross_clauses():
    level, phrases = detect_urgency("It was not my fault, but my card was stolen.")
    assert level == "High"
    assert "stolen" in phrases


def test_urgency_empty_input():
    assert detect_urgency("") == ("Normal", [])
    assert detect_urgency(None) == ("Normal", [])


# ---------------- Persistence (SQLite) ----------------

def test_saved_complaint_survives_reopening_database(tmp_path):
    db_path = str(tmp_path / "test_complaints.db")
    initialize_database(db_path)

    text = "My mortgage payment was misapplied and my card was stolen."
    result = route_complaint(text)
    urgency, matches = detect_urgency(text)
    save_complaint(text, result, urgency, matches, path=db_path)

    # Simulate a restart: a fresh connection to the same file.
    history = load_history(db_path)
    assert len(history) == 1
    row = history.iloc[0]
    assert row["complaint"] == text
    assert row["status"] == result["status"]
    assert row["urgency"] == "High"


def test_tie_categories_are_stored_as_text(tmp_path):
    db_path = str(tmp_path / "test_complaints.db")
    initialize_database(db_path)
    fake_result = {
        "status": "tie",
        "category": ["Mortgage", "Student loan"],
        "scores": {"Mortgage": 5, "Student loan": 5},
        "matched_keywords": {},
    }
    save_complaint("test", fake_result, "Normal", [], path=db_path)
    assert load_history(db_path).iloc[0]["category"] == "Mortgage | Student loan"
