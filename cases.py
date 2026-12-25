"""
Work on saved complaints: status, assignment, priority, notes, response targets
and the audit trail. Routing and urgency are decided before this, in router.py
and urgency.py; nothing here changes what they decided.

Statuses:
    In Review    the department is not decided yet (Review queue)
    New          the department is known, nobody is working on it
    Assigned     given to an agent
    In Progress  work has started (this counts as the first response)
    Resolved     solved
    Closed       finished, or a duplicate of another complaint
"""

import sqlite3
from contextlib import closing
from datetime import datetime

import pandas as pd

from database import (DATABASE_PATH, DEFAULT_SETTINGS, audit, get_connection, load_history, now, read_settings,
                      resolve_review, response_due)
from privacy import mask


STATUSES = ("New", "In Review", "Assigned", "In Progress", "Resolved", "Closed")
OPEN = ("New", "In Review", "Assigned", "In Progress")

# Changes a person can choose. Assigning and reviewing move the other statuses.
NEXT = {
    "New": ("In Progress", "Resolved"),
    "In Review": (),
    "Assigned": ("In Progress", "Resolved"),
    "In Progress": ("Resolved",),
    "Resolved": ("Closed", "In Progress"),
    "Closed": ("In Progress",),
}


class CaseError(ValueError):
    """A problem to show to the user."""


def connect(path):
    connection = get_connection(path)
    connection.row_factory = sqlite3.Row
    return closing(connection)


def ticket_code(complaint_id):
    """The ID shown to people: RIQ-0007."""
    return f"RIQ-{int(complaint_id):04d}"


def overdue_mask(cases, at=None):
    """True for open complaints whose response target passed without a response."""
    return (cases["response_due_at"].notna() & cases["first_response_at"].isna()
            & cases["case_status"].isin(OPEN) & (cases["response_due_at"].fillna("") < (at or now())))


def load_cases(path=DATABASE_PATH):
    """All complaints, newest first, with sensitive details masked and an `overdue` column."""
    cases = load_history(path)
    cases["complaint"] = cases["complaint"].map(mask)
    cases["overdue"] = overdue_mask(cases).astype(bool)
    return cases


def get_case(db, complaint_id):
    row = db.execute("SELECT * FROM complaints WHERE id = ?", (int(complaint_id),)).fetchone()
    if row is None:
        raise CaseError(f"There is no complaint {ticket_code(complaint_id)}.")
    return row


def set_status(complaint_id, status, by, path=DATABASE_PATH):
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        case = get_case(db, complaint_id)
        old = case["case_status"]
        if old == "In Review":
            raise CaseError("Decide the department in the review queue first.")
        if status not in NEXT[old]:
            raise CaseError(f"A complaint that is {old} cannot become {status}.")
        at = now()
        db.execute("""
            UPDATE complaints SET case_status = ?, agent = COALESCE(agent, ?),
                first_response_at = COALESCE(first_response_at, ?),
                resolved_at = CASE ? WHEN 'Resolved' THEN ? WHEN 'In Progress' THEN NULL ELSE resolved_at END,
                closed_at = CASE ? WHEN 'Closed' THEN ? ELSE NULL END,
                duplicate_of = CASE ? WHEN 'In Progress' THEN NULL ELSE duplicate_of END
            WHERE id = ?
        """, (status, by, at, status, at, status, at, status, complaint_id))
        audit(db, by, "Reopened" if old in ("Resolved", "Closed") and status == "In Progress"
              else f"Status: {status}", complaint_id, f"was {old}")


def assign(complaint_id, agent, by, path=DATABASE_PATH):
    """Give the complaint to an agent, or to nobody (None)."""
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        case = get_case(db, complaint_id)
        if case["agent"] == agent:
            return
        if case["case_status"] not in OPEN:
            raise CaseError("Reopen the complaint before assigning it.")
        if agent and not db.execute("SELECT 1 FROM users WHERE username = ? AND active = 1", (agent,)).fetchone():
            raise CaseError("This user does not exist or is switched off.")
        if not agent and case["case_status"] == "In Progress":
            raise CaseError("Work has started. Give it to another agent instead.")
        status = case["case_status"]
        if status in ("New", "Assigned"):
            status = "Assigned" if agent else "New"
        db.execute("UPDATE complaints SET agent = ?, case_status = ? WHERE id = ?", (agent, status, complaint_id))
        audit(db, by, "Assigned" if agent else "Unassigned", complaint_id,
              f"to {agent}" if agent else f"was {case['agent']}")


def set_priority(complaint_id, priority, by, path=DATABASE_PATH):
    """Correct the priority by hand. The detector's own result stays in `urgency`."""
    if priority not in ("High", "Normal"):
        raise CaseError("Unknown priority.")
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        case = get_case(db, complaint_id)
        if case["priority"] == priority:
            return
        # Complaints from before targets existed stay without one.
        due = response_due(db, case["created_at"], priority) if case["response_due_at"] else None
        db.execute("UPDATE complaints SET priority = ?, response_due_at = ? WHERE id = ?",
                   (priority, due, complaint_id))
        audit(db, by, f"Priority: {priority}", complaint_id, f"was {case['priority']}")


def decide_department(complaint_id, category, by, path=DATABASE_PATH):
    """Save a review decision. Returns 'confirmed' or 'corrected'."""
    with connect(path) as db:
        if get_case(db, complaint_id)["review_status"] != "pending":
            raise CaseError("Someone else has already reviewed this complaint.")
    outcome = resolve_review(complaint_id, category, path=path)
    with connect(path) as db, db:
        db.execute("""
            UPDATE complaints SET case_status = CASE WHEN agent IS NULL THEN 'New' ELSE 'Assigned' END
            WHERE id = ? AND case_status = 'In Review'
        """, (complaint_id,))
        audit(db, by, "Reviewed", complaint_id, f"{outcome}: {category}")
    return outcome


