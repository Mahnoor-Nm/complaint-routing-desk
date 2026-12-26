"""One complaint with everything staff can do with it (used by the inbox)."""

from html import escape

import pandas as pd
import streamlit as st

import ui_design as ui
from accounts import user_names
from cases import (NEXT, OPEN, CaseError, add_note, assign, load_audit, load_notes, mark_duplicate, set_priority,
                   set_status, target_state, ticket_code)
from chats import has_chat, load_messages, new_code, staff_reply
from duplicates import similar_pairs
from tickets import submit
from ui_shared import department, saved_slip, score_table


BUTTONS = {"In Progress": ("Start work", ":material/play_arrow:"), "Resolved": ("Resolve", ":material/check_circle:"),
           "Closed": ("Close", ":material/archive:")}
NOBODY = "Nobody"


def act(function, *arguments, done):
    """Run one change and keep its message for the next run."""
    try:
        function(*arguments)
    except CaseError as error:
        st.session_state["case_message"] = ("error", str(error))
    else:
        st.session_state["case_message"] = ("ok", done)


def change_agent(number, by):
    chosen = st.session_state[f"agent_{number}"]
    agent = None if chosen == NOBODY else chosen
    act(assign, number, agent, by, done=f"Assigned to {chosen}." if agent else "Nobody is assigned now.")


def change_priority(number, by):
    priority = st.session_state[f"priority_{number}"]
    if priority:
        act(set_priority, number, priority, by, done=f"The priority is now {priority}.")
        submit(number)   # a complaint raised to High gets its Zendesk ticket


def save_note(number, by):
    act(add_note, number, st.session_state[f"note_{number}"], by, done="Note saved.")


def send_reply(number, by):
    act(staff_reply, number, st.session_state[f"reply_{number}"], by, done="The customer can now see your reply.")


def give_code(number, by):
    st.session_state["new_code"] = (number, new_code(number, by))


@st.fragment(run_every="10s")
def chat_messages(number, names):
    """The conversation with the customer. It looks for new messages by itself."""
    messages = load_messages(number)
    if not messages:
        st.caption("No messages after the complaint yet.")
    ui.draw("".join(
        f'<div class="note{"" if message["author"] else " cust"}">'
        f'<b>{escape(names.get(message["author"], message["author"]) if message["author"] else "Customer")}</b> '
        f'<span class="mute">{message["at"][:16]}</span><p>{escape(message["body"])}</p></div>' for message in messages))


