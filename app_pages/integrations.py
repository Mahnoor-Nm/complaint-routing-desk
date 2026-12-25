from html import escape
from textwrap import shorten

import streamlit as st

import ui_design as ui
from tickets import check_connection, load_log, load_tickets, retry_now, submit
from cases import record, ticket_code
from session import require_admin
from ui_shared import department, history, ticket_state
from zendesk import load_settings


MONITORED = 8   # high-priority complaints listed at once
STATUS_WORDS = {"waiting": "Waiting to retry", "sending": "Sending", "created": "Created", "failed": "Failed"}
RESULT_WORDS = {"ok": "OK", "retry": "Will retry", "failed": "Failed"}


@st.cache_data(ttl=300, show_spinner="Checking the Zendesk connection...")
def connection_problem(account, _settings):
    return check_connection(_settings)


user = require_admin()
settings, setup_problem = load_settings()
problem = connection_problem(settings.account, settings) if settings else None

data = history()
data = data[data["status"] != "empty"]
sent = load_tickets(settings.account if settings else None)
by_complaint = {row["complaint_id"]: row for row in sent.iloc[::-1].to_dict("records")}   # newest wins
urgent = data[data["priority"] == "High"]


def has_ticket(complaint_id):
    row = by_complaint.get(complaint_id)
    return row is not None and row["ticket_id"] == row["ticket_id"] and row["ticket_id"] is not None


if settings is None:
    heading = "Zendesk settings need attention" if setup_problem else "Zendesk is not connected"
    text = setup_problem or "The app works without it. Connect an account to turn results into support tickets."
elif problem:
    heading, text = "Zendesk connection is not working", problem
elif settings.is_test:
    heading, text = "Connected to the test server", "This is practice only. These are not real Zendesk tickets."
else:
    heading, text = "Zendesk is connected", settings.account

without = [number for number in urgent["id"] if not has_ticket(number)]
figures = [
    (int(sent["ticket_id"].notna().sum()), "test tickets" if settings and settings.is_test else "tickets created"),
    (int(sent["status"].isin(["waiting", "sending"]).sum()), "waiting"),
    (int((sent["status"] == "failed").sum()), "failed"),
    (len(without), "high, no ticket"),
]
ui.draw(
    f'<div class="band"><div><h1>{escape(heading)}</h1><p>{escape(text)}</p></div><div class="figs">'
    + "".join(f"<div><b>{value}</b><span>{label}</span></div>" for value, label in figures) + "</div></div>"
)

if "integration_message" in st.session_state:
    st.success(st.session_state.pop("integration_message"), icon=":material/task_alt:")

if settings is None:
    with st.expander("How to connect a Zendesk account", expanded=not setup_problem):
        st.markdown(
            "1. In Zendesk, open **Admin Center > Apps and integrations > APIs > OAuth clients** and add a client. "
            "Choose **Confidential**, and allow the scopes `tickets:read` and `tickets:write`.\n"
            "2. In the project folder, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`.\n"
            "3. Fill in your subdomain, the client's identifier and its secret, then save and reload this page.\n\n"
            "The full steps are in `ZENDESK_SETUP.md`. Keep `secrets.toml` private: never share it, "
            "upload it or put it in the ZIP."
        )
else:
    with st.container(horizontal=True):
        if st.button("Test connection", icon=":material/sync:"):
            record(user["username"], "Zendesk connection tested")
            connection_problem.clear()
            st.rerun()
        unfinished = int(sent["status"].isin(["waiting", "failed"]).sum())
        if st.button("Retry waiting and failed", icon=":material/replay:", disabled=not unfinished):
            with st.spinner("Sending to Zendesk..."):
                retry_now(settings)
            record(user["username"], "Zendesk retry", detail=f"{unfinished} tickets")
            left = int(load_tickets(settings.account)["status"].isin(["waiting", "failed"]).sum())
            st.session_state["integration_message"] = (
                f"Retried {unfinished}. " + (f"{left} still not delivered." if left else "All delivered."))
            st.rerun()

