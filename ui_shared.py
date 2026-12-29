"""Helpers shared by the Streamlit pages (cached models, labels, formatting)."""

import json

import pandas as pd
import streamlit as st

import ui_design as ui
from category_mapping import NORMALIZED_CATEGORIES
from cases import load_audit, load_cases, ticket_code
from database import first_category
from ml_model import MLSecondOpinion
from router import KeywordRouter
from tickets import load_ticket
from zendesk import load_settings


# Short names for the long CFPB category names (display only).
SHORT_NAMES = {
    "Checking or savings account": "Checking / savings",
    "Credit card or prepaid card": "Credit / prepaid card",
    "Credit reporting, credit repair services, or other personal consumer reports": "Credit reporting & repair",
    "Debt collection": "Debt collection",
    "Money transfer, virtual currency, or money service": "Money transfer & services",
    "Mortgage": "Mortgage",
    "Payday loan, title loan, or personal loan": "Payday / personal loan",
    "Student loan": "Student loan",
    "Vehicle loan or lease": "Vehicle loan / lease",
}

STATUS_LABELS = {
    "assigned": ("Routed automatically", "green", ":material/check_circle:"),
    "review": ("Needs review: low confidence", "orange", ":material/rate_review:"),
    "tie": ("Needs review: tied categories", "orange", ":material/balance:"),
    "unassigned": ("Unassigned: too little evidence", "gray", ":material/help:"),
    "empty": ("Empty complaint", "gray", ":material/block:"),
}

REVIEW_LABELS = {
    "pending": "Waiting for review",
    "confirmed": "Confirmed by reviewer",
    "corrected": "Corrected by reviewer",
}

CATEGORIES = NORMALIZED_CATEGORIES


def short(category):
    if category is None or (isinstance(category, float) and pd.isna(category)):
        return "—"
    return SHORT_NAMES.get(category, category)


@st.cache_resource(show_spinner="Getting ready...")
def get_router():
    return KeywordRouter.load()


@st.cache_resource(show_spinner="Getting ready...")
def get_ml():
    try:
        return MLSecondOpinion.load()
    except FileNotFoundError:
        return None


def history():
    """Saved complaints, masked (read fresh on every rerun so pages stay in sync)."""
    return load_cases()


def status_badge(status):
    label, color, icon = STATUS_LABELS.get(status, (str(status), "gray", ":material/info:"))
    st.badge(label, color=color, icon=icon)


def ticket_state(ticket, connected, needs_review=False):
    """How to show a complaint's Zendesk ticket: (color, words, explanation, link)."""
    if ticket is None:
        if not connected:
            return "none", "Not sent", "Zendesk is not connected. The complaint is saved on this computer only.", None
        if needs_review:
            return "none", "After review", "The ticket is created when a person decides the category.", None
        return "none", "Not sent", "Send it from the Integrations page.", None

    test = ticket["account"].startswith("Test server")
    made = pd.notna(ticket["ticket_id"])
    name = f"{'Test ticket' if test else 'Ticket'} #{int(ticket['ticket_id'])}" if made else ""
    where = ("On the local test server. This is not a real Zendesk ticket." if test
             else f"Created in {ticket['account']}.")
    link = ticket["link"] or None
    if ticket["status"] == "created":
        return "ok", name, where, link
    if ticket["status"] == "failed":
        return ("urg", f"{name}: update failed" if made else "Failed",
                f"{ticket['last_error']} Use Retry on the Integrations page.", link)
    if ticket["status"] == "waiting" and ticket["next_attempt_at"]:
        return ("wait", f"{name}: update will be retried" if made else "Will be retried",
                f"{ticket['last_error']} Next try after {ticket['next_attempt_at'][11:16]}.", link)
    return "wait", f"{name}: updating" if made else "Sending", "This takes a few seconds.", link


def complaint_ticket(complaint_id, needs_review=False):
    """ticket_state for one saved complaint, in the connected account if there is one."""
    settings, _ = load_settings()
    ticket = load_ticket(complaint_id, settings.account if settings else None)
    return ticket_state(ticket, settings is not None, needs_review)


def effective_category(row):
    """Category after review if reviewed, otherwise the router's category."""
    if isinstance(row.get("final_category"), str) and row["final_category"]:
        return row["final_category"]
    if row.get("status") == "assigned":
        return row.get("category")
    return None   # still waiting for review


def department(row):
    """Short department name of a complaint, with the router's suggestion while undecided."""
    if effective_category(row):
        return short(effective_category(row))
    suggestion = first_category(row["category"])
    return f"{short(suggestion)} (suggested)" if suggestion else "Not decided yet"


def explain(status, confidence, second=None):
    """One sentence on why a complaint was routed or sent to a person."""
    needed = get_router().review_threshold
    if status == "assigned":
        return f"Routed automatically: {confidence:.0%} confident, and {needed:.0%} is needed."
    if status == "review":
        return (f"Sent to a person: {confidence:.0%} confident, but {needed:.0%} is needed"
                + (f". {second} is the closest alternative." if second else "."))
    if status == "tie":
        return "Sent to a person: two categories have exactly the same score."
    if status == "unassigned":
        return "Sent to a person: the text has too little evidence for any category."
    return ""


