"""
Zendesk tickets for saved complaints: queue, retries and activity log.

When a ticket is made (only while Zendesk is connected):
  - routed complaints and High priority complaints: straight away
  - other uncertain complaints: after a person decides in the review queue
  - High priority complaints reviewed later: the decision is added to the
    ticket as an internal note
  - complaints saved before Zendesk was connected: when a person reviews
    them, or when chosen by hand on the Integrations page

One complaint never gets two tickets in one account:
  - the table allows one row per complaint and account
  - a row is claimed before it is sent, so two pages cannot send it together
  - a repeat first looks for the ticket by its external id, and sends the
    same content with the same idempotency key
"""

import json
import logging
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime, timedelta

import pandas as pd

from database import CHAT_USER, DATABASE_PATH, TIE_SEPARATOR, get_connection, now
from privacy import mask
from zendesk import ZendeskError, get_client, load_settings


RETRY_MINUTES = (1, 5, 15, 60)   # wait after the 1st, 2nd, 3rd and 4th failed try
MAX_ATTEMPTS = len(RETRY_MINUTES) + 1
CLAIM_MINUTES = 5                # after this, a claim left by a closed app is free again
WORKER_SECONDS = 20

TAG_NAMES = {
    "Checking or savings account": "checking_savings",
    "Credit card or prepaid card": "credit_prepaid_card",
    "Credit reporting, credit repair services, or other personal consumer reports": "credit_reporting",
    "Debt collection": "debt_collection",
    "Money transfer, virtual currency, or money service": "money_transfer",
    "Mortgage": "mortgage",
    "Payday loan, title loan, or personal loan": "payday_personal_loan",
    "Student loan": "student_loan",
    "Vehicle loan or lease": "vehicle_loan_lease",
}


def connect(path):
    connection = get_connection(path)
    connection.row_factory = sqlite3.Row
    return closing(connection)


def initialize_tickets(path=DATABASE_PATH):
    with connect(path) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS zendesk_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id INTEGER NOT NULL,
                account TEXT NOT NULL,
                external_id TEXT NOT NULL UNIQUE,
                content TEXT NOT NULL,       -- the ticket exactly as sent (JSON)
                status TEXT NOT NULL,        -- 'waiting', 'sending', 'created' or 'failed'
                ticket_id INTEGER,           -- given by Zendesk
                link TEXT,
                note TEXT,                   -- review decision not yet added to the ticket
                attempts INTEGER NOT NULL DEFAULT 0,
                first_sent_at TEXT,
                claimed_at TEXT,
                next_attempt_at TEXT,
                last_error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (complaint_id, account)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS integration_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                at TEXT NOT NULL,
                account TEXT NOT NULL,
                complaint_id INTEGER,
                event TEXT NOT NULL,
                result TEXT NOT NULL,        -- 'ok', 'retry' or 'failed'
                detail TEXT
            )
        """)


def log(db, account, complaint_id, event, result="ok", detail=None):
    db.execute("INSERT INTO integration_log (at, account, complaint_id, event, result, detail) "
               "VALUES (?, ?, ?, ?, ?, ?)", (now(), account, complaint_id, event, result, detail))


def later(minutes=0, seconds=0):
    return (datetime.now() + timedelta(minutes=minutes, seconds=seconds)).strftime("%Y-%m-%d %H:%M:%S")


# ---------------- What a ticket says ----------------

def priority_of(row):
    """The priority set by staff, or the detector's if nobody changed it."""
    return row["priority"] or row["urgency"]


