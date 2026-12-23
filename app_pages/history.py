import json

import pandas as pd
import streamlit as st

import ui_design as ui
from database import TIE_SEPARATOR, first_category
from ui_shared import REVIEW_LABELS, complaint_ticket, get_router, history, short


ui.title("Every complaint, kept on file",
         "Saved in the local SQLite database. Search, filter, open one or download the list.")

data = history()
if data.empty:
    st.info("No complaints have been saved yet. Analyze one on the **Analyze complaint** page.",
            icon=":material/inbox:")
    ui.stop()

with st.container(horizontal=True, vertical_alignment="bottom"):
    search = st.text_input("Search", placeholder="Words in the complaint or category",
                           width=320)
    status_filter = st.segmented_control(
        "Router decision", ["assigned", "review", "tie", "unassigned"],
        selection_mode="multi", format_func=lambda status: ui.stamp_of(status)[1],
    )
    urgent_only = st.toggle("High urgency only")

view = data.copy()
if search.strip():
    needle = search.strip()
    view = view[
        view["complaint"].str.contains(needle, case=False, na=False, regex=False)
        | view["category"].str.contains(needle, case=False, na=False, regex=False)
        | view["final_category"].str.contains(needle, case=False, na=False, regex=False)
    ]
if status_filter:
    view = view[view["status"].isin(status_filter)]
if urgent_only:
    view = view[view["urgency"] == "High"]

table = view.assign(
    Decision=view["status"].map(lambda s: ui.stamp_of(s)[1]),
    Category=view["category"].map(
        lambda c: " / ".join(short(x) for x in c.split(TIE_SEPARATOR)) if c else "—"),
    Final=view["final_category"].map(short),
    Zendesk=[complaint_ticket(number, status == "pending")[1]
             for number, status in zip(view["id"], view["review_status"])],
    Review=view["review_status"].map(lambda s: REVIEW_LABELS.get(s, "—")),
    ML=view["ml_category"].map(short),
)[["id", "complaint", "Category", "Decision", "confidence", "urgency", "Final", "Review", "Zendesk", "ML", "created_at"]]

st.caption(f"{len(view)} of {len(data)} complaint(s). Select a row to open its routing slip.")
event = st.dataframe(
    table,
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
    row_height=42,
    column_config={
        "id": st.column_config.NumberColumn("ID", format="%d", width=50),
        "complaint": st.column_config.TextColumn("Complaint", width=300),
        "confidence": st.column_config.ProgressColumn(
            "Confidence", format="percent", min_value=0, max_value=1),
        "urgency": "Urgency",
        "Final": "Final category",
        "ML": "ML second opinion",
        "created_at": "Received",
    },
    alt="Saved complaints",
)

st.download_button(
    "Download as CSV", view.to_csv(index=False).encode("utf-8"),
    file_name="complaint_history.csv", mime="text/csv", icon=":material/download:",
)

if event.selection.rows:
    row = view.iloc[event.selection.rows[0]]
    category = first_category(row["category"])
    old_router = pd.isna(row["router_version"])
    scores, matches = get_router().score(row["complaint"])
    evidence_for = category if category in matches else max(scores, key=scores.get)

    note = f"Received {row['created_at']}."
    if isinstance(row["final_category"], str) and row["review_status"] in ("confirmed", "corrected"):
        note += f" {REVIEW_LABELS[row['review_status']]}: {short(row['final_category'])}."
    if old_router:
        note += " Saved by the older version 1 router (original 18 categories)."

    slip_column, _ = st.columns([3, 1])
    with slip_column:
        ui.slip(
            row["id"], short(category) if category else "Unassigned", row["status"],
            row["confidence"] if pd.notna(row["confidence"]) else None, get_router().review_threshold,
            row["complaint"], [] if old_router else matches[evidence_for][:8],
            json.loads(row["urgency_matches"] or "[]"),
            second_opinion=(f"{short(row['ml_category'])}, {row['ml_confidence']:.0%} confident."
                            if isinstance(row["ml_category"], str) else ""),
            note=note, ticket=complaint_ticket(row["id"], row["review_status"] == "pending"),
        )
