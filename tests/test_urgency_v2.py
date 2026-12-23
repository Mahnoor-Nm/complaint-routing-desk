"""Tests for version 2 of the urgency detector (more phrases, filler words, cancelled phrases)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from urgency import detect_urgency, find_phrases  # noqa: E402


@pytest.mark.parametrize("text, phrase", [
    ("They are repossessing my car tomorrow.", "repossessing"),
    ("My wages are being garnished.", "garnished"),
    ("Someone cleaned out my checking account.", "cleaned out my"),
    ("I got a summons this morning.", "summons"),
])
def test_new_phrases_are_urgent(text, phrase):
    level, matches = detect_urgency(text)
    assert level == "High"
    assert phrase in matches


def test_filler_words_inside_a_phrase():
    assert detect_urgency("My account was hacked.") == ("High", ["account hacked"])
    assert detect_urgency("My account has been suspended.") == ("High", ["account suspended"])
    assert detect_urgency("My account manager hacked the price.")[0] == "Normal"


def test_new_negation_words():
    assert detect_urgency("There is nothing urgent here.")[0] == "Normal"
    assert detect_urgency("My card hasn\u2019t been stolen.")[0] == "Normal"   # curly apostrophe


def test_joining_word_ends_a_negation():
    assert detect_urgency("I am not at fault because my card was stolen.")[0] == "High"


def test_named_office_and_resolved_problem_do_not_count():
    assert detect_urgency("The fraud department was polite.")[0] == "Normal"
    assert detect_urgency("The foreclosure was cancelled last year.")[0] == "Normal"
    assert detect_urgency("The fraud department ignored my stolen card.") == ("High", ["stolen"])


def test_find_phrases_gives_positions_and_cancelled_ones():
    text = "My card was not stolen, but my wallet was stolen."
    found = find_phrases(text)
    assert [text[start:end] for _, start, end, _ in found] == ["stolen", "stolen"]
    assert [counts for _, _, _, counts in found] == [False, True]


def test_empty_input():
    assert detect_urgency("") == ("Normal", [])
    assert detect_urgency(None) == ("Normal", [])