# High-priority complaints, those without a ticket first (newest first in each part).
watched = urgent.assign(_done=urgent["id"].map(has_ticket).astype(bool)).sort_values(
    ["_done", "id"], ascending=[True, False])
more = f" Showing {MONITORED} of {len(watched)}." if len(watched) > MONITORED else ""
ui.draw(
    f'<h2>High-priority complaints</h2><p class="mute">Those without a ticket come first.{more}</p>'
    + ("".join(
        f'<div class="row log"><span class="mute">{ticket_code(row["id"])}</span>'
        f'<p>{escape(shorten(row["complaint"], 160, placeholder="..."))}</p>'
        f'<span>{escape(department(row))}</span>'
        + ui.ticket_tag(ticket_state(by_complaint.get(row["id"]), settings is not None)) + "</div>"
        for row in watched.head(MONITORED).to_dict("records")
    ) or '<p class="mute">None so far.</p>')
)

unsent = data[~data["id"].isin(list(by_complaint))]
if settings and not problem and len(unsent):
    with st.expander(f"Create a ticket by hand ({len(unsent)} not sent)"):
        st.caption("Complaints saved before Zendesk was connected are sent only from here, or when a person reviews them.")
        unsent = unsent.assign(_urgent=unsent["priority"] == "High").sort_values(["_urgent", "id"], ascending=False)
        labels = {row["id"]: f"{ticket_code(row['id'])} {'(High) ' if row['priority'] == 'High' else ''}"
                             f"{shorten(row['complaint'], 90, placeholder='...')}"
                  for row in unsent.to_dict("records")}
        with st.form("send_by_hand", border=False):
            chosen = st.selectbox("Complaint", list(labels), format_func=labels.get)
            if st.form_submit_button("Create ticket", type="primary"):
                with st.spinner("Creating the ticket..."):
                    submit(int(chosen), by_hand=True)
                record(user["username"], "Zendesk ticket requested", int(chosen))
                st.rerun()

ui.draw("<h2>Tickets and delivery status</h2>")
if sent.empty:
    ui.draw('<p class="mute">No tickets yet.</p>')
else:
    st.dataframe(
        sent.assign(status=sent["status"].map(STATUS_WORDS))[
            ["complaint_id", "ticket_id", "external_id", "status", "attempts", "last_error", "next_attempt_at", "updated_at",
             "account", "link"]],
        hide_index=True,
        column_config={
            "complaint_id": st.column_config.NumberColumn("Complaint", format="%d", width=90),
            "ticket_id": st.column_config.NumberColumn("Ticket ID", format="%d", width=90),
            "external_id": st.column_config.TextColumn("External ID", help="ResolveIQ's own reference, stored in the Zendesk ticket", width=120),
            "status": "Delivery status",
            "attempts": st.column_config.NumberColumn("Tries", width=60),
            "last_error": st.column_config.TextColumn("Last problem", width=300),
            "next_attempt_at": "Next try after",
            "updated_at": "Updated",
            "account": "Account",
            "link": st.column_config.LinkColumn("Open", display_text="Open in Zendesk"),
        },
        alt="Tickets and their delivery status",
    )

ui.draw("<h2>Activity log</h2>")
entries = load_log()
if entries.empty:
    ui.draw('<p class="mute">No activity yet.</p>')
else:
    if st.toggle("Failed requests only", key="failed_only"):
        entries = entries[entries["result"] != "ok"]
    st.dataframe(
        entries.assign(result=entries["result"].map(RESULT_WORDS)),
        hide_index=True,
        height=300 if len(entries) > 8 else "auto",
        column_config={
            "at": "Time", "event": "Action", "result": "Result", "account": "Account",
            "complaint_id": st.column_config.NumberColumn("Complaint", format="%d", width=90),
            "detail": st.column_config.TextColumn("Details", width=400),
        },
        alt="Latest 200 Zendesk activities",
    )
