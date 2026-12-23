"""
Text preprocessing shared by the keyword router (learning and routing).
Plain Python and regular expressions only.
"""

import re


# Small hand-written English stopword list (no NLP package used).
STOPWORDS = set("""
a about above after again against all am an and any are as at be because been
before being below between both but by can could did do does doing down during
each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself just me more most my myself no
nor not now of off on once only or other our ours ourselves out over own same
she should so some such than that the their theirs them themselves then there
these they this those through to too under until up very was we were what when
where which while who whom why will with would you your yours yourself
yourselves also get got go going went said told asked us im ive dont didnt
cant wont one two would could still even since however per via
""".split())

# CFPB hides personal details as XXXX, XX/XX/XXXX and {$12.00}.
MASK_PATTERN = re.compile(r"x{2,}|\{\$[\d,.]+\}|\d+")
TOKEN_PATTERN = re.compile(r"[a-z][a-z']*[a-z]|[a-z]")


def tokenize(text):
    """Lowercase, remove masks/numbers and stopwords, return word tokens."""
    if not isinstance(text, str):
        return []
    text = MASK_PATTERN.sub(" ", text.lower())
    tokens = []
    for token in TOKEN_PATTERN.findall(text):
        token = token.replace("'", "")
        if len(token) > 1 and token not in STOPWORDS:
            tokens.append(token)
    return tokens


def extract_terms(text):
    """Return the set of unigrams and bigrams ("credit report") in a text."""
    tokens = tokenize(text)
    terms = set(tokens)
    terms.update(f"{a} {b}" for a, b in zip(tokens, tokens[1:]))
    return terms
