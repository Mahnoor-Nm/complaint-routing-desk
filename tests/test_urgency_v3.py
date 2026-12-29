"""Tests for version 3 of the urgency detector: situations and narrower negation."""

import pytest

from urgency import detect_urgency, find_phrases


@pytest.mark.parametrize("text, name", [
    ("Someone withdrew 50,000 from my account.", "someone is taking money"),
    ("They took money from the account without my knowledge.", "money taken without permission"),
    ("I see unauthorized purchases on my card.", "unauthorized activity"),
    ("I did not make these transactions.", "transactions the writer did not make"),
    ("A hacker gained access to my bank account.", "account takeover"),
    ("Somebody took out loans in my name.", "identity misuse"),
    ("My SIM was swapped last night.", "stolen phone, card or SIM"),
    ("The lender will take my car.", "losing a vehicle"),
    ("I was served with papers.", "court or legal action"),
    ("I cannot access my salary.", "no access to needed money"),
])
def test_other_wordings_are_urgent(text, name):
    level, found = detect_urgency(text)
    assert level == "High" and name in found


@pytest.mark.parametrize("text", [
    "My card was not stolen.", "My card was not actually stolen.", "My card has not yet been stolen.",
    "My card didn't get stolen.", "No credit card was stolen.", "Nobody has gained access to my account.",
    "There was no unauthorized purchase.", "I don't think it is fraud.",
])
def test_negated_events_are_not_urgent(text):
    assert detect_urgency(text) == ("Normal", [])


@pytest.mark.parametrize("text", [
    "The bank did not refund my stolen money.", "They will not stop the foreclosure.",
    "The bank has not replaced my stolen card.", "I am not only a victim of fraud.",
])
def test_not_that_belongs_to_another_action(text):
    assert detect_urgency(text)[0] == "High"


@pytest.mark.parametrize("text", [
    "I read about unauthorized transactions in the news.", "What happens if my card is stolen?",
    "I want to sell my house.", "Please explain how I can prevent fraud.", "I made these purchases.",
])
def test_topics_and_ordinary_events_are_not_urgent(text):
    assert detect_urgency(text)[0] == "Normal"


def test_positions_fit_the_original_text():
    text = "\u0130stanbul branch: my card was stolen."   # this letter gets longer in lower case
    name, start, end, counts = find_phrases(text)[0]
    assert (text[start:end], counts) == ("stolen", True)


def test_long_text_is_fast():
    import time
    started = time.perf_counter()
    detect_urgency("someone took - my, money -- from (the) bank's $$$ account ' - " * 300)
    assert time.perf_counter() - started < 5


@pytest.mark.parametrize("text", [
    "A customer's identity documents are being used without permission.",
    "I just lost my credit card.",
    "My mother's account was accessed from another country.",
    "He says he will publish my photos unless I pay him.",
    "My transfer is stuck.",
    "Someone else is receiving their OTPs.",
    "A legal claim has a deadline approaching.",
    "I received an unauthorised transaction alert.",
])
def test_situations_added_on_29_december(text):
    assert detect_urgency(text)[0] == "High"


@pytest.mark.parametrize("text", [
    "I did not lose my card.", "Her card was not stolen.", "My account is not locked.",
    "The deadline is not close.", "I was not blackmailed.", "Nobody knows my PIN.",
    "The bank lost my application form.", "I want to change my password.",
    "Please set up a fraud alert.",
])
def test_ordinary_and_negated_forms_of_them_stay_normal(text):
    assert detect_urgency(text)[0] == "Normal"
