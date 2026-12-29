"""
Tests for the version 2 keyword router (learned dictionaries), the
category mapping and the review-queue database functions.

    python -m pytest -v
"""

import math
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from category_mapping import NORMALIZED_CATEGORIES, add_normalized_column, normalize_product  # noqa: E402
from database import (initialize_database, load_history, load_review_queue,  # noqa: E402
                      resolve_review, save_complaint)
from router import KeywordRouter  # noqa: E402
from text_processing import extract_terms, tokenize  # noqa: E402

ROUTER_PATH = os.path.join(ROOT, "models", "router_9.json")


@pytest.fixture(scope="module")
def router():
    return KeywordRouter.load(ROUTER_PATH)


# ---------------- Text processing ----------------

def test_tokenize_removes_masks_numbers_and_stopwords():
    tokens = tokenize("On XX/XX/2017 I paid {$250.00} to the XXXX bank!")
    assert tokens == ["paid", "bank"]


def test_extract_terms_includes_two_word_phrases():
    terms = extract_terms("My credit report is wrong")
    assert {"credit", "report", "credit report", "wrong"} <= terms


# ---------------- Router v2 ----------------

def test_router_has_the_nine_normalized_categories(router):
    assert sorted(router.categories) == sorted(NORMALIZED_CATEGORIES)


def test_clear_complaints_are_routed_correctly(router):
    cases = {
        "My student loan servicer Navient lost my income driven repayment application.": "Student loan",
        "The debt collector keeps calling about a debt I do not owe and will not validate it.": "Debt collection",
        "My mortgage servicer misapplied my escrow payment and started foreclosure.": "Mortgage",
        "Equifax refuses to remove an inaccurate late payment from my credit report.":
            "Credit reporting, credit repair services, or other personal consumer reports",
    }
    for text, expected in cases.items():
        assert router.route(text)["best_guess"] == expected, text


def test_decisive_keywords_sorted_by_weight(router):
    result = router.route("My student loan servicer lost my payment.")
    terms = result["matched_terms"]["Student loan"]
    assert terms, "expected matched keywords"
    weights = [w for _, w in terms]
    assert weights == sorted(weights, reverse=True)


def test_confidences_sum_to_one(router):
    result = router.route("My credit card company charged me a late fee.")
    assert math.isclose(sum(result["confidences"].values()), 1.0, rel_tol=1e-9)
    assert 0 <= result["confidence"] <= 1


def test_empty_and_invalid_input(router):
    for value in ["", "   ", None, 42]:
        result = router.route(value)
        assert result["status"] == "empty"
        assert result["category"] is None


def test_unknown_words_are_unassigned(router):
    result = router.route("zxqv blorf wuggle snarp")
    assert result["status"] == "unassigned"
    assert result["category"] is None


def test_tie_detection(router):
    scores = {c: 0.0 for c in router.categories}
    scores["Mortgage"] = scores["Student loan"] = 10.0
    status, categories = router.decide(scores, router.confidences(scores))
    assert status == "tie"
    assert set(categories) == {"Mortgage", "Student loan"}


def test_low_confidence_goes_to_review(router):
    scores = {c: 0.0 for c in router.categories}
    scores["Mortgage"], scores["Student loan"] = 10.0, 9.5
    status, category = router.decide(scores, router.confidences(scores))
    assert status == "review"
    assert category == "Mortgage"


# ---------------- Category mapping ----------------

def test_every_original_label_maps_and_original_is_kept():
    df = pd.DataFrame({
        "Product": ["Credit card", "Prepaid card", "Prepaid card", "Consumer Loan",
                    "Consumer Loan", "Other financial service", "Other financial service",
                    "Virtual currency", "Bank account or service"],
        "Sub-product": ["", "Payroll card", "Mobile wallet", "Vehicle lease",
                        "Installment loan", "Credit repair", "Money order", None, "Savings account"],
    })
    out = add_normalized_column(df)
    assert out["Product"].tolist() == df["Product"].tolist()          # original untouched
    assert out["Normalized product"].tolist() == [
        "Credit card or prepaid card", "Credit card or prepaid card",
        "Money transfer, virtual currency, or money service", "Vehicle loan or lease",
        "Payday loan, title loan, or personal loan",
        "Credit reporting, credit repair services, or other personal consumer reports",
        "Money transfer, virtual currency, or money service",
        "Money transfer, virtual currency, or money service", "Checking or savings account",
    ]
    assert set(out["Normalized product"]) <= set(NORMALIZED_CATEGORIES)


def test_unknown_product_raises():
    with pytest.raises(ValueError):
        normalize_product("Not a real product")


# ---------------- Database: review queue and upgrade ----------------

def test_review_queue_and_decision(tmp_path, router):
    db = str(tmp_path / "t.db")
    initialize_database(db)
    unclear = router.route("zxqv blorf wuggle snarp")             # unassigned -> pending
    clear = router.route("My student loan servicer lost my income driven repayment form.")
    save_complaint("zxqv blorf wuggle snarp", unclear, "Normal", [], path=db)
    save_complaint("student loan text", clear, "Normal", [], path=db)

    queue = load_review_queue(db)
    assert len(queue) == (1 if clear["status"] == "assigned" else 2)
    item_id = int(queue.sort_values("id").iloc[0]["id"])
    assert resolve_review(item_id, "Mortgage", path=db) == "corrected"

    history = load_history(db).set_index("id")
    assert history.loc[item_id, "final_category"] == "Mortgage"
    assert history.loc[item_id, "review_status"] == "corrected"
    assert item_id not in load_review_queue(db)["id"].tolist()


def test_old_database_is_upgraded_without_losing_rows(tmp_path):
    db = str(tmp_path / "old.db")
    with sqlite3.connect(db) as connection:
        connection.execute("""CREATE TABLE complaints (id INTEGER PRIMARY KEY AUTOINCREMENT,
            complaint TEXT NOT NULL, status TEXT, category TEXT, urgency TEXT,
            urgency_matches TEXT, scores TEXT, matched_keywords TEXT, created_at TEXT)""")
        connection.execute("INSERT INTO complaints (complaint, status) VALUES ('old row', 'review')")
    initialize_database(db)
    history = load_history(db)
    assert history["complaint"].tolist() == ["old row"]
    assert "final_category" in history.columns


# ---------------- E-mail addresses (29 December 2026) ----------------

@pytest.mark.parametrize("extra", [
    " Email me at test@example.com", " Please contact me at john.smith@paypal.com",
    " My email address is a@coinbase.com", " You can reach us by email at x@y.co.uk", " a@b.com",
])
def test_an_email_address_does_not_change_the_result(router, extra):
    from privacy import mask
    plain = router.route("My debit card was stolen.")
    for text in ("My debit card was stolen." + extra, mask("My debit card was stolen." + extra)):
        result = router.route(text)
        assert (result["status"], result["category"]) == (plain["status"], plain["category"])
        assert result["scores"] == plain["scores"]


def test_email_as_a_subject_still_counts(router):
    result = router.route("Coinbase.com sent an email that my account is locked.")
    words = result["matched_keywords"]["Money transfer, virtual currency, or money service"]
    assert "email" in words and "coinbase com" in words
