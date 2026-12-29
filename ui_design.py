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

from urgency import find_phrases


CSS_PATH = Path(__file__).parent / "static" / "theme.css"

# status -> (color class, word on the stamp)
STAMPS = {
    "assigned": ("ok", "Routed"),
    "review": ("wait", "Needs review"),
    "tie": ("wait", "Tie"),
    "unassigned": ("none", "Unassigned"),
    "empty": ("none", "Empty"),
    "decided": ("ok", "Decided"),          # by a person, after the router asked for one
    "duplicate": ("none", "Duplicate"),
}


def load_css():
    st.html(CSS_PATH)   # Streamlit loads a .css file as styles


def draw(html):
    st.html(f'<div class="d">{html}</div>')


def title(heading, text):
    draw(f'<h1>{escape(heading)}</h1><p class="lead">{escape(text)}</p>')


def literal(text):
    """Text for a Markdown label, with Markdown's own signs switched off."""
    return re.sub(r"([\\`*_{}\[\]()#+!|~$:<>-])", r"\\\1", str(text))


def footer():
    draw('<p class="foot">ResolveIQ. CIC-401 NLP, Group 6. Keyword routing, urgency detection and SQLite storage.</p>')


def stop():
    """End a page early, with the footer still in place."""
    footer()
    st.stop()


def stamp_of(status):
    return STAMPS.get(status, ("none", str(status)))


def tag(status):
    color, word = stamp_of(status)
    return f'<span class="tag {color}">{escape(word)}</span>'


def word_tag(color, word):
    return f'<span class="tag {color}">{escape(word)}</span>'


def ticket_tag(state):
    """Zendesk state from ui_shared.ticket_state, with a link if there is one."""
    color, word, _, link = state
    word = escape(word)
    if link:
        word = f'<a href="{escape(link)}" target="_blank" rel="noopener">{word}</a>'
    return f'<span class="tag {color}">{word}</span>'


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
    Struck through: urgent phrases that do not count (negated or resolved).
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

    for _, start, end, counts in find_phrases(text):
        kind[start:end] = ["hot" if counts else "neg"] * (end - start)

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


def cancelled_phrases(text):
    """Urgency phrases that appear in the text but never count."""
    found = find_phrases(text)
    counted = {phrase for phrase, _, _, counts in found if counts}
    return list(dict.fromkeys(phrase for phrase, _, _, _ in found if phrase not in counted))


def slip(number, heading, status, confidence, threshold, text, terms, urgent_phrases,
         alternatives=(), second_opinion="", note="", ticket=None, code=None):
    """The routing slip. `terms` is [(keyword, weight)], `alternatives` is [(name, share)],
    `ticket` is a Zendesk state from ui_shared.ticket_state."""
    color, word = stamp_of(status)
    parts = [f'<span class="stamp {color}">{escape(word)}</span>'
             f'<div class="to">{escape(code or f"Complaint #{number}")}</div><h2>{escape(heading)}</h2>']
    if confidence is not None:
        parts.append(
            f'<b>{"The router was " if status == "decided" else ""}{confidence:.0%} confident</b><div class="meter"><i style="width:{confidence:.1%}"></i>'
            f'<u style="left:{threshold:.0%}"></u><em style="left:{threshold:.0%}">{threshold:.0%} needed to route</em></div>')
    if note:
        parts.append(f"<p>{escape(note)}</p>")
    parts.append(f'<div class="sec txt">{highlight(text, [term for term, _ in terms])}</div>')

    keywords = bars(terms, max((w for _, w in terms), default=1)) or (
        '<p class="mute">No dictionary keywords matched this complaint.</p>')
    parts.append(f'<div class="sec"><h3>Decisive keywords and their weights</h3>{keywords}</div>')

    cancelled = cancelled_phrases(text)
    if urgent_phrases:
        urgency = f'<span class="tag urg">High</span><p class="mute">Found: {escape(", ".join(urgent_phrases))}</p>'
    elif cancelled:
        urgency = ('<span class="tag none">Normal</span><p class="mute">Mentioned, but negated or not a current problem: '
                   f'{escape(", ".join(cancelled))}</p>')
    else:
        urgency = '<span class="tag none">Normal</span><p class="mute">No urgent phrases found.</p>'
    urgency = f"<div><h3>Urgency</h3>{urgency}</div>"
    if alternatives:
        shares = bars([(name, share * 100) for name, share in alternatives], 100, "{:.0f}%")
        parts.append(f'<div class="sec two">{urgency}<div><h3>Closest categories</h3>{shares}</div></div>')
    else:
        parts.append(f'<div class="sec">{urgency}</div>')

    if ticket:
        parts.append(f'<div class="sec"><h3>Zendesk</h3>{ticket_tag(ticket)}<p class="mute">{escape(ticket[2])}</p></div>')
    if second_opinion:
        parts.append(f'<div class="sec"><h3>ML second opinion</h3><p>{escape(second_opinion)}</p>'
                     '<p class="mute">Experimental. It never changes the routing decision.</p></div>')
    draw(f'<div class="slip">{"".join(parts)}</div>')
