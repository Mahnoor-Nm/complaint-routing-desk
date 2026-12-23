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

page = st.navigation(
    [
        st.Page("app_pages/dashboard.py", title="Dashboard", default=True),
        st.Page("app_pages/analyze.py", title="Analyze complaint"),
        st.Page("app_pages/review.py", title="Review queue"),
        st.Page("app_pages/history.py", title="History"),
        st.Page("app_pages/integrations.py", title="Integrations"),
        st.Page("app_pages/about.py", title="How it works"),
    ],
    position="top",
)

ui.load_css()
st.logo("static/logo.svg", size="large")

page.run()
ui.footer()