def mark_duplicate(complaint_id, original_id, by, path=DATABASE_PATH):
    """Close a complaint that describes the same problem as another one."""
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        case, original = get_case(db, complaint_id), get_case(db, original_id)
        if case["id"] == original["id"] or original["duplicate_of"]:
            raise CaseError("Choose the original complaint, not another duplicate.")
        if db.execute("SELECT 1 FROM complaints WHERE duplicate_of = ?", (complaint_id,)).fetchone():
            raise CaseError("Other complaints are linked to this one, so it is the original.")
        if case["case_status"] not in OPEN:
            raise CaseError("This complaint is already finished.")
        db.execute("""
            UPDATE complaints SET duplicate_of = ?, case_status = 'Closed', closed_at = ?,
                review_status = CASE WHEN review_status = 'pending' THEN NULL ELSE review_status END
            WHERE id = ?
        """, (original_id, now(), complaint_id))
        audit(db, by, "Marked as duplicate", complaint_id, f"of {ticket_code(original_id)}")


def add_note(complaint_id, body, by, path=DATABASE_PATH):
    body = mask(body.strip())
    if not body:
        raise CaseError("The note is empty.")
    with connect(path) as db, db:
        get_case(db, complaint_id)
        db.execute("INSERT INTO notes (complaint_id, author, body, at) VALUES (?, ?, ?, ?)",
                   (complaint_id, by, body, now()))
        audit(db, by, "Note added", complaint_id)


def load_notes(complaint_id, path=DATABASE_PATH):
    with connect(path) as db:
        return [dict(row) for row in db.execute(
            "SELECT author, body, at FROM notes WHERE complaint_id = ? ORDER BY id DESC", (int(complaint_id),))]


def record(by, action, complaint_id=None, detail=None, path=DATABASE_PATH):
    """An audit entry for something that happened outside this file."""
    with connect(path) as db, db:
        audit(db, by, action, complaint_id, detail)


def load_audit(complaint_id=None, limit=1000, path=DATABASE_PATH):
    with connect(path) as db:
        return pd.read_sql_query("""
            SELECT id, at, username, action, complaint_id, detail FROM audit_log
            WHERE ? IS NULL OR complaint_id = ? ORDER BY id DESC LIMIT ?
        """, db, params=(complaint_id, complaint_id, limit), dtype={"complaint_id": "Int64"})


def load_settings(path=DATABASE_PATH):
    with connect(path) as db:
        return read_settings(db)


def save_settings(values, by, path=DATABASE_PATH):
    """Change the response targets (minutes). They apply to complaints received from now on."""
    if set(values) != set(DEFAULT_SETTINGS) or any(int(v) < 1 for v in values.values()):
        raise CaseError("A target needs at least one minute.")
    with connect(path) as db, db:
        for name, value in values.items():
            db.execute("INSERT INTO settings (name, value) VALUES (?, ?) "
                       "ON CONFLICT (name) DO UPDATE SET value = excluded.value", (name, str(int(value))))
        audit(db, by, "Targets changed",
              detail=f"High {values['target_high']} min, Normal {values['target_normal']} min")


def duration(minutes):
    """Minutes in words: '45 min', '3 h 20 min', '2 d 4 h'."""
    minutes = int(minutes)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 24 * 60:
        return f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")
    hours = minutes // 60
    return f"{hours // 24} d" + (f" {hours % 24} h" if hours % 24 else "")


def target_state(case):
    """How a complaint stands against its response target: (color class, words)."""
    due, answered = case["response_due_at"], case["first_response_at"]
    if not isinstance(due, str):
        return "none", "No target"
    if isinstance(answered, str):
        return ("ok", "Responded in time") if answered <= due else ("wait", "Responded late")
    if case["case_status"] not in OPEN:
        return "none", "No response needed"
    left = (datetime.strptime(due, "%Y-%m-%d %H:%M:%S") - datetime.now()).total_seconds() / 60
    return ("urg", f"Overdue by {duration(-left)}") if left < 0 else ("wait", f"{duration(left)} left")


def summary(cases):
    """The key numbers for the dashboard, the analytics page and the reports."""
    done = cases[cases["resolved_at"].notna()]
    minutes = (pd.to_datetime(done["resolved_at"]) - pd.to_datetime(done["created_at"])).dt.total_seconds() / 60
    targeted = cases[cases["response_due_at"].notna()]
    answered = targeted[targeted["first_response_at"].notna()]
    in_time = int((answered["first_response_at"] <= answered["response_due_at"]).sum())
    judged = len(answered) + int(targeted["overdue"].sum())   # still inside the target: not judged yet
    is_open = cases["case_status"].isin(OPEN)
    return {
        "total": len(cases),
        "high": int((cases["priority"] == "High").sum()),
        "high_open": int(((cases["priority"] == "High") & is_open).sum()),
        "review": int((cases["review_status"] == "pending").sum()),
        "auto": int((cases["status"] == "assigned").sum()),
        "resolved": len(done),
        "open": int(is_open.sum()),
        "overdue": int(cases["overdue"].sum()),
        "resolution_minutes": minutes.mean() if len(done) else None,
        "target_met": in_time / judged if judged else None,
    }
