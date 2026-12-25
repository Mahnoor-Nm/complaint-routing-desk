from textwrap import shorten

import streamlit as st

import ui_design as ui
from cases import CaseError, decide_department, ticket_code
from database import first_category
from session import current_user
from tickets import submit
from ui_shared import CATEGORIES, complaint_ticket, get_router, history, saved_slip, score_table, short


queue = history()
queue = queue[queue["review_status"] == "pending"]
count = len(queue)
ui.title(
    "Nothing needs a decision right now" if count == 0
    else f"{count} complaint{' needs' if count == 1 else 's need'} your decision",
    "Complaints land here when confidence is low, categories tie or there is too little evidence. "
    "High-priority ones come first.",
)

if "review_message" in st.session_state:
    kind, message = st.session_state.pop("review_message")
    (st.success if kind == "ok" else st.error)(message, icon=":material/task_alt:" if kind == "ok" else ":material/error:")

if queue.empty:
    ui.stop()

# High priority first, then oldest first.
queue = queue.assign(_high=(queue["priority"] == "High")).sort_values(["_high", "id"], ascending=[False, True])

options = queue["id"].tolist()
labels = {
    row.id: f"{ticket_code(row.id)}, {'HIGH, ' if row.priority == 'High' else ''}"
            f"{short(first_category(row.category)) if row.category else 'Unassigned'}"
    for row in queue.itertuples()
}

list_side, slip_side = st.columns([5, 6], gap="large")
with list_side:
    with st.container(height=520 if count > 10 else "content", border=False):
        selected_id = st.radio(
            "Complaint to review", options, format_func=labels.get,
            captions=[ui.literal(shorten(text, 75, placeholder="...")) for text in queue["complaint"]],
        )
item = queue[queue["id"] == selected_id].iloc[0]
suggestion = first_category(item["category"])

with slip_side:
    scores, _ = get_router().score(item["complaint"])
    strongest = max(scores, key=scores.get)
    saved_slip(item, "" if suggestion or not scores[strongest] else f"The strongest evidence is for {short(strongest)}.")
    default = suggestion if suggestion in CATEGORIES else (
        item["ml_category"] if item["ml_category"] in CATEGORIES else CATEGORIES[0])
    with st.form(f"review_{selected_id}", border=False):
        final = st.selectbox("Department", CATEGORIES, index=CATEGORIES.index(default), format_func=short)
        if st.form_submit_button("Save decision", type="primary", width="stretch"):
            try:
                outcome = decide_department(int(selected_id), final, current_user()["username"])
            except CaseError as error:
                st.session_state["review_message"] = ("error", str(error))
            else:
                with st.spinner("Saving the decision..."):
                    submit(int(selected_id))   # tells Zendesk, if connected
                st.session_state["review_message"] = ("ok", (
                    f"{ticket_code(selected_id)} {outcome}: routed to {short(final)}. "
                    f"Zendesk: {complaint_ticket(selected_id)[1]}."))
            st.rerun()
    with st.expander("Scores of all categories"):
        score_table(item)
