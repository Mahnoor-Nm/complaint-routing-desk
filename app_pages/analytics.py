from datetime import datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import ui_design as ui
from accounts import user_names
from cases import STATUSES, duration, record, summary, target_state, ticket_code
from database import first_category
from reports import to_csv, to_pdf
from session import current_user
from ui_shared import department, effective_category, history, short, volume


PERIODS = {"Last 7 days": 7, "Last 30 days": 30, "All time": None}

ui.title("Analytics", "How many complaints arrive, how fast they are handled and how well the router does.")
data = history()
if data.empty:
    st.info("No complaints yet. Analyze one first.", icon=":material/bar_chart:")
    ui.stop()

period = st.segmented_control("Complaints received in", list(PERIODS), default="All time", required=True, key="period")
if PERIODS[period]:
    since = (datetime.now() - timedelta(days=PERIODS[period])).strftime("%Y-%m-%d %H:%M:%S")
    data = data[data["created_at"] >= since]
if data.empty:
    st.info("No complaints in this period.", icon=":material/bar_chart:")
    ui.stop()

numbers = summary(data)


def percent(value):
    return "—" if value is None else f"{value:.0%}"


decided = data[data["review_status"].isin(["confirmed", "corrected"])]
both = data[data["ml_category"].notna() & (data["status"] != "empty")]
with st.container(horizontal=True):
    st.metric("Received", numbers["total"], border=True)
    st.metric("Resolved", numbers["resolved"], border=True)
    st.metric("Average time to resolve",
              "—" if numbers["resolution_minutes"] is None else duration(numbers["resolution_minutes"]), border=True)
    st.metric("Response target met", percent(numbers["target_met"]), border=True,
              help="Of the complaints that were answered or are overdue. Complaints from before targets existed do not count.")
    st.metric("Routed automatically", percent(numbers["auto"] / len(data)), border=True)

left, right = st.columns(2, gap="large")
with left:
    ui.draw("<h2>Departments</h2>")
    table = pd.DataFrame({"Department": [short(effective_category(r)) if effective_category(r) else "Not decided yet"
                                         for r in data.to_dict("records")], "Status": data["case_status"].values})
    table = table.value_counts().reset_index(name="Complaints")
    st.altair_chart(
        alt.Chart(table).mark_bar().encode(
            y=alt.Y("Department:N", sort="-x", title=None, axis=alt.Axis(labelLimit=220)),
            x=alt.X("sum(Complaints):Q", title="Complaints", axis=alt.Axis(tickMinStep=1, format="d")),
            tooltip=["Department", alt.Tooltip("sum(Complaints):Q", title="Complaints")]).properties(height=330),
        alt="Complaints per department")
with right:
    ui.draw("<h2>Received and resolved per week</h2>")
    st.altair_chart(
        alt.Chart(volume(data, weekly=True, last=12)).mark_line(point=True).encode(
            x=alt.X("Period:O", sort=None, title="Week starting", axis=alt.Axis(labelAngle=0, labelOverlap=True)),
            y=alt.Y("Complaints:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
            color=alt.Color("Kind:N", sort=["Received", "Resolved"], title=None, legend=alt.Legend(orient="top")),
            tooltip=["Period", "Kind", "Complaints"]).properties(height=330),
        alt="Complaints received and resolved per week")

left, right = st.columns(2, gap="large")
with left:
    stages = data["case_status"].value_counts()
    ui.draw('<h2>Where complaints are now</h2><div class="dark">'
            + ui.bars([(status, int(stages.get(status, 0))) for status in STATUSES], stages.max(), "{:.0f}") + "</div>")
with right:
    agreed = (both["ml_category"] == both["category"].map(first_category)).mean() if len(both) else None
    kept = (decided["review_status"] == "confirmed").mean() if len(decided) else None
    ui.draw('<h2>Router quality on these complaints</h2><p class="mute">From daily use. The tested results are on '
            'the How it works page.</p><div class="dark">'
            + ui.bars([(name, value * 100) for name, value in (
                (f"Reviewer kept the suggestion ({len(decided)} reviewed)", kept),
                (f"ML second opinion agrees ({len(both)})", agreed)) if value is not None], 100, "{:.0f}%") + "</div>")

ui.draw("<h2>Agents</h2>")
names = user_names()
owned = data[data["agent"].notna()]
if owned.empty:
    ui.draw('<p class="mute">No complaint is assigned yet.</p>')
else:
    st.dataframe(pd.DataFrame([
        {"Agent": names.get(agent, agent), "Open": s["open"], "Overdue": s["overdue"], "Resolved": s["resolved"],
         "Average time to resolve": "—" if s["resolution_minutes"] is None else duration(s["resolution_minutes"]),
         "Response target met": percent(s["target_met"])}
        for agent, group in owned.groupby("agent") for s in [summary(group)]]), hide_index=True, alt="Work per agent")

ui.draw(f'<h2>Reports</h2><p class="mute">{len(data)} complaints, {period.lower()}. Sensitive numbers are hidden.</p>')
rows = data.to_dict("records")
full = pd.DataFrame({
    "Ticket ID": [ticket_code(r["id"]) for r in rows], "Received": data["created_at"].values,
    "Complaint": data["complaint"].values, "Department": [department(r) for r in rows],
    "Priority": data["priority"].values, "Status": data["case_status"].values,
    "Agent": [names.get(r["agent"], r["agent"]) if isinstance(r["agent"], str) else "" for r in rows],
    "Response target": [target_state(r)[1] for r in rows], "Resolved": data["resolved_at"].fillna("").values,
    "Router decision": data["status"].values, "Router confidence": data["confidence"].round(3).values,
    "Urgency found by detector": data["urgency"].values,
})
stamp, me = datetime.now().strftime("%Y-%m-%d"), current_user()["username"]


def exported(kind):
    record(me, "Report exported", detail=f"{kind}, {period.lower()}, {len(data)} complaints")


with st.container(horizontal=True):
    st.download_button("Download PDF report", lambda: to_pdf(data, department, period), file_name=f"resolveiq_report_{stamp}.pdf",
                       mime="application/pdf", icon=":material/picture_as_pdf:", type="primary",
                       on_click=exported, args=("PDF",))
    st.download_button("Download CSV", to_csv(full), file_name=f"resolveiq_complaints_{stamp}.csv", mime="text/csv",
                       icon=":material/table:", on_click=exported, args=("CSV",))
