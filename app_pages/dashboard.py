from html import escape
from textwrap import shorten

import altair as alt
import pandas as pd
import streamlit as st

import ui_design as ui
from accounts import user_names
from cases import duration, summary, ticket_code
from database import first_category
from ui_shared import CATEGORIES, effective_category, history, recent_activity, short, volume


SLIPS_PER_TRAY = 24   # above this, one slip stands for several complaints
REFRESH = "20s"

data = history()
total = len(data)


@st.fragment(run_every=REFRESH)
def headline():
    numbers = summary(history())
    waiting, late = numbers["review"], numbers["overdue"]
    if numbers["total"] == 0:
        heading, text = "The desk is clear", "Analyze a complaint and it will be sorted into the rack below."
    elif waiting == 0:
        heading, text = "Nothing is waiting for a person", "Every complaint has a department."
    else:
        heading = f"{waiting} complaint{' is' if waiting == 1 else 's are'} waiting for a person"
        text = (f"{numbers['open']} complaint{' is' if numbers['open'] == 1 else 's are'} open, "
                f"{numbers['high_open']} of them high priority.")
    auto = f"{numbers['auto'] / numbers['total']:.0%}" if numbers["total"] else "—"
    average = numbers["resolution_minutes"]
    figures = [
        (numbers["total"], "received"), (numbers["high"], "high priority"), (waiting, "awaiting review"),
        (late, "overdue"), (f"{numbers['auto']}", f"auto-routed ({auto})"), (numbers["resolved"], "resolved"),
        (numbers["open"], "open"), ("—" if average is None else duration(average), "average time to resolve"),
    ]
    ui.draw(
        f'<div class="band"><div><h1>{heading}</h1><p>{text}</p></div><div class="figs">'
        + "".join(f"<div><b>{value}</b><span>{label}</span></div>" for value, label in figures) + "</div></div>")
    if late:
        st.error(f"{late} complaint{' has' if late == 1 else 's have'} passed the response target. "
                 "See them on the Urgent cases page.", title="Escalation", icon=":material/alarm:")


headline()
with st.container(horizontal=True):
    if st.button("Analyze a complaint", icon=":material/edit_note:", type="primary"):
        st.switch_page("app_pages/analyze.py")
    if st.button("Review queue", icon=":material/rate_review:"):
        st.switch_page("app_pages/review.py")
    if st.button("Urgent cases", icon=":material/priority_high:"):
        st.switch_page("app_pages/urgent.py")

# Waiting complaints sit in the tray of the router's suggestion until reviewed.
pending, urgent = data["review_status"] == "pending", data["priority"] == "High"
UNASSIGNED, OLDER = "Unassigned", "Older categories"


def tray_of(row):
    name = effective_category(row) or first_category(row["category"])
    if name is None:
        return UNASSIGNED
    return name if name in CATEGORIES else OLDER   # rows from the version 1 app


trays = pd.Series([tray_of(row) for row in data.to_dict("records")], index=data.index, dtype=object)
counts = {
    name: (int((trays.eq(name) & ~pending).sum()), int((trays.eq(name) & pending & ~urgent).sum()),
           int((trays.eq(name) & pending & urgent).sum()))
    for name in [*CATEGORIES, UNASSIGNED, OLDER]
}
per_slip = max(1, -(-max(sum(c) for c in counts.values()) // SLIPS_PER_TRAY))
rack = [ui.tray(short(name), *counts[name], per_slip) for name in CATEGORIES]
rack.append(ui.tray(UNASSIGNED, *counts[UNASSIGNED], per_slip, note="Too little evidence for any category"))
if sum(counts[OLDER]):
    rack.append(ui.tray(OLDER, *counts[OLDER], per_slip, note="Saved by the version 1 router"))
scale = f"<span>1 slip = up to {per_slip} complaints</span>" if per_slip > 1 else ""
ui.draw(
    '<div class="head"><h2>Complaints by department</h2><div class="key"><span><i class="u"></i>High priority, waiting</span>'
    f'<span><i class="w"></i>Waiting for review</span><span><i></i>Department decided</span>{scale}</div></div>'
    f'<div class="rack">{"".join(rack)}</div>'
)

if total == 0:
    ui.stop()

left, right = st.columns([3, 2], gap="large")
with left:
    with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
        ui.draw("<h2>Received and resolved</h2>")
        step = st.segmented_control("Period", ["Daily", "Weekly"], default="Daily", required=True, key="trend_step",
                                    label_visibility="collapsed")
    counted = volume(data, weekly=step == "Weekly", last=14 if step == "Daily" else 12)
    st.altair_chart(
        alt.Chart(counted).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
            x=alt.X("Period:O", sort=None, title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
            xOffset=alt.XOffset("Kind:N", sort=["Received", "Resolved"]),
            y=alt.Y("Complaints:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d")),
            color=alt.Color("Kind:N", sort=["Received", "Resolved"], title=None, legend=alt.Legend(orient="top")),
            tooltip=["Period", "Kind", "Complaints"]).properties(height=300),
        alt=f"Complaints received and resolved, {step.lower()}")

with right:
    @st.fragment(run_every=REFRESH)
    def activity():
        names = user_names()
        ui.draw("<h2>Live activity</h2>" + ("".join(
            f'<div class="feed"><span class="mute">{when}</span><span class="tag {color}">{escape(event)}</span>'
            f'<b>{ticket_code(number)}</b><span class="mute who">{escape(names.get(who, who) if who else "")}</span></div>'
            for when, color, event, number, who in recent_activity(9)) or '<p class="mute">Nothing yet.</p>'))

    activity()

latest = data[urgent].head(5)
ui.draw("<h2>Latest high-priority complaints</h2>" + ("".join(
    f'<div class="row"><span class="mute">{ticket_code(row["id"])}</span><p>{escape(shorten(row["complaint"], 160, placeholder="..."))}</p>'
    f'<span>{escape(short(effective_category(row) or first_category(row["category"])))}</span>'
    + ui.word_tag("urg" if row["overdue"] else "ok" if row["case_status"] in ("Resolved", "Closed") else "wait",
                  "Overdue" if row["overdue"] else row["case_status"]) + "</div>"
    for row in latest.to_dict("records")
) or '<p class="mute">None so far.</p>'))
