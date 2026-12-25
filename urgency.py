"""
Urgency detection: a phrase and pattern matcher with negation handling.

Version 3 (25 December 2026) keeps the phrase list of version 2 and adds:
  - situations: short patterns for the same event told in different words, such
    as "transferred money ... without my permission" (see SITUATIONS)
  - narrower negation: "not" cancels a phrase only when it belongs to it.
    "My card was not stolen" is cancelled, "They did not refund my stolen money"
    is not, because "not" belongs to "refund"
  - questions and news: "I read about fraud in the news" is not an incident

No machine learning: every result can be traced to a phrase or a named situation.
Version 2 is kept in urgency_v2.py.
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
    "lock me out of my home",
    "lock us out of our home",
    "locked me out of my home",
    "locked us out of our home",
]

# Situations: (name shown to the user, pattern). The patterns describe kinds of
# events, so they also find wordings that are not in the phrase list.
# {near} = up to 8 words in between, without leaving the sentence.
NEAR = r"(?:[\s,:()\"/]+[\w'$-]+){0,8}?[\s,:()\"/]+"
SOMEONE = (r"(?:someone|somebody|a stranger|strangers|a hacker|hackers|the hacker|a thief|the thief|thieves|"
           r"a scammer|the scammer|scammers|a criminal|criminals|an unknown (?:person|party|man|woman)|"
           r"unknown (?:people|persons)|a person|another person|somebody else|someone else)")
MONEY = r"(?:money|funds|savings|cash|salary|wages|pay|paycheck|deposit|balance|(?:\$|rs\.?|pkr)\s?[\d,.]+|\d[\d,.]{2,})"
ACCOUNT = r"(?:accounts?|cards?|wallet|online banking|e-?mail|phone|sim|profile|login)"
HOME = r"(?:home|house|apartment|flat|property)"
SOON = (r"(?:today|tonight|tomorrow|this (?:morning|afternoon|evening|week)|"
        r"(?:with)?in (?:[1-7]|one|two|three|four|five|six|seven) (?:hours?|days?)|"
        r"(?:on |by |this |next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))")
TAKE = (r"(?:took|taken|taking|takes|withdrew|withdrawn|withdrawing|transferred|transferring|moved|moving|"
        r"removed|debited|deducted|spent|spending|stealing|steal|sent)")

SITUATIONS = [
    # Theft, fraud and hacked accounts
    ("money taken without permission",
     rf"\b(?:{TAKE}|charged|used|purchases?|payments?|transactions?|transfers?|withdrawals?)\b{{near}}"
     r"without (?:my|our|any) (?:permission|consent|knowledge|authori[sz]ation|approval|authority)\b"),
    ("someone is taking money",
     rf"\b{SOMEONE}\b{{near}}{TAKE}\b{{near}}(?:my|our) (?:\w+ )?{MONEY}(?!\w)"),
    ("someone is taking money",
     rf"\b{SOMEONE}\b{{near}}{TAKE}\b{{near}}{MONEY} (?:out of|from) (?:my|our)\b"),
    ("unauthorized activity",
     r"\b(?:unauthori[sz]ed|fraudulent|unrecogni[sz]ed)(?: \w+)? (?:purchases?|payments?|transfers?|debits?|"
     r"activity|access|use|log-?ins?|loans?|accounts?|charges?|transactions?|withdrawals?|orders?)\b"),
    ("transactions the writer did not make",
     r"\b(?:did not|didn't|never|have not|haven't) (?:make|made|authori[sz]ed?|approved?) "
     r"(?:this|these|those|any of (?:these|those|the)|the|that) (?:\w+ )?"
     r"(?:transactions?|purchases?|charges?|payments?|transfers?|withdrawals?)\b"),
    ("account takeover",
     r"\b(?:taken|took|taking|has|gained|gaining|got|have) (?:full |complete )?(?:control (?:of|over)|over|access to|"
     rf"into) (?:my|our) (?:[\w-]+ ){{0,2}}(?:{ACCOUNT}|identity)\b"),
    ("account takeover", rf"\bhack(?:ed|ing)?(?: into)? (?:my|our) (?:\w+ )?{ACCOUNT}\b"),
    ("someone is using my account or card",
     rf"\b{SOMEONE}\b{{near}}(?:using|used|uses|use|accessed|accessing|access|logged in(?:to)?|"
     rf"broke into) (?:my|our) (?:\w+ ){{0,2}}(?:{ACCOUNT}|identity|name|ssn|social security number|documents?)\b"),
    ("identity misuse", r"\b(?:copied|copying|cloned|using|used|misusing|misused|assumed|sold|leaked) "
                        r"(?:my|our) (?:\w+ )?identity\b"),
    ("identity misuse",
     rf"\b{SOMEONE}\b{{near}}(?:taking|took|taken|opened|opening|open|applied|applying|applies|got|getting|"
     r"borrowed|borrowing)\b{near}(?:in|under|using) (?:my|our) (?:name|identity)\b"),
    ("stolen phone, card or SIM",
     r"\b(?:snatched|sim (?:card )?(?:was |has been |got )?(?:swapped|cloned|hijacked)|sim[- ]swap\w*|"
     r"(?:emptied|drained|cleaned out|wiped out) (?:my|our))\b"),
    ("cloned card", r"\b(?:cards? (?:was |were |has been |been )?(?:cloned|skimmed)|"
                    r"(?:cloned|skimmed) (?:my|our) (?:\w+ )?cards?)\b"),
    ("tricked into sending money",
     rf"\b(?:tricked|conned|deceived|scammed|duped) (?:me|us|my \w+)?\s?(?:into|out of)\b{{near}}"
     rf"(?:send\w*|transfer\w*|pay\w*|giv\w*|{MONEY})(?!\w)"),
    # Losing a home or a car
    ("losing a home",
     rf"\b(?:lock(?:ed|ing)?|kick(?:ed|ing)?|throw(?:n|ing)?|put|force[ds]?|forcing) (?:me|us|my family) out "
     rf"(?:of (?:my|our|the) {HOME}|on the street)\b"),
    ("losing a home",
     rf"\b(?:lose|losing|take|taking|seize|seizing|auction|auctioning)(?: away)? (?:my|our) {HOME}\b"),
    ("someone is selling my home",
     rf"\b(?:{SOMEONE}|they|threat\w+|forged|fake)\b{{near}}(?:sell|selling|sold) (?:my|our) {HOME}\b"),
    ("losing a home", r"\b(?:become|be|being|left|now) homeless\b"),
    ("losing a vehicle",
     r"\b(?:lose|losing|take|taking|tow|towing|towed|seize|seizing|seized)(?: away)? (?:my|our) "
     r"(?:car|vehicle|truck|van|motorcycle|motorbike|bike)\b"),
    ("losing a vehicle", r"\b(?:(?:repo (?:man|men|agents?|company)|repossession of (?:my|our)))\b"),
    # Court and close deadlines
    ("court or legal action",
     r"\b(?:court (?:notice|hearing|papers?|appearance)|(?:received|got|have) (?:a|the) court order|served (?:me |us )?with (?:\w+ )?papers|"
     r"arrest warrant|warrant for my arrest|"
     r"lawsuit (?:filed )?against (?:me|us)|(?:is|are) suing (?:me|us)|sued (?:me|us))\b"),
    ("legal deadline is close",
     rf"\b(?:deadline|hearing|appeal|response|respond|reply|court)\b{{near}}{SOON}\b"),
    # No access to money that is needed
    ("no access to needed money",
     rf"\b(?:cannot|can't|can not|could not|couldn't|unable to|no way to) (?:access|reach|get|get to|withdraw|use) "
     rf"(?:to )?(?:(?:my|our|the|any) )(?:own )?{MONEY}(?!\w)"),
    ("cannot pay for essentials",
     r"\b(?:cannot|can't|can not|could not|couldn't|unable to|no money (?:to|for)|not able to) "
     r"(?:(?:buy|afford|pay|pay for|get|feed|cover)\s)?(?:my |our |the |for )?"
     r"(?:food|groceries|medicines?|medications?|rent|insulin|hospital|surgery|children|kids|family)\b"),
    # Danger to people or property
    ("danger to people or property",
     r"\b(?:brakes? (?:have |has )?(?:failed|failing|fail|stopped working)|(?:gas|water) leak|carbon monoxide|"
     r"(?:broke|broken|breaking) into (?:my|our) (?:home|house|apartment|flat|car|vehicle|office)|"
     r"(?:forced|kicked|smashed) open|burgl\w+|(?:was|were|been|got) robbed(?! by)|armed robbery|"
     r"threat\w+ to (?:hurt|harm|kill|attack|beat)|in danger|(?:my|our) lives?|life[- ]threatening)\b"),
]
SITUATIONS = [(name, re.compile(pattern.replace("{near}", NEAR))) for name, pattern in SITUATIONS]

NEGATION_WORDS = {
    "not", "no", "never", "isn't", "wasn't",
    "aren't", "without", "unlikely",
    "nothing", "nobody", "none", "weren't", "hasn't", "haven't",
    "didn't", "don't", "doesn't", "won't", "wouldn't", "hadn't", "neither", "nor",
}

# "not" belongs to the first of these words after it, so a phrase later in the
# clause still counts: "did not refund my stolen money", "will not stop the foreclosure".
OTHER_ACTIONS = re.compile(
    r"^(?:refund|return|reimburs|help|respond|repl|answer|fix|resolv|investigat|replac|appl[yi]|block|stop|"
    r"cancel|remov|revers|care|cover|process|settl|assist|address|acknowledg|protect|prevent|"
    r"recogni[sz]|authori[sz]|let|allow|give|gave|receiv|open|sign|know|understand|explain|contact|"
    r"call|listen|work|enough|only)\w*|^(?:act|pay)(?:ed|ing)?$|^paid$")

# How many words before a phrase are checked for a negation word.
NEGATION_WINDOW = 8

# A negation only applies inside its own clause. Sentence punctuation,
# commas and joining words such as "but" start a new clause.
CLAUSE_BREAK = r"[.!?;,]|\b(?:but|however|although|though|because|and now)\b"

# Up to two of these may stand between the words of a phrase, so
# "account hacked" also finds "account was hacked" and "account has been hacked".
FILLER_WORDS = ("was", "were", "is", "are", "has", "have", "been", "being", "got", "just")

# "fraud department" names an office or a service, not a fraud.
NOT_AN_INCIDENT = re.compile(
    r"\s+(?:department|departments|dept|team|unit|division|alert|alerts|prevention|protection|"
    r"policy|insurance|awareness|specialist|hotline)\b")

# "foreclosure was cancelled": the problem is over ("was never cancelled" is not).
RESOLVED = re.compile(
    r"\s+(?:(?!not\b|never\b|\w+n't)[\w']+\s+){0,3}(?:cancelled|canceled|dismissed|resolved)\b")

# The writer asks or read about it; nothing has happened to them.
ONLY_A_TOPIC = re.compile(
    r"\b(?:read|heard|article|news|story|curious|learn|information|brochure|leaflet|tips) (?:\w+ )?(?:about|on|of)\b"
    r"|\bwhat (?:\w+ ){0,3}if\b|\bin case\b|\bhow (?:to|(?:do|can|should) (?:i|you|we)|(?:i|you|we) (?:can|should|could)) (?:\w+ )?(?:avoid|prevent|protect)")


def phrase_pattern(phrase):
    """Regular expression for one phrase, with filler words allowed inside it."""
    gap = r"\s+(?:(?:" + "|".join(FILLER_WORDS) + r")\s+){0,2}"
    return r"(?<!\w)" + gap.join(re.escape(word) for word in phrase.split()) + r"(?!\w)"


PATTERNS = [(phrase, re.compile(phrase_pattern(phrase))) for phrase in URGENCY_PHRASES] + SITUATIONS


def is_negated(clause):
    """True if a negation word in the clause before a phrase belongs to that phrase."""
    words = re.findall(r"\b[\w']+\b", clause)[-NEGATION_WINDOW:]
    negations = [i for i, word in enumerate(words) if word in NEGATION_WORDS]
    if not negations:
        return False
    return not any(OTHER_ACTIONS.match(word) for word in words[negations[-1] + 1:])


def is_cancelled(text, start, end):
    """True if the phrase at text[start:end] is negated, resolved, a name or only a topic."""
    clause = re.split(CLAUSE_BREAK, text[:start])[-1]
    return bool(is_negated(clause) or ONLY_A_TOPIC.search(clause)
                or NOT_AN_INCIDENT.match(text, end) or RESOLVED.match(text, end))


def find_phrases(complaint):
    """Every urgency phrase and situation in the text: [(name, start, end, counts)].

    `counts` is False when it is cancelled (see is_cancelled).
    """
    if not isinstance(complaint, str):
        return []
    text = complaint.lower().replace("\u2019", "'")
    if len(text) != len(complaint):   # a few letters change length in lower case
        text = "".join(c.lower() if len(c.lower()) == 1 else c for c in complaint).replace("\u2019", "'")
    return [
        (name, match.start(), match.end(), not is_cancelled(text, match.start(), match.end()))
        for name, pattern in PATTERNS
        for match in pattern.finditer(text)
    ]


def detect_urgency(complaint):
    """Return ("High" or "Normal", list of matched phrases and situations)."""
    matched = []
    for name, _, _, counts in find_phrases(complaint):
        if counts and name not in matched:
            matched.append(name)
    return ("High", matched) if matched else ("Normal", [])