def slip_status(row):
    """The word on a saved slip: what is true now, not only what the router said at first."""
    if row["review_status"] in ("confirmed", "corrected"):
        return "decided"
    if row["status"] != "assigned" and pd.notna(row["duplicate_of"]):
        return "duplicate"
    return row["status"]


def saved_slip(row, note=""):
    """The routing slip of a saved complaint (a row of history())."""
    category = first_category(row["category"])
    old_router = pd.isna(row["router_version"])
    scores, matches = get_router().score(row["complaint"])
    evidence_for = category if category in matches else max(scores, key=scores.get)
    confidence = row["confidence"] if pd.notna(row["confidence"]) else None
    shares = sorted(get_router().confidences(scores).items(), key=lambda item: -item[1])[:3]

    parts = [f"Received {row['created_at']}."]
    if old_router:
        parts.append("Saved by the older version 1 router (original 18 categories).")
    elif confidence is not None:
        parts.append(explain(row["status"], confidence, short(shares[1][0])))
    if row["review_status"] in ("confirmed", "corrected"):
        parts.append(f"{REVIEW_LABELS[row['review_status']]}: {short(row['final_category'])}.")
    if row["priority"] != row["urgency"]:
        parts.append(f"Staff changed the priority to {row['priority']}.")
    status = slip_status(row)
    if status == "decided":   # the heading is the person's decision, the figures are the router's
        heading = short(row["final_category"])
        if row["review_status"] == "corrected" and category:
            parts.append(f"The router suggested {short(category)}.")
    else:
        heading = short(category) if category else "Unassigned"
    ui.slip(
        row["id"], heading, status, confidence,
        get_router().review_threshold, row["complaint"], [] if old_router else matches[evidence_for][:8],
        json.loads(row["urgency_matches"] or "[]"),
        alternatives=[] if old_router else [(short(c), share) for c, share in shares],
        second_opinion=(f"{short(row['ml_category'])}, {row['ml_confidence']:.0%} confident."
                        if isinstance(row["ml_category"], str) else ""),
        note=" ".join([*parts, note]).strip(),
        ticket=complaint_ticket(row["id"], row["review_status"] == "pending"), code=ticket_code(row["id"]),
    )


def score_table(row):
    """Every category's score and share, for the 'all scores' expander."""
    scores, matches = get_router().score(row["complaint"])
    shares = get_router().confidences(scores)
    st.dataframe(
        [{"Category": short(c), "Score": score, "Confidence": shares[c],
          "Strongest keywords": ", ".join(f"{term} ({weight:.1f})" for term, weight in matches[c][:4])}
         for c, score in sorted(scores.items(), key=lambda item: -item[1])],
        hide_index=True,
        column_config={"Score": st.column_config.NumberColumn(format="%.2f"),
                       "Confidence": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1)},
        alt="Score, confidence and strongest keywords of every category",
    )
    st.caption("Score = sum of matched keyword weights. Confidence turns the scores into shares that add up to 100%.")


def volume(cases, weekly=False, last=14):
    """Complaints received and resolved per day or week, with empty days shown as zero."""
    unit = "W-SUN" if weekly else "D"
    received = pd.to_datetime(cases["created_at"]).dt.to_period(unit).value_counts()
    resolved = pd.to_datetime(cases["resolved_at"].dropna()).dt.to_period(unit).value_counts()
    now = pd.Timestamp.now().to_period(unit)
    periods = pd.period_range(min([now, *received.index]), now, freq=unit)[-last:]
    return pd.DataFrame([
        {"Period": period.start_time.strftime("%d %b"), "Kind": kind, "Complaints": int(counts.get(period, 0))}
        for period in periods for kind, counts in (("Received", received), ("Resolved", resolved))
    ])


FEED = {"Complaint received": ("none", "Received"), "Reviewed": ("ok", "Reviewed"),
        "Status: In Progress": ("wait", "Started"), "Status: Resolved": ("ok", "Resolved"),
        "Status: Closed": ("none", "Closed"), "Marked as duplicate": ("none", "Duplicate"),
        "Reopened": ("wait", "Reopened"), "Customer message": ("wait", "Customer wrote"),
        "Reply to customer": ("ok", "Replied"), "Assigned": ("wait", "Assigned"), "Priority: High": ("urg", "Raised to High")}


def recent_activity(limit):
    """Latest events for the dashboard: [(time, color, words, complaint id, username)]."""
    entries = load_audit(limit=300)
    entries = entries[entries["action"].isin(FEED) & entries["complaint_id"].notna()]
    events = [(e.at, *FEED[e.action], int(e.complaint_id), None if e.username == "system" else e.username)
              for e in entries.itertuples()]
    # Complaints saved before the audit log existed still have their dates.
    logged = set(entries["complaint_id"])
    for row in history().head(limit * 3).to_dict("records"):
        if row["id"] not in logged:
            events.append((row["created_at"], "none", "Received", row["id"], None))
            if isinstance(row["reviewed_at"], str):
                events.append((row["reviewed_at"], "ok", "Reviewed", row["id"], None))
    events.sort(key=lambda event: event[0], reverse=True)
    today = pd.Timestamp.now().strftime("%Y-%m-%d")
    return [(at[11:16] if at.startswith(today) else pd.Timestamp(at).strftime("%d %b"), *rest)
            for at, *rest in events[:limit]]