def ticket_content(row):
    """Build the ticket from one saved complaint (a row of `complaints`)."""
    suggestions = [name for name in (row["category"] or "").split(TIE_SEPARATOR) if name]
    keywords = json.loads(row["matched_keywords"] or "{}")
    urgent_phrases = json.loads(row["urgency_matches"] or "[]")
    high = priority_of(row) == "High"
    complaint = mask(row["complaint"])

    if row["final_category"]:
        category = heading = row["final_category"]
        how = {"confirmed": "confirmed by a reviewer", "corrected": "corrected by a reviewer"}.get(
            row["review_status"], "routed automatically")
        department = f"{category} ({how})"
        evidence = keywords.get(category, [])
        tags = [TAG_NAMES[category]] if category in TAG_NAMES else []
    else:
        heading = "Department not decided"
        department = (f"Not decided yet. Suggested: {' or '.join(suggestions)}" if suggestions
                      else "Not decided yet. Too little evidence for any category")
        # Unassigned: show the strongest evidence, as the app's routing slip does.
        scores = json.loads(row["scores"] or "{}")
        strongest = suggestions[0] if suggestions else max(scores, key=scores.get, default=None)
        evidence = keywords.get(strongest, [])
        tags = ["needs_review"]

    if row["created_by"] == CHAT_USER:
        tags.append("customer_chat")

    lines = [complaint, "", "--- ResolveIQ analysis ---", f"Department: {department}"]
    if row["confidence"] is not None:
        lines.append(f"Router confidence: {row['confidence']:.0%}")
    label = "Deciding keywords" if row["category"] else "Strongest keywords, still too weak"
    lines.append(f"{label}: {', '.join(evidence[:8]) or 'none'}")
    lines.append(f"Priority: {'High' if high else 'Normal'}"
                 + (f" (found: {', '.join(urgent_phrases)})" if urgent_phrases else ""))
    lines.append(f"ResolveIQ complaint #{row['id']}, received {row['created_at']}")

    excerpt = " ".join(complaint.split())
    excerpt = excerpt if len(excerpt) <= 70 else excerpt[:67] + "..."
    return {
        "subject": f"{'[High] ' if high else ''}{heading}: {excerpt}",
        # An internal note: the app has no customer address, so nobody is emailed.
        "comment": {"body": "\n".join(lines), "public": False},
        "priority": "high" if high else "normal",
        "tags": ["resolveiq", "high_priority" if high else "normal_priority", *tags],
    }


# ---------------- Queue ----------------

def should_send(row):
    return bool(row["final_category"]) or priority_of(row) == "High"


def submit(complaint_id, path=DATABASE_PATH, by_hand=False):
    """Queue the ticket for a complaint, or the review decision if it already
    has one, and send it now. Does nothing if Zendesk is not connected.
    A Zendesk problem is stored, not raised (see load_ticket)."""
    settings, _ = load_settings()
    if settings is None:
        return
    with connect(path) as db, db:
        complaint = db.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        if complaint is None or complaint["status"] == "empty" or not (by_hand or should_send(complaint)):
            return
        external_id = f"resolveiq-{uuid.uuid4()}"
        content = {**ticket_content(complaint), "external_id": external_id}
        added = db.execute("""
            INSERT OR IGNORE INTO zendesk_tickets
                (complaint_id, account, external_id, content, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'waiting', ?, ?)
        """, (complaint_id, settings.account, external_id, json.dumps(content), now(), now())).rowcount
        if not added and not by_hand and complaint["review_status"] in ("confirmed", "corrected"):
            note = (f"ResolveIQ review: the department is {complaint['final_category']} "
                    f"({complaint['review_status']} by a reviewer).")
            # A row being sent right now picks the note up itself.
            db.execute("""
                UPDATE zendesk_tickets
                SET note = ?, attempts = 0, next_attempt_at = NULL, updated_at = ?,
                    status = CASE WHEN status = 'sending' THEN status ELSE 'waiting' END
                WHERE complaint_id = ? AND account = ?
            """, (note, now(), complaint_id, settings.account))
        row_id = db.execute("SELECT id FROM zendesk_tickets WHERE complaint_id = ? AND account = ?",
                            (complaint_id, settings.account)).fetchone()["id"]
    deliver(row_id, settings, path)


def claim(row_id, path):
    """Reserve one waiting row. Returns it as it was before, or None."""
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM zendesk_tickets WHERE id = ?", (row_id,)).fetchone()
        free = row and (row["status"] == "waiting" or (
            row["status"] == "sending" and row["claimed_at"] < later(minutes=-CLAIM_MINUTES)))
        if not free:
            return None
        db.execute("""
            UPDATE zendesk_tickets
            SET status = 'sending', claimed_at = ?, attempts = attempts + 1,
                first_sent_at = COALESCE(first_sent_at, ?), updated_at = ?
            WHERE id = ?
        """, (now(), now(), now(), row_id))
        return row


