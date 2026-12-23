"""
Drawing helpers for the app's look (styles are in static/theme.css).

These functions only draw values they are given. Routing, urgency and
storage stay in router.py, urgency.py and database.py. All complaint
text is escaped before it is placed in HTML.
"""

import re
from html import escape
from pathlib import Path

import streamlit as st

from urgency import CLAUSE_BREAK, URGENCY_PHRASES, detect_urgency


CSS_PATH = Path(__file__).parent / "static" / "theme.css"

# status -> (color class, word on the stamp)
STAMPS = {
    "assigned": ("ok", "Routed"),
    "review": ("wait", "Needs review"),
    "tie": ("wait", "Tie"),
    "unassigned": ("none", "Unassigned"),
    "empty": ("none", "Empty"),
}


def load_css():
    st.html(CSS_PATH)   # Streamlit loads a .css file as styles


def draw(html):
    st.html(f'<div class="d">{html}</div>')


def title(heading, text):
    draw(f'<h1>{escape(heading)}</h1><p class="lead">{escape(text)}</p>')


def footer():
    draw('<p class="foot">CIC-401 NLP, Group 6. Keyword routing, urgency detection and SQLite storage.</p>')


def stop():
    """End a page early, with the footer still in place."""
    footer()
    st.stop()


def stamp_of(status):
    return STAMPS.get(status, ("none", str(status)))


def tag(status):
    color, word = stamp_of(status)
    return f'<span class="tag {color}">{escape(word)}</span>'


def bars(items, top, label="{:.2f}", highlight=None):
    """Rows of (name, value) as bars; `top` is the value of a full bar."""
    return "".join(
        f'<div class="bar{" me" if name == highlight else ""}"><span>{escape(str(name))}</span>'
        f'<i style="width:{100 * value / top if top else 0:.1f}%"></i><b>{label.format(value)}</b></div>'
        for name, value in items
    )


def tray(name, routed, waiting, urgent, per_slip=1, note=""):
    """One rack tray. Each slip stands for `per_slip` complaints."""
    slips = "".join(
        f'<i class="{kind}"></i>' * -(-count // per_slip)   # rounded up
        for kind, count in (("u", urgent), ("w", waiting), ("r", routed))
    )
    small = f"<small>{escape(note)}</small>" if note else ""
    return (
        f'<div class="tray{" wide" if note else ""}" title="{routed} routed, {waiting + urgent} waiting ({urgent} urgent)">'
        f'<div class="name"><span>{escape(name)}{small}</span><b>{routed + waiting + urgent}</b></div>'
        f'<div class="slips">{slips}</div></div>'
    )


def highlight(text, terms=()):
    """Complaint text as HTML with its evidence marked.

    Purple: words of the decisive keywords. Red: urgent phrases.
    Struck through: urgent phrases cancelled by a negation.
    """
    kind = [""] * len(text)

    for term in terms:
        words = [re.escape(word) for word in term.split()]
        # The router drops stopwords, so a phrase's words may be a little apart.
        pattern = r"\b" + r"\b\W+(?:[\w']+\W+){0,4}?\b".join(f"({word})" for word in words) + r"\b"
        for match in re.finditer(pattern, text, re.IGNORECASE):
            for group in range(1, len(words) + 1):
                start, end = match.span(group)
                kind[start:end] = ["word"] * (end - start)

    for phrase in URGENCY_PHRASES:
        for match in re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, re.IGNORECASE):
            clause = re.split(CLAUSE_BREAK, text[:match.end()].lower())[-1]
            urgent = phrase in detect_urgency(clause)[1]
            start, end = match.span()
            kind[start:end] = ["hot" if urgent else "neg"] * (end - start)

    # Join neighbours of the same kind across single spaces.
    for i in range(1, len(text) - 1):
        if text[i] == " " and kind[i - 1] and kind[i - 1] == kind[i + 1]:
            kind[i] = kind[i - 1]

    parts, start = [], 0
    for i in range(1, len(text) + 1):
        if i == len(text) or kind[i] != kind[start]:
            piece = escape(text[start:i])
            parts.append(f'<mark class="{kind[start]}">{piece}</mark>' if kind[start] else piece)
            start = i
    return "".join(parts)


def negated_phrases(text):
    """Urgency phrases that appear in the text but were cancelled."""
    found = detect_urgency(text)[1]
    return [
        phrase for phrase in URGENCY_PHRASES
        if phrase not in found and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text.lower())
    ]


def slip(number, heading, status, confidence, threshold, text, terms, urgent_phrases,
         alternatives=(), second_opinion="", note=""):
    """The routing slip. `terms` is [(keyword, weight)], `alternatives` is [(name, share)]."""
    color, word = stamp_of(status)
    parts = [f'<span class="stamp {color}">{escape(word)}</span>'
             f'<div class="to">Complaint #{number}</div><h2>{escape(heading)}</h2>']
    if confidence is not None:
        parts.append(
            f'<b>{confidence:.0%} confident</b><div class="meter"><i style="width:{confidence:.1%}"></i>'
            f'<u style="left:{threshold:.0%}"></u><em style="left:{threshold:.0%}">{threshold:.0%} needed to route</em></div>')
    if note:
        parts.append(f"<p>{escape(note)}</p>")
    parts.append(f'<div class="sec txt">{highlight(text, [term for term, _ in terms])}</div>')

    keywords = bars(terms, max((w for _, w in terms), default=1)) or (
        '<p class="mute">No dictionary keywords matched this complaint.</p>')
    parts.append(f'<div class="sec"><h3>Decisive keywords and their weights</h3>{keywords}</div>')

    cancelled = negated_phrases(text)
    if urgent_phrases:
        urgency = f'<span class="tag urg">High</span><p class="mute">Found: {escape(", ".join(urgent_phrases))}</p>'
    elif cancelled:
        urgency = ('<span class="tag none">Normal</span><p class="mute">Cancelled by a negation: '
                   f'{escape(", ".join(cancelled))}</p>')
    else:
        urgency = '<span class="tag none">Normal</span><p class="mute">No urgent phrases found.</p>'
    urgency = f"<div><h3>Urgency</h3>{urgency}</div>"
    if alternatives:
        shares = bars([(name, share * 100) for name, share in alternatives], 100, "{:.0f}%")
        parts.append(f'<div class="sec two">{urgency}<div><h3>Closest categories</h3>{shares}</div></div>')
    else:
        parts.append(f'<div class="sec">{urgency}</div>')

    if second_opinion:
        parts.append(f'<div class="sec"><h3>ML second opinion</h3><p>{escape(second_opinion)}</p>'
                     '<p class="mute">Experimental. It never changes the routing decision.</p></div>')
    draw(f'<div class="slip">{"".join(parts)}</div>')
