"""
Hides sensitive details in complaint text: card, account, ID and phone numbers,
e-mail addresses, and values written after words such as CVV, PIN or password.

The app masks a complaint before it is saved, so these details never reach the
database, Zendesk or a report. Complaints saved earlier are masked when shown.
It finds common formats only, so staff should still not type real card details.
"""

import re


DOT = "\u2022"

# 9 to 19 digits, also in groups ("4111 1111 1111 1111", "+92 300 1234567",
# "42101-1234567-1"). Dates such as 2024-12-25 are left alone.
NUMBER = re.compile(r"(?<![\w$.,/])(?!\d{4}-\d{2}-\d{2})\+?\(?\d(?:[ ()-]{0,2}\d){8,18}(?![\w/]|[.,]\d)")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")
SECRET = re.compile(
    r"\b(?P<name>cvv2?|cvc2?|cvn|security code|pin(?: code| number)?|otp|one[- ]time (?:code|password)|"
    r"password|passcode)(?P<gap>\s*(?:is|was|:|=|-)\s*|\s+(?=\d))(?P<value>[^\s,;]*[^\s,;.!?])", re.IGNORECASE)
# "my password was stolen" gives no password away.
ORDINARY = {"was", "is", "not", "stolen", "changed", "hacked", "wrong", "incorrect", "reset", "leaked", "shared",
            "compromised", "blocked", "never", "being", "also", "the", "a", "an", "no", "expired", "used", "on",
            "in", "rejected", "declined", "invalid", "still", "now", "correct", "asked", "sent", "given", "taken",
            "exposed", "known", "locked", "required", "requested", "too", "very", "my", "guessed", "protected"}


def _number(match):
    text = match.group()
    digits = sum(c.isdigit() for c in text)
    seen, out = 0, []
    for c in text:
        if c.isdigit():
            seen += 1
            out.append(c if seen > digits - 4 else DOT)   # keep the last four, as on receipts
        else:
            out.append(c)
    return "".join(out)


def _email(match):
    name, _, domain = match.group().partition("@")
    return name[0] + DOT * 3 + "@" + domain


def _secret(match):
    if match["value"].lower().strip("'\"") in ORDINARY:
        return match.group()
    return match["name"] + match["gap"] + DOT * 4


def mask(text):
    """The text with sensitive details hidden. Anything that is not text is returned as it is."""
    if not isinstance(text, str):
        return text
    text = SECRET.sub(_secret, text)
    text = EMAIL.sub(_email, text)
    text = IBAN.sub(lambda m: m.group()[:4] + DOT * 8 + m.group()[-4:], text)
    return NUMBER.sub(_number, text)
