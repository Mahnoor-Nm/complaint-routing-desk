from html import escape
from textwrap import shorten

import streamlit as st

import ui_design as ui
from accounts import user_names
from cases import OPEN, duration, load_settings, target_state, ticket_code
from ui_shared import department, history


data = history()
is_open = data["case_status"].isin(OPEN)
cases = data[is_open & ((data["priority"] == "High") | data["overdue"])]
overdue = int(cases["overdue"].sum())
targets = load_settings()

ui.title(
    "No urgent case is open" if cases.empty else f"{len(cases)} urgent case{'' if len(cases) == 1 else 's'} open",
    f"High-priority complaints, and any complaint past its response target. Demonstration targets: "
    f"{duration(targets['target_high'])} for High, {duration(targets['target_normal'])} for Normal.")
if overdue:
    st.error(f"{overdue} complaint{' is' if overdue == 1 else 's are'} past the response target. "
             "Decide the department if it is open, then start work.",
             title="Escalation", icon=":material/alarm:")
if cases.empty:
    ui.stop()

names = user_names()
# Overdue first, then the closest target, then complaints without a target.
cases = cases.sort_values(["overdue", "response_due_at"], ascending=[False, True], na_position="last")
for row in cases.to_dict("records"):
    color, words = target_state(row)
    agent = names.get(row["agent"], row["agent"]) if isinstance(row["agent"], str) else "Nobody assigned"
    with st.container(border=True, horizontal=True, vertical_alignment="center"):
        with st.container(width="stretch"):
            ui.draw(
                f'<b>{ticket_code(row["id"])}</b> &nbsp; {ui.word_tag(color, words)} &nbsp; '
                f'{ui.word_tag("urg" if row["priority"] == "High" else "none", row["priority"])}'
                f'<p>{escape(shorten(row["complaint"], 220, placeholder="..."))}</p>'
                f'<p class="mute">{escape(department(row))}. {row["case_status"]}. {escape(agent)}.</p>')
        if st.button("Open", key=f"open_{row['id']}", icon=":material/arrow_forward:"):
            st.session_state["open_case"] = row["id"]
            st.switch_page("app_pages/inbox.py")
