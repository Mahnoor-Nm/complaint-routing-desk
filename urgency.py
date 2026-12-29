"""
Urgency detection: a phrase and pattern matcher with negation handling.

Version 3 (25 December 2026, last changed and frozen on 29 December 2026) keeps the phrase list of version 2 and adds:
  - situations: short patterns for the same event told in different words, such
    as "transferred money ... without my permission" (see SITUATIONS)
  - narrower negation: "not" cancels a phrase only when it belongs to it.
    "My card was not stolen" is cancelled, "They did not refund my stolen money"
    is not, because "not" belongs to "refund"
  - other people: the event may belong to "a customer", "my mother" or "her", not
    only to "me"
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
# Whose it is: the writer's own, or that of the person the complaint is about.
OWN = r"(?:my|our|his|her|their|(?:the |an? )?\w+(?:'s|s'))"
SOMEONE = (r"(?:someone|somebody|a stranger|strangers|a hacker|hackers|the hacker|a thief|the thief|thieves|"
           r"a scammer|the scammer|scammers|a criminal|criminals|an unknown (?:person|party|man|woman)|"
           r"unknown (?:people|persons)|a person|another person|somebody else|someone else|"
           r"(?:a |the )?fraudsters?|an? (?:unknown )?caller|an impostor|a man|a woman)")
MONEY = r"(?:money|funds|savings|cash|salary|wages|pay|paycheck|deposit|balance|(?:\$|rs\.?|pkr)\s?[\d,.]+|\d[\d,.]{2,})"
ACCOUNT = r"(?:accounts?|cards?|wallet|online banking|e-?mail|phone|sim|profile|login)"
HOME = r"(?:home|house|apartment|flat|property)"
SOON = (r"(?:today|tonight|tomorrow|this (?:morning|afternoon|evening|week)|"
        r"(?:with)?in (?:[1-7]|one|two|three|four|five|six|seven) (?:hours?|days?)|"
        r"(?:on |by |this |next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))")
CODES = r"(?:otps?|(?:one[- ]time|verification|security|login) (?:codes?|passwords?|pins?|messages?))"
THING = (r"(?:cards?|wallet|purse|handbag|bag|phone|mobile(?! home)|laptop|passport|cnic|id|cheque ?book|check ?book|"
         r"driving licen[cs]e|driver's licen[cs]e|identity documents?)")
# "lost my card application" is paperwork, not a card.
NOT_PAPERWORK = (r"(?!['\w-]| (?:payments?|disputes?|accounts?|points?|rewards?|benefits?|applications?|paperwork|statements?|"
                 r"bills?|requests?|details|numbers?|privileges|limit|offer|balance|information)\b)")
TAKE = (r"(?:took|taken|taking|takes|withdrew|withdrawn|withdrawing|transferred|transferring|moved|moving|"
        r"removed|debited|deducted|spent|spending|stealing|steal|sent)")

SITUATIONS = [
    # Theft, fraud and hacked accounts
    ("money taken without permission",
     rf"\b(?:{TAKE}|charged|used|changed|opened|leaked|purchases?|payments?|transactions?|transfers?|withdrawals?)\b{{near}}"
     r"without (?:(?:<own>|any) )?(?:permission|consent|knowledge|authori[sz]ation|approval|authority)\b"),
    ("someone is taking money",
     rf"\b{SOMEONE}\b{{near}}{TAKE}\b{{near}}<own> (?:\w+ )?{MONEY}(?!\w)"),
    ("someone is taking money",
     rf"\b{SOMEONE}\b{{near}}{TAKE}\b{{near}}{MONEY} (?:out of|from) <own>\b"),
    ("someone is taking money",
     rf"\b{SOMEONE}\b{{near}}{TAKE}\b{{near}}{MONEY} (?:with|using) <own> (?:\w+ )?{ACCOUNT}\b"),
    ("unauthorized activity",
     r"\b(?:unauthori[sz]ed|fraudulent|unrecogni[sz]ed)(?: \w+)? (?:purchases?|payments?|transfers?|debits?|"
     r"activity|access|use|log-?ins?|loans?|accounts?|charges?|transactions?|withdrawals?|orders?)\b"),
    ("transactions the writer did not make",
     r"\b(?:did not|didn't|never|have not|haven't) (?:make|made|authori[sz]ed?|approved?) "
     r"(?:this|these|those|any of (?:these|those|the)|the|that) (?:\w+ )?"
     r"(?:transactions?|purchases?|charges?|payments?|transfers?|withdrawals?)\b"),
    ("account takeover",
     r"\b(?:taken|took|taking|has|gained|gaining|got|have) (?:full |complete )?(?:control (?:of|over)|over|access to|"
     rf"into) <own> (?:[\w-]+ ){{0,2}}(?:{ACCOUNT}|identity)\b"),
    ("account takeover", rf"\bhack(?:ed|ing)?(?: into)? <own> (?:\w+ )?{ACCOUNT}\b"),
    ("someone is using my account or card",
     rf"\b{SOMEONE}\b{{near}}(?:using|used|uses|use|accessed|accessing|access|logged in(?:to)?|"
     rf"broke into) <own> (?:\w+ ){{0,2}}(?:{ACCOUNT}|identity|name|ssn|social security number|documents?)\b"),
    ("identity misuse", r"\b(?:copied|copying|cloned|using|used|misusing|misused|assumed|sold|leaked) "
                        r"<own> (?:\w+ )?identity\b"),
    ("identity misuse",
     rf"\b{SOMEONE}\b{{near}}(?:taking|took|taken|opened|opening|open|applied|applying|applies|got|getting|"
     r"borrowed|borrowing)\b{near}(?:in|under|using) <own> (?:name|identity)\b"),
    ("stolen phone, card or SIM",
     r"\b(?:snatched|sim (?:card )?(?:was |has been |got )?(?:swapped|cloned|hijacked)|sim[- ]swap\w*|"
     r"(?:emptied|drained|cleaned out|wiped out) <own>)\b"),
    ("cloned card", r"\b(?:cards? (?:was |were |has been |been )?(?:cloned|skimmed)|"
                    r"(?:cloned|skimmed) <own> (?:\w+ )?cards?)\b"),
    ("tricked into sending money",
     rf"\b(?:tricked|conned|deceived|scammed|duped) (?:me|us|my \w+)?\s?(?:into|out of)\b{{near}}"
     rf"(?:send\w*|transfer\w*|pay\w*|giv\w*|{MONEY})(?!\w)"),
    # Losing a home or a car
    ("losing a home",
     rf"\b(?:lock(?:ed|ing)?|kick(?:ed|ing)?|throw(?:n|ing)?|put|force[ds]?|forcing) (?:me|us|my family) out "
     rf"(?:of (?:my|our|the) {HOME}|on the street)\b"),
    ("losing a home",
     rf"\b(?:lose|losing|take|taking|seize|seizing|auction|auctioning)(?: away)? <own> {HOME}\b"),
    ("someone is selling my home",
     rf"\b(?:{SOMEONE}|they|threat\w+|forged|fake)\b{{near}}(?:sell|selling|sold) <own> {HOME}\b"),
    ("losing a home", r"\b(?:become|be|being|left|now) homeless\b"),
    ("losing a vehicle",
     r"\b(?:lose|losing|take|taking|tow|towing|towed|seize|seizing|seized)(?: away)? <own> "
     r"(?:car|vehicle|truck|van|motorcycle|motorbike|bike)\b"),
    ("losing a vehicle", r"\b(?:(?:repo (?:man|men|agents?|company)|repossession of (?:my|our)))\b"),
    # Court and close deadlines
    ("court or legal action",
     r"\b(?:court (?:notice|hearing|papers?|appearance)|(?:received|got|have) (?:a|the) court order|served (?:me |us )?with (?:\w+ )?papers|"
     r"arrest warrant|warrant for my arrest|"
     r"lawsuit (?:filed )?against (?:me|us|him|her)|(?:is|are) suing (?:me|us|him|her)|sued (?:me|us|him|her))\b"),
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
    # Lost cards and documents: somebody else may use them
    ("lost or missing card, phone or documents",
     rf"\b(?:lost|misplaced|dropped|left behind) <own> (?:[\w-]+ ){{0,3}}?{THING}\b{NOT_PAPERWORK}"),
    ("lost or missing card, phone or documents",
     rf"(?<!on )\b<own> (?:[\w-]+ ){{0,2}}?{THING} (?:(?:is|was|were|are|has been|have been|got|went|just) ){{1,2}}"
     r"(?:lost|missing|gone|taken)\b"),
    ("cash machine kept the card",
     r"\b(?:atm|cash machine|machine)\b{near}(?:swallowed|kept|retained|captured|ate) (?:<own> |the )?(?:\w+ )?card\b"),
    # Signs that somebody else is inside an account
    ("suspicious activity",
     r"\b(?:suspicious|unknown|unfamiliar|strange) (?:\w+ )?(?:activity|log-?ins?|transactions?|transfers?|"
     r"withdrawals?|purchases?|password changes?|changes to <own>|devices?)\b"),
    ("password or contact details changed by somebody else",
     r"\b(?:password|pin|phone number|e-?mail(?: address)?)\b{near}(?:was|were|has been|have been|got) (?:changed|reset)\b"
     r"{near}(?:not (?:me|by me|us|him|her|them)|without|by (?:someone|somebody))\b"),
    ("security codes in the wrong hands",
     rf"\b{SOMEONE}\b{{near}}(?:receiv\w+|gets?|getting|intercept\w*)\b{{near}}{CODES}\b"),
    ("security codes in the wrong hands",
     rf"\b{CODES} (?:that |which )?(?:i|we|he|she|they) (?:did not|didn't|never|have not|haven't) (?:request|ask)"),
    ("security codes in the wrong hands",
     rf"\b(?:gave|shared|share|told|entered|provided|sent)\b{{near}}(?:{CODES}|pin|cvv|password|card details|bank details)\b"
     r"{near}(?:caller|scammer|stranger|fake|fraudster)\b"),
    ("fake website, call or message",
     r"\b(?:fake|phishing|bogus) (?:\w+ )?(?:website|site|link|call|caller|agent|officer|app|sms|message|e-?mail|page)\b"
     r"|\b(?:pretending|pretended|claiming|claimed) to be (?:from )?(?:the |my |our |<own> )?(?:\w+ )?(?:bank|police|government|officer|agent)\b"),
    ("tricked into sending money",
     rf"\b{SOMEONE}\b{{near}}(?:convinced|persuaded|pressured|made|got) (?:me|us|him|her|them|<own> \w+)\b{{near}}"
     r"(?:transfer|send|pay|share|give|withdraw)\b"),
    ("transactions the writer did not make",
     r"\b(?:transactions?|purchases?|charges?|payments?|transfers?|withdrawals?|orders?)\b(?: on <own> \w+)? (?:that |which )?"
     r"(?:i|we|he|she|they) (?:did not|didn't|never|have not|haven't|do not|don't|does not|doesn't) "
     r"(?:make|made|authori[sz]ed?|approved?|recogni[sz]ed?|know)\b"),
    ("identity misuse",
     r"\b(?:loans?|cards?|accounts?|lease|phone line)\b (?:that |which )?(?:i|we|he|she|they) "
     r"(?:did not|didn't|never|have not|haven't) (?:open|opened|apply|applied|request|requested|take|took|taken)\b"),
    ("identity misuse",
     r"\b<own> (?:\w+ )?(?:identity|name|documents?|id card|passport|ssn|social security number|"
     r"personal (?:information|details|data)|private (?:information|photos?|data))"
     r" (?:(?:is|are|was|were|has|have|been|being) ){1,2}(?:used|misused|stolen|leaked|sold|copied|taken|shared online)\b"),
    # Threats
    ("threat or blackmail",
     r"\bthreat\w*\b{near}(?:misus\w+|leak\w*|post|publish\w*|expose|exposing|share|sharing|sell|release|visit|arrest\w*|"
     r"destroy|burn|come to)\b"
     r"|\b(?:blackmail\w*|extort\w*|ransom)\b|\b(?:publish|post|leak|share|release|expose)\b{near}unless\b"),
    ("danger to people or property",
     r"\b(?:will|going to|wants to|tried to|trying to) (?:\w+ ){0,6}?(?:hurt|kill|attack|beat) (?:me|us|him|her|them)\b"),
    # Money that has gone or cannot be reached
    ("money missing or stuck",
     rf"\b(?:{MONEY}|amount|transfer|payment)(?: \w+){{0,2}}? (?:(?:is|are|was|were|has|have|been|got|went|still|just|all|being) ){{1,3}}"
     r"(?:stuck\w*|gone(?! (?:up|down|to|toward|towards|into|through|over)\b)|disappeared|vanished|missing from <own> account)\b"
     r"|\b(?:money|funds|savings|salary|balance|deposit) (?:just |suddenly )?(?:disappeared|vanished)\b"),
    ("money sent to the wrong account",
     rf"\b(?:sent|transferred|paid|deposited|credited|went)\b{{near}}(?:to|into) (?:the |an? )?(?:wrong|incorrect) "
     r"(?:account|person|number)\b"),
    ("no access to the account",
     rf"\b(?:cannot|can't|can not|could not|couldn't|unable to|not able to) (?:access|get into|log ?in(?: ?to)?|sign in(?: ?to)?) "
     rf"(?:<own>|the) (?:[\w-]+ ){{0,2}}(?:accounts?|online banking|wallet)\b"),
    ("no access to the account",
     rf"\b(?:<own>|the) (?:[\w-]+ ){{0,2}}account (?:(?:is|was|has|been|got) ){{1,2}}(?:locked|blocked|restricted|on hold)\b"),
    # More ways to lose a home, a car or a basic service
    ("losing a home",
     rf"\b<own> (?:\w+ )?{HOME} (?:(?:is|will|going|to|has|been|be|being|getting|about) ){{1,4}}"
     r"(?:auctioned|seized|taken|sold|foreclosed)\b"),
    ("losing a home",
     rf"\b(?:wants?|told|ordered|gave|giving) (?:me|us|him|her|them)\b{{near}}(?:out of|to leave|to vacate|leave|vacate) "
     rf"(?:the|<own>) {HOME}\b"),
    ("losing a vehicle",
     r"\b<own> (?:\w+ )?(?:car|vehicle|truck|van|motorcycle|motorbike|bike) "
     r"(?:(?:is|was|will|has|been|be|being|got|about|to) ){1,3}(?:towed|seized|taken|impounded)\b"),
    ("basic service is being cut off",
     r"\b(?:electricity|power|water|gas|heating)\b(?: \w+){0,2}? (?:be|been|being|is|was|get) (?:cut off|cut|shut off|disconnected)\b"),
    # Deadlines
    ("legal deadline is close",
     r"\bdeadline\b(?! (?:is|was) (?:not|no longer)\b){near}(?:approaching|coming up|near|nearing|soon|close|ends?|expires?|expiring)\b"
     r"|\b(?:approaching|upcoming|looming|imminent) (?:\w+ ){0,2}deadline\b"),
    ("legal deadline is close",
     rf"\b(?:appeal|claim|court|legal|lawsuit|visa|tribunal)\b{{near}}(?:before|by|until|due|expires?|ends?) {SOON}\b"),
    ("legal deadline is close",
     r"\b(?:one|two|three|four|five|six|seven|[1-7]|few) (?:more )?(?:hours?|days?) (?:\w+ ){0,2}?(?:left )?to "
     r"(?:respond|reply|appeal|leave|vacate|move out)\b"),
    # Wider signs: these words seldom appear unless something serious is going on
    ("a criminal is involved",
     r"\b(?:thief|thieves|burglars?|robbers?|muggers?|mugged|pickpockets?|hackers?|fraudsters?|bailiffs?|forged)\b"),
    ("someone took or used my things",
     rf"\b(?:took|grabbed|seized|has taken|have taken|photographed|cloned|copied) <own> (?:[\w-]+ ){{0,2}}?{THING}\b{NOT_PAPERWORK}"),
    ("someone took or used my things",
     rf"\b<own> (?:[\w-]+ ){{0,2}}?{THING} (?:was|were|has been|have been|got) (?:just )?(?:grabbed|swiped|copied|photographed|swallowed|left)\b"),
    ("someone took or used my things",
     r"\b(?:knows?|knew|has|have|got|guessed) <own> (?:\w+ )?(?:pin|password|passcode|cvv)\b"),
    ("lost or missing card, phone or documents",
     rf"\bleft <own> (?:[\w-]+ ){{0,2}}?{THING} (?:in|on|at)\b"),
    ("suspicious activity",
     r"\b(?:transactions?|purchases?|charges?|payments?|transfers?|withdrawals?|orders?)\b{near}"
     r"(?:i|we|he|she|they) (?:have |has |had )?never (?:visited|heard of|been to|dealt with|used)\b"),
    ("suspicious activity", r"\baccount (?:was|has been|is being|got) (?:accessed|opened|used) (?:from|by)\b"),
    ("identity misuse",
     r"\b(?:loans?|accounts?|cards?)\b (?:\w+ ){0,2}?opened (?:with|using) <own> (?:\w+ )?"
     r"(?:name|identity|ssn|social security number|documents?|information|details)\b"),
    ("no access to the account",
     r"\b(?:froze|freezes|frozen|blocked|locked|suspended) <own> (?:[\w-]+ ){0,2}?(?:accounts?|cards?|money|funds|salary|savings)\b"
     r"|\blocked out of <own> (?:[\w-]+ ){0,2}?(?:accounts?|savings|money|online banking)\b"),
    ("money missing or stuck",
     r"\b<own> (?:[\w-]+ ){0,2}?(?:account|wallet|savings) (?:is|was|were|are) (?:now |suddenly |completely )?(?:empty|emptied)\b"),
    ("cannot pay for essentials",
     r"\b(?:nothing to eat|no food|starving|sleeping (?:in <own> car|on the street|outside)|"
     r"without (?:electricity|water|power|heating|food|medicine|insulin)|changed the locks)\b"),
    ("cannot pay for essentials",
     r"\b(?:cannot|can't|can not|could not|couldn't|unable to) (?:buy|afford|pay for|get) (?:any |<own> )?(?:\w+ )?"
     r"(?:food|groceries|milk|medicine|medication|insulin|treatment)\b"),
    ("security codes in the wrong hands",
     rf"\b(?:gave|given|sent|handed|told|shown)\b{{near}}(?:cards?|pin|password|{CODES})\b{{near}}"
     r"to (?:another|a different|the wrong) (?:person|customer|man|woman|address)\b|\bto a stranger\b"),
    ("cannot pay for essentials", rf"\brent is due {SOON}\b"),
    ("someone is taking my things",
     r"\b(?:coming|going|want|wants|will|threat\w+)\b{near}(?:take|seize|remove|tow) <own> (?:\w+ )?"
     r"(?:furniture|belongings|things|property|possessions|car|truck|van|vehicle|home|house)\b"),
    ("someone is taking my things",
     r"\b(?:refus\w+ to|won't|will not) (?:give back|return|release|hand over) <own> (?:\w+ )?"
     r"(?:car|vehicle|truck|van|passport|documents?|keys|medicine|belongings)\b"),
    ("basic service is being cut off",
     r"\b(?:electric|electricity|power|water|gas|heating)\b{near}(?:disconnect(?:ing)?|cut|shut) (?:us|me|him|her|them|off|<own>)\b"),
    ("basic service is being cut off", r"\b(?:electricity|power|water|gas|heating) (?:is|has been|was) (?:off|out)\b"),
    ("legal deadline is close",
     rf"\b(?:must|have to|has to|need to|needs to) (?:answer|respond|reply|appeal|appear|file)\b{{near}}(?:by |before )?{SOON}\b"),
    ("danger to people or property",
     r"\b(?:on fire|caught fire|smoke (?:is )?coming|sparks|burning smell|smell(?:s)? of (?:gas|burning)|electric shock|"
     r"ceiling collapsed|bleeding|unconscious|dialysis|chest pain|cannot breathe|can't breathe|kidnapped|"
     r"suicid\w*|kill myself|end my life)\b"),
    # Danger to people or property
    ("danger to people or property",
     r"\b(?:brakes? (?:have |has )?(?:failed|failing|fail|stopped working)|(?:gas|water) leak|carbon monoxide|"
     r"(?:broke|broken|breaking) into <own> (?:home|house|apartment|flat|car|vehicle|office)|"
     r"(?:forced|kicked|smashed) open|burgl\w+|(?:was|were|been|got) robbed(?! by)|armed robbery|"
     r"threat\w+ to (?:hurt|harm|kill|attack|beat)|in danger|(?:my|our) lives?|life[- ]threatening)\b"),
]
SITUATIONS = [(name, re.compile(pattern.replace("{near}", NEAR).replace("<own>", OWN))) for name, pattern in SITUATIONS]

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
# commas and joining words such as "but" start a new clause: in "my wages have not
# arrived and I cannot buy food", "not" says nothing about the food.
CLAUSE_BREAK = (r"[.!?;,]|\b(?:but|however|although|though|because|so|when|while|since|after|"
                r"and (?:now|i|we|he|she|they|it|my|our|his|her|their|the|someone|somebody|nobody))\b")

# Up to two of these may stand between the words of a phrase, so
# "account hacked" also finds "account was hacked" and "account has been hacked".
FILLER_WORDS = ("was", "were", "is", "are", "has", "have", "been", "being", "got", "just")

# "fraud department" names an office or a service, not a fraud.
NOT_AN_INCIDENT = re.compile(
    r"\s+(?:department|departments|dept|team|unit|division|prevention|protection|"
    r"policy|insurance|awareness|specialist|hotline)\b")

# A "fraud alert" is a service too, but an alert about an unauthorized transaction is an incident.
FRAUD_ALERT = re.compile(r"fraud\s+alerts?\b")

# "foreclosure was cancelled": the problem is over ("was never cancelled" is not).
RESOLVED = re.compile(
    r"\s+(?:(?!not\b|never\b|\w+n't)[\w']+\s+){0,3}(?:cancelled|canceled|dismissed|resolved)\b")

# The writer asks or read about it; nothing has happened to them.
ONLY_A_TOPIC = re.compile(
    r"\b(?:read|heard|article|news|story|curious|learn|information|brochure|leaflet|tips|advert\w*|campaign) (?:\w+ )?(?:about|on|of)\b"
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
                or NOT_AN_INCIDENT.match(text, end) or FRAUD_ALERT.match(text, start) or RESOLVED.match(text, end))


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
