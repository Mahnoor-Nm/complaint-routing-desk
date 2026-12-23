"""
Urgency detection: a phrase matcher with negation handling.

Moved out of app.py (unchanged logic, plus the small fixes noted
below) so it can be tested on its own and imported by the app.
"""

import re


URGENCY_PHRASES = [
    "urgent",
    "immediately",
    "as soon as possible",
    "asap",
    "identity theft",
    "fraud",
    "stolen identity",
    "stolen",              # added: "my card was stolen" was not flagged
    "unauthorized transaction",
    "unauthorized transactions",
    "account hacked",
    "court date",
    "eviction",
    "foreclosure",
    "account suspended",
    "funds stolen",
    "money stolen",
]

NEGATION_WORDS = {
    "not", "no", "never", "isn't", "wasn't",
    "aren't", "without", "unlikely"
}

# How many words before a phrase are checked for a negation word.
NEGATION_WINDOW = 8

# A negation only applies inside its own clause. Sentence punctuation,
# commas and "but" start a new clause.
CLAUSE_BREAK = r"[.!?;,]|\bbut\b"


def detect_urgency(complaint):
    """Return ("High" or "Normal", list of matched urgency phrases)."""

    if not isinstance(complaint, str):
        return "Normal", []

    text = complaint.lower()
    matched_phrases = []

    for phrase in URGENCY_PHRASES:
        pattern = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"

        for match in re.finditer(pattern, text):
            preceding_text = text[:match.start()]
            preceding_text = re.split(CLAUSE_BREAK, preceding_text)[-1]

            preceding_words = re.findall(r"\b[\w']+\b", preceding_text)

            if any(
                word in NEGATION_WORDS
                for word in preceding_words[-NEGATION_WINDOW:]
            ):
                continue

            if phrase not in matched_phrases:
                matched_phrases.append(phrase)

    if matched_phrases:
        return "High", matched_phrases

    return "Normal", []