def show_case(row, cases, user):
    number, by, status = int(row["id"]), user["username"], row["case_status"]
    names = user_names()
    color, words = target_state(row)

    ui.draw(f'<h2>{ticket_code(number)}: {escape(department(row))}</h2>')
    if "case_message" in st.session_state:
        kind, message = st.session_state.pop("case_message")
        (st.success if kind == "ok" else st.error)(ui.literal(message))
    slip_side, work_side = st.columns([6, 5], gap="large")
    with slip_side:
        saved_slip(row)
        with st.expander("Scores of all categories"):
            score_table(row)

    with work_side:
        facts = [("Status", ui.word_tag("ok" if status in ("Resolved", "Closed") else "wait", status)),
                 ("Priority", ui.word_tag("urg" if row["priority"] == "High" else "none", row["priority"])),
                 ("Response", ui.word_tag(color, words))]
        if pd.notna(row["duplicate_of"]):
            facts.append(("Duplicate of", escape(ticket_code(row["duplicate_of"]))))
        ui.draw('<div class="facts">' + "".join(f"<div><span>{k}</span>{v}</div>" for k, v in facts) + "</div>")

        if status == "In Review":
            st.info("Decide the department first. Then work can start.", icon=":material/rate_review:")
            st.page_link("app_pages/review.py", label="Open the review queue", icon=":material/arrow_forward:")
        else:
            with st.container(horizontal=True):
                for step in NEXT[status]:
                    label, icon = BUTTONS[step]
                    if status in ("Resolved", "Closed") and step == "In Progress":
                        label, icon = "Reopen", ":material/undo:"
                    st.button(label, icon=icon, key=f"to_{step}_{number}",
                              type="primary" if step == NEXT[status][0] else "secondary",
                              on_click=act, args=(set_status, number, step, by), kwargs={"done": f"Status: {step}."})

        active = user_names(active_only=True)
        people = [NOBODY, *active]
        if isinstance(row["agent"], str) and row["agent"] not in people:
            people.append(row["agent"])   # an agent who was switched off later
        # The keys keep the widgets in step with the database after a change elsewhere.
        st.session_state[f"agent_{number}"] = row["agent"] if isinstance(row["agent"], str) else NOBODY
        st.session_state[f"priority_{number}"] = row["priority"]
        st.selectbox("Assigned to", people, key=f"agent_{number}", on_change=change_agent, args=(number, by),
                     format_func=lambda name: names.get(name, name), disabled=status not in OPEN)
        st.segmented_control("Priority", ["High", "Normal"], key=f"priority_{number}", on_change=change_priority,
                             args=(number, by), disabled=status not in OPEN)

        if has_chat(number):
            ui.draw("<h2>Customer chat</h2>")
            chat_messages(number, names)
            with st.form(f"replies_{number}", clear_on_submit=True, border=False):
                st.text_area("Reply to the customer", key=f"reply_{number}", height=90, max_chars=2000,
                             placeholder="The customer sees this in the chat.")
                st.form_submit_button("Send reply", icon=":material/send:", on_click=send_reply, args=(number, by))

        with st.expander("Tracking code for the customer"):
            st.caption("The customer needs a code to read this complaint in the chat. Make a new one if they lost it or "
                       "never had one. First make sure you are talking to the right person. An old code stops working.")
            st.button("Make a new code", icon=":material/key:", key=f"code_{number}", on_click=give_code,
                      args=(number, by))
            made_for, made = st.session_state.get("new_code", (None, None))
            if made_for == number:
                st.code(f"{ticket_code(number)}   {made}", language=None)
                st.caption("Give both to the customer now. The code is not saved in a readable form.")

        with st.form(f"notes_{number}", clear_on_submit=True, border=False):
            st.text_area("Internal note", key=f"note_{number}", height=90, max_chars=2000,
                         placeholder="Only staff can see this.")
            st.form_submit_button("Save note", icon=":material/sticky_note_2:", on_click=save_note, args=(number, by))
        notes = load_notes(number)
        if notes:
            ui.draw("".join(
                f'<div class="note"><b>{escape(names.get(note["author"], note["author"]))}</b> '
                f'<span class="mute">{note["at"][:16]}</span><p>{escape(note["body"])}</p></div>' for note in notes))

        texts = dict(zip(cases["id"], cases["complaint"]))
        alike = similar_pairs(texts, only=number)[:3]
        if alike:
            ui.draw("<h2>Similar complaints</h2>")
        originals = cases.set_index("id")
        for _, other, score in alike:
            other_row = originals.loc[other]
            with st.container(border=True):
                st.markdown(f"**{ticket_code(other)}**, {score:.0%} alike, {other_row['case_status']}")
                st.caption(ui.literal(texts[other][:220]))
                if status in OPEN and pd.isna(other_row["duplicate_of"]):
                    st.button(f"This is a duplicate of {ticket_code(other)}", key=f"dup_{number}_{other}",
                              on_click=act, args=(mark_duplicate, number, int(other), by),
                              kwargs={"done": f"Closed as a duplicate of {ticket_code(other)}."})

        with st.expander("History of this complaint"):
            entries = load_audit(number)
            if entries.empty:
                st.caption("No changes recorded. It was saved before the audit log existed.")
            for entry in entries.itertuples():
                st.markdown(f"{entry.at[:16]}  **{ui.literal(entry.action)}** by "
                            f"{ui.literal(names.get(entry.username, entry.username))}"
                            + (f"  \n:gray[{ui.literal(entry.detail)}]" if entry.detail else ""))
