import re

import streamlit as st

import ui_design as ui
from accounts import user_names
from case_view import show_case
from cases import STATUSES, target_state, ticket_code
from chats import waiting_for_reply
from duplicates import similar_pairs
from reports import to_csv
from session import current_user
from ui_shared import CATEGORIES, department, effective_category, history, short


UNDECIDED = "Not decided yet"

user = current_user()
data = history()


def back_to_list():
    st.query_params.clear()


# A case opened from another page (inbox?case=12) is shown alone, so it is in sight at once.
wanted = st.query_params.get("case", "")
alone = data[data["id"].astype(str) == wanted]
if len(alone):
    st.button("All complaints", icon=":material/arrow_back:", key="all_complaints", on_click=back_to_list)
    show_case(alone.iloc[0], data, user)
    ui.stop()

ui.title("Complaint inbox", "Every complaint with its status, department and agent. Select a row to work on it.")
if data.empty:
    st.info("No complaints yet. Analyze one first.", icon=":material/inbox:")
    ui.stop()

names = user_names()
search = st.text_input("Search", placeholder="Ticket ID such as RIQ-0012, or words in the complaint", key="inbox_search")
with st.container(horizontal=True, vertical_alignment="bottom"):
    statuses = st.multiselect("Status", STATUSES, placeholder="Any status", width=250, key="inbox_status")
    departments = st.multiselect("Department", [*CATEGORIES, UNDECIDED], format_func=short,
                                 placeholder="Any department", width=290, key="inbox_department")
    agents = st.multiselect("Agent", ["", *names], format_func=lambda a: names.get(a, "Nobody"),
                            placeholder="Any agent", width=210, key="inbox_agent")
    priority = st.segmented_control("Priority", ["High", "Normal"], key="inbox_priority")
    only = st.pills("Show only", ["Overdue", "Customer is waiting", "Possible duplicates"], key="inbox_only")

view = data
if search.strip():
    needle = search.strip()
    code = re.fullmatch(r"(?:riq-?|#)?\s*0*(\d+)", needle, re.IGNORECASE)
    if code:
        view = view[view["id"] == int(code[1])]
    else:
        view = view[view["complaint"].str.contains(needle, case=False, na=False, regex=False)
                    | view["category"].str.contains(needle, case=False, na=False, regex=False)
                    | view["final_category"].str.contains(needle, case=False, na=False, regex=False)]
if statuses:
    view = view[view["case_status"].isin(statuses)]
if departments:
    decided = [effective_category(row) or UNDECIDED for row in view.to_dict("records")]
    view = view[[name in departments for name in decided]]
if agents:
    view = view[view["agent"].fillna("").isin(agents)]
if priority:
    view = view[view["priority"] == priority]
if only == "Overdue":
    view = view[view["overdue"]]
elif only == "Customer is waiting":
    view = view[view["id"].isin(waiting_for_reply())]
elif only:
    pairs = similar_pairs(dict(zip(data["id"], data["complaint"])))
    alike = {number for a, b, _ in pairs for number in (a, b)}
    view = view[view["id"].isin(alike) & view["duplicate_of"].isna()]

rows = view.to_dict("records")
table = view.assign(
    code=[ticket_code(row["id"]) for row in rows],
    department=[department(row) for row in rows],
    response=[target_state(row)[1] for row in rows],
    who=view["agent"].map(lambda a: names.get(a, a) if isinstance(a, str) else "Nobody"),
)[["code", "priority", "case_status", "complaint", "department", "who", "response", "created_at"]]


def open_selected(ids):
    chosen = st.session_state["inbox_table"]["selection"]["rows"]
    if chosen:
        st.session_state["open_case"] = ids[chosen[0]]


st.caption(f"{len(view)} of {len(data)} complaints")
labels = {"code": "Ticket ID", "priority": "Priority", "case_status": "Status", "complaint": "Complaint",
          "department": "Department", "who": "Agent", "response": "Response target", "created_at": "Received"}
st.dataframe(
    table, hide_index=True, key="inbox_table", selection_mode="single-row", row_height=40,
    on_select=lambda ids=view["id"].tolist(): open_selected(ids),
    height=440 if len(table) > 10 else "auto",
    column_config={**labels, "code": st.column_config.TextColumn("Ticket ID", width=85),
                   "complaint": st.column_config.TextColumn("Complaint", width=265),
                   "department": st.column_config.TextColumn("Department", width=170)},
    alt="Complaints that match the filters",
)
st.download_button("Download this list as CSV", to_csv(table.rename(columns=labels)), file_name="complaints.csv",
                   mime="text/csv", icon=":material/download:", on_click="ignore")

number = st.session_state.get("open_case")
opened = data[data["id"] == number]
if len(opened):
    show_case(opened.iloc[0], data, user)
