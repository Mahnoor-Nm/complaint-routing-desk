from html import escape
from textwrap import shorten

import pandas as pd
import streamlit as st

import ui_design as ui
from database import first_category
from ui_shared import CATEGORIES, effective_category, history, short


SLIPS_PER_TRAY = 24   # above this, one slip stands for several complaints

data = history()
total = len(data)
pending = data["review_status"] == "pending"
urgent = data["urgency"] == "High"
waiting, urgent_waiting = int(pending.sum()), int((pending & urgent).sum())

if total == 0:
    heading, text = "The desk is clear", "Analyze a complaint and it will be sorted into the rack below."
elif waiting == 0:
    heading, text = "Nothing is waiting for a person", "Every complaint has a category."
else:
    heading = f"{waiting} complaint{' is' if waiting == 1 else 's are'} waiting for a person"
    text = (f"{urgent_waiting} of them {'is' if urgent_waiting == 1 else 'are'} urgent. Start there in the review queue."
            if urgent_waiting else "None of them are urgent.")

both = data.dropna(subset=["ml_category"])
both = both[both["status"] != "empty"]
figures = [
    (total, "received"),
    (f"{(data['status'] == 'assigned').mean():.0%}" if total else "—", "auto-routed"),
    (int(urgent.sum()), "high urgency"),
    (f"{(both['ml_category'] == both['category'].map(first_category)).mean():.0%}" if len(both) else "—",
     "ML agrees"),
]
ui.draw(
    f'<div class="band"><div><h1>{heading}</h1><p>{text}</p></div><div class="figs">'
    + "".join(f"<div><b>{value}</b><span>{label}</span></div>" for value, label in figures) + "</div></div>"
)
if total == 0 or waiting:
    st.page_link(*(("app_pages/analyze.py",) if total == 0 else ("app_pages/review.py",)),
                 label="Analyze a complaint" if total == 0 else "Open the review queue",
                 icon=":material/arrow_forward:")

# Waiting complaints sit in the tray of the router's suggestion until reviewed.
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
    '<div class="head"><h2>The sorting rack</h2><div class="key"><span><i class="u"></i>Urgent, waiting</span>'
    f'<span><i class="w"></i>Waiting for review</span><span><i></i>Settled</span>{scale}</div></div>'
    f'<div class="rack">{"".join(rack)}</div>'
)

if total == 0:
    ui.stop()

left, right = st.columns(2, gap="large")
with left:
    outcomes = data["status"].map(lambda s: ui.stamp_of(s)[1]).value_counts()
    ui.draw('<h2>Router decisions</h2><p class="mute">Before any review.</p><div class="dark">'
            + ui.bars(outcomes.items(), total, "{:.0f}") + "</div>")
with right:
    ui.draw("<h2>Complaints per day</h2>")
    daily = pd.to_datetime(data["created_at"]).dt.date.value_counts().sort_index().tail(14)
    daily = pd.DataFrame({"Date": [day.strftime("%d %b") for day in daily.index], "Complaints": daily.values})
    st.bar_chart(daily, x="Date", y="Complaints", sort=False, height=220, alt="Complaints received per day")

latest = data[urgent].head(5)
ui.draw("<h2>Latest urgent complaints</h2>" + ("".join(
    f'<div class="row"><span class="mute">#{row["id"]}</span><p>{escape(shorten(row["complaint"], 160, placeholder="..."))}</p>'
    f'<span>{escape(short(effective_category(row) or first_category(row["category"])))}</span>'
    + (ui.tag(row["status"]) if row["review_status"] in (None, "pending")
       else '<span class="tag ok">Reviewed</span>') + "</div>"
    for row in latest.astype(object).where(latest.notna(), None).to_dict("records")
) or '<p class="mute">None so far.</p>'))
