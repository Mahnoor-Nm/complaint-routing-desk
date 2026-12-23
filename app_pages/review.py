import json
from textwrap import shorten

import pandas as pd
import streamlit as st

import ui_design as ui
from database import first_category, load_review_queue, resolve_review
from tickets import submit
from ui_shared import CATEGORIES, complaint_ticket, get_router, short


queue = load_review_queue()
count = len(queue)
ui.title(
    "Nothing needs a decision right now" if count == 0
    else f"{count} complaint{' needs' if count == 1 else 's need'} your decision",
    "Complaints land here when confidence is low, categories tie or there is too little evidence. "
    "Urgent ones come first.",
)

if "review_message" in st.session_state:
    st.success(st.session_state.pop("review_message"), icon=":material/task_alt:")

if queue.empty:
    ui.stop()

# Urgent complaints first, then oldest first.
queue = queue.assign(_urgent=(queue["urgency"] == "High")).sort_values(
    ["_urgent", "id"], ascending=[False, True]
)

options = queue["id"].tolist()
labels = {
    row.id: f"#{row.id}, {'URGENT, ' if row.urgency == 'High' else ''}"
            f"{short(first_category(row.category)) if row.category else 'Unassigned'}"
    for row in queue.itertuples()
}

list_side, slip_side = st.columns([5, 6], gap="large")
with list_side:
    with st.container(height=520 if count > 10 else "content", border=False):
        selected_id = st.radio(
            "Complaint to review", options, format_func=labels.get,
            captions=[shorten(text, 75, placeholder="...") for text in queue["complaint"]],
        )
item = queue[queue["id"] == selected_id].iloc[0]
suggestion = first_category(item["category"])

# Same dictionaries as the saved decision, so the evidence is the same.
scores, matches = get_router().score(item["complaint"])
evidence_for = suggestion if suggestion in matches else max(scores, key=scores.get)

with slip_side:
    ui.slip(
        item["id"], short(suggestion) if suggestion else "Unassigned", item["status"],
        item["confidence"] if pd.notna(item["confidence"]) else None, get_router().review_threshold,
        item["complaint"], matches[evidence_for][:5], json.loads(item["urgency_matches"] or "[]"),
        second_opinion=(f"{short(item['ml_category'])}, {item['ml_confidence']:.0%} confident."
                        if item["ml_category"] else ""),
        note=f"Received {item['created_at']}." + ("" if suggestion else
             f" The strongest evidence, still too weak, is for {short(evidence_for)}."),
        ticket=complaint_ticket(item["id"], needs_review=True),
    )
    default = suggestion if suggestion in CATEGORIES else (
        item["ml_category"] if item["ml_category"] in CATEGORIES else CATEGORIES[0])
    with st.form(f"review_{selected_id}", border=False):
        final = st.selectbox(
            "Final category", CATEGORIES, index=CATEGORIES.index(default), format_func=short
        )
        if st.form_submit_button("Save decision", type="primary", width="stretch"):
            outcome = resolve_review(int(selected_id), final)
            with st.spinner("Saving the decision..."):
                submit(int(selected_id))   # tells Zendesk, if connected
            st.session_state["review_message"] = (
                f"Complaint #{selected_id} {outcome}: routed to {short(final)}. "
                f"Zendesk: {complaint_ticket(selected_id)[1]}."
            )
            st.rerun()