def deliver(row_id, settings, path=DATABASE_PATH):
    """Send one waiting row to Zendesk and store what happened."""
    row = claim(row_id, path)
    if row is None:
        return
    client, account, complaint_id = get_client(settings), settings.account, row["complaint_id"]
    event = "Create ticket"
    try:
        ticket_id = row["ticket_id"]
        if ticket_id is None:
            # An earlier try may have worked without us getting the answer.
            ticket_id = client.find_ticket(row["external_id"]) if row["first_sent_at"] else None
            found = ticket_id is not None
            if not found:
                ticket_id = client.create_ticket(json.loads(row["content"]), row["external_id"])
            with connect(path) as db, db:
                db.execute("UPDATE zendesk_tickets SET ticket_id = ?, link = ? WHERE id = ?",
                           (ticket_id, settings.ticket_link(ticket_id), row_id))
                log(db, account, complaint_id, event, detail=f"Ticket #{ticket_id}"
                    + (" was already there from an earlier try" if found else ""))

        event = "Add review decision"
        with connect(path) as db:
            note = db.execute("SELECT note FROM zendesk_tickets WHERE id = ?", (row_id,)).fetchone()["note"]
        if note:
            client.add_note(ticket_id, note)
        with connect(path) as db, db:
            if note:
                db.execute("UPDATE zendesk_tickets SET note = NULL WHERE id = ? AND note = ?", (row_id, note))
                log(db, account, complaint_id, event, detail=f"Ticket #{ticket_id}")
            # A note that arrived in the meantime keeps the row waiting.
            db.execute("""
                UPDATE zendesk_tickets
                SET status = CASE WHEN note IS NULL THEN 'created' ELSE 'waiting' END,
                    last_error = NULL, next_attempt_at = NULL, updated_at = ?
                WHERE id = ?
            """, (now(), row_id))
    except ZendeskError as error:
        attempts = row["attempts"] + 1
        again = error.retry and attempts < MAX_ATTEMPTS
        next_time = None
        if again:
            next_time = later(seconds=max(RETRY_MINUTES[attempts - 1] * 60, error.wait or 0))
        with connect(path) as db, db:
            db.execute("""
                UPDATE zendesk_tickets
                SET status = ?, last_error = ?, next_attempt_at = ?, updated_at = ? WHERE id = ?
            """, ("waiting" if again else "failed", str(error), next_time, now(), row_id))
            log(db, account, complaint_id, event, "retry" if again else "failed", str(error))


def deliver_due(settings, path=DATABASE_PATH):
    """Send every row of this account whose waiting time is over."""
    with connect(path) as db:
        due = db.execute("""
            SELECT id FROM zendesk_tickets
            WHERE account = ? AND (
                (status = 'waiting' AND (next_attempt_at IS NULL OR next_attempt_at <= ?))
                OR (status = 'sending' AND claimed_at < ?))
            ORDER BY id
        """, (settings.account, now(), later(minutes=-CLAIM_MINUTES))).fetchall()
    for row in due:
        deliver(row["id"], settings, path)


def retry_now(settings, path=DATABASE_PATH):
    """The Retry button: waiting and failed rows get a fresh set of tries."""
    with connect(path) as db, db:
        db.execute("""
            UPDATE zendesk_tickets
            SET status = 'waiting', attempts = 0, next_attempt_at = NULL, updated_at = ?
            WHERE account = ? AND status IN ('waiting', 'failed')
        """, (now(), settings.account))
    deliver_due(settings, path)


def check_connection(settings, path=DATABASE_PATH):
    """Test the sign-in. Returns None if it works, otherwise the problem."""
    try:
        get_client(settings).check()
        problem = None
    except ZendeskError as error:
        problem = str(error)
    with connect(path) as db, db:
        log(db, settings.account, None, "Check connection", "failed" if problem else "ok", problem)
    return problem


def run_worker(path=DATABASE_PATH):
    """Background loop for automatic retries while the app is running."""
    while True:
        time.sleep(WORKER_SECONDS)
        try:
            settings, _ = load_settings()
            if settings:
                deliver_due(settings, path)
        except Exception:   # one bad round must not end the retries
            logging.getLogger(__name__).exception("Automatic retry failed")


# ---------------- Reading ----------------

def load_tickets(account=None, path=DATABASE_PATH):
    """Ticket rows, newest first; only one account's if given."""
    with connect(path) as db:
        return pd.read_sql_query("""
            SELECT complaint_id, account, ticket_id, external_id, link, status, note, attempts, last_error,
                   next_attempt_at, created_at, updated_at
            FROM zendesk_tickets WHERE ? IS NULL OR account = ? ORDER BY id DESC
        """, db, params=(account, account), dtype={"ticket_id": "Int64"})


def load_ticket(complaint_id, account=None, path=DATABASE_PATH):
    """The newest ticket row of one complaint as a dict, or None."""
    with connect(path) as db:
        row = db.execute("""
            SELECT * FROM zendesk_tickets WHERE complaint_id = ? AND (? IS NULL OR account = ?)
            ORDER BY id DESC LIMIT 1
        """, (int(complaint_id), account, account)).fetchone()
    return dict(row) if row else None


def load_log(limit=200, path=DATABASE_PATH):
    with connect(path) as db:
        return pd.read_sql_query("SELECT at, event, complaint_id, result, detail, account "
                                 "FROM integration_log ORDER BY id DESC LIMIT ?", db, params=(limit,),
                                 dtype={"complaint_id": "Int64"})
