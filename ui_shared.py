"""Helpers shared by the Streamlit pages (cached models, labels, formatting)."""

import pandas as pd
import streamlit as st

from category_mapping import NORMALIZED_CATEGORIES
from database import load_history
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


@st.cache_resource(show_spinner="Loading keyword router...")
def get_router():
    return KeywordRouter.load()


@st.cache_resource(show_spinner="Loading ML second opinion...")
def get_ml():
    try:
        return MLSecondOpinion.load()
    except FileNotFoundError:
        return None


def history():
    """Saved complaints (fast; read fresh on every rerun so pages stay in sync)."""
    return load_history()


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
