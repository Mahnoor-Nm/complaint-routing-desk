import streamlit as st

import ui_design as ui
from accounts import user_names
from cases import load_audit, ticket_code
from reports import to_csv
from session import require_admin


LIMIT = 1000

require_admin()
ui.title("Audit log", "Who did what, and when. Entries can be added by the app, but not changed or removed.")
entries = load_audit(limit=LIMIT)
if entries.empty:
    st.info("No activity yet.", icon=":material/history:")
    ui.stop()

names = {"system": "System", **user_names()}
with st.container(horizontal=True, vertical_alignment="bottom"):
    people = st.multiselect("User", sorted(entries["username"].unique()), format_func=lambda u: names.get(u, u),
                            placeholder="Any user", width=260)
    actions = st.multiselect("Action", sorted(entries["action"].unique()), placeholder="Any action", width=320)
if people:
    entries = entries[entries["username"].isin(people)]
if actions:
    entries = entries[entries["action"].isin(actions)]

table = entries.assign(
    username=entries["username"].map(lambda u: names.get(u, u)),
    complaint_id=[ticket_code(n) if n == n and n is not None else "" for n in entries["complaint_id"].astype(object).where(
        entries["complaint_id"].notna(), None)],
)[["at", "username", "action", "complaint_id", "detail"]]
labels = {"at": "Time", "username": "User", "action": "Action", "complaint_id": "Complaint", "detail": "Details"}
st.caption(f"{len(table)} entries" + (f" (the latest {LIMIT})" if len(entries) == LIMIT else ""))
st.dataframe(table, hide_index=True, height=520 if len(table) > 13 else "auto",
             column_config={**labels, "detail": st.column_config.TextColumn("Details", width=420)}, alt="Audit log entries")
st.download_button("Download as CSV", to_csv(table.rename(columns=labels)), file_name="audit_log.csv", mime="text/csv",
                   icon=":material/download:", on_click="ignore")
