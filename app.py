"""
ResolveIQ - Intelligent Complaint Routing Desk. Streamlit entry point.

Run:  python -m streamlit run app.py

Pages live in app_pages/. The routing decision always comes from the
weighted keyword router (router.py); the ML model is only shown as a
labelled second opinion. If Zendesk is connected (Integrations page),
finished results are also sent there as support tickets.
"""

import threading

import streamlit as st

import session
import ui_design as ui
from database import initialize_database
from tickets import initialize_tickets, run_worker


st.set_page_config(
    page_title="ResolveIQ – Intelligent Complaint Routing Desk",
    page_icon=":material/inbox:",
    layout="wide",
)

initialize_database()
initialize_tickets()


@st.cache_resource
def start_retries():
    """One background thread per running app for automatic Zendesk retries."""
    thread = threading.Thread(target=run_worker, daemon=True)
    thread.start()
    return thread


start_retries()
ui.load_css()
st.logo("static/logo.svg", size="large")


def support_page():
    """The customer chat. It is the only page that works without signing in."""
    return st.Page("app_pages/support.py", title="Customer chat", icon=":material/forum:", url_path="support")


def pages_for(user):
    pages = {
        "": [st.Page("app_pages/dashboard.py", title="Dashboard", icon=":material/dashboard:", default=True)],
        "Complaints": [
            st.Page("app_pages/analyze.py", title="Analyze complaint", icon=":material/edit_note:"),
            st.Page("app_pages/inbox.py", title="Complaint inbox", icon=":material/inbox:"),
            st.Page("app_pages/review.py", title="Review queue", icon=":material/rate_review:"),
            st.Page("app_pages/urgent.py", title="Urgent cases", icon=":material/priority_high:"),
            support_page(),
        ],
        "Insight": [
            st.Page("app_pages/analytics.py", title="Analytics", icon=":material/bar_chart:"),
            st.Page("app_pages/about.py", title="How it works", icon=":material/info:"),
        ],
        "Workspace": [st.Page("app_pages/settings.py", title="Settings", icon=":material/settings:")],
    }
    if user["role"] == "admin":
        pages["Workspace"] = [
            st.Page("app_pages/integrations.py", title="Integrations", icon=":material/sync_alt:"),
            st.Page("app_pages/audit.py", title="Audit log", icon=":material/history:"),
            *pages["Workspace"],
        ]
    return pages


user = session.current_user()
if user is None:
    page = st.navigation([st.Page(session.sign_in_page, title="Sign in", default=True), support_page()], position="hidden")
else:
    page = st.navigation(pages_for(user))
    session.sidebar(user)

page.run()
ui.footer()
