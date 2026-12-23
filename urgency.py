"""
Urgency detection: a phrase matcher with negation handling.

Version 2 (23 December 2026): more phrases, small filler words allowed
inside a phrase ("account was hacked"), more negation words, and two
rules for phrases that are named but not a current problem
("fraud department", "foreclosure was cancelled").
"""

import re


URGENCY_PHRASES = [
    # The writer says it is urgent
    "urgent",
    "urgently",
    "immediately",
    "as soon as possible",
    "asap",
    # Theft, fraud and hacked accounts
    "identity theft",
    "fraud",
    "stolen identity",
    "stolen",
    "stole my",
    "scammed",
    "scammer",
    "unauthorized transaction",
    "unauthorized transactions",
    "unauthorized charge",
    "unauthorized charges",
    "unauthorized withdrawal",
    "unauthorized withdrawals",
    "account hacked",
    "cleaned out my",
    "emptied my",
    "drained my",
    "funds stolen",
    "money stolen",
    # Losing a home or a car
    "eviction",
    "evicted",
    "evict",
    "foreclosure",
    "foreclose",
    "goes to auction",
    "sheriff",
    "repossess",
    "repossessed",
    "repossessing",
    "lose my home",
    "lose our home",
    "lose my house",
    "lose our house",
    "lose my car",
    # Court and wages
    "court date",
    "summons",
    "being sued",
    "garnish",
    "garnished",
    "garnishing",
    # No access to money
    "account suspended",
    "account frozen",
    "froze my account",
    "locked out of my account",
]

NEGATION_WORDS = {
    "not", "no", "never", "isn't", "wasn't",
    "aren't", "without", "unlikely",
    "nothing", "nobody", "none", "weren't", "hasn't", "haven't",
}

# How many words before a phrase are checked for a negation word.
NEGATION_WINDOW = 8

# A negation only applies inside its own clause. Sentence punctuation,
# commas and joining words such as "but" start a new clause.
CLAUSE_BREAK = r"[.!?;,]|\b(?:but|however|although|though|because)\b"

# Up to two of these may stand between the words of a phrase, so
# "account hacked" also finds "account was hacked" and "account has been hacked".
FILLER_WORDS = ("was", "were", "is", "are", "has", "have", "been", "being", "got", "just")

# "fraud department" names an office or a service, not a fraud.
NOT_AN_INCIDENT = r"\s+(?:department|departments|dept|team|unit|division|alert|alerts|prevention|protection)\b"

# "foreclosure was cancelled": the problem is over.
RESOLVED = r"\s+(?:\w+\s+){0,3}(?:cancelled|canceled|dismissed|resolved)\b"


def phrase_pattern(phrase):
    """Regular expression for one phrase, with filler words allowed inside it."""
    gap = r"\s+(?:(?:" + "|".join(FILLER_WORDS) + r")\s+){0,2}"
    return r"(?<!\w)" + gap.join(re.escape(word) for word in phrase.split()) + r"(?!\w)"


def is_cancelled(text, start, end):
    """True if the phrase at text[start:end] is negated, resolved or only a name."""
    clause = re.split(CLAUSE_BREAK, text[:start])[-1]
    words_before = re.findall(r"\b[\w']+\b", clause)[-NEGATION_WINDOW:]
    if any(word in NEGATION_WORDS for word in words_before):
        return True
    return bool(re.match(NOT_AN_INCIDENT, text[end:]) or re.match(RESOLVED, text[end:]))


def find_phrases(complaint):
    """Every urgency phrase in the text: [(phrase, start, end, counts)].

    `counts` is False when the phrase is cancelled (see is_cancelled).
    """
    if not isinstance(complaint, str):
        return []
    text = complaint.lower().replace("\u2019", "'")   # same length, so positions still fit
    return [
        (phrase, match.start(), match.end(), not is_cancelled(text, match.start(), match.end()))
        for phrase in URGENCY_PHRASES
        for match in re.finditer(phrase_pattern(phrase), text)
    ]


def detect_urgency(complaint):
    """Return ("High" or "Normal", list of matched urgency phrases)."""
    matched_phrases = []
    for phrase, _, _, counts in find_phrases(complaint):
        if counts and phrase not in matched_phrases:
            matched_phrases.append(phrase)
    return ("High", matched_phrases) if matched_phrases else ("Normal", [])
