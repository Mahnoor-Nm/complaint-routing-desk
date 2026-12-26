"""
SQLite storage for analysed complaints, so results survive a restart.

Version 2 adds: router confidence, the ML second opinion, and review
fields (a reviewer can confirm or correct a category). Older
databases are upgraded in place by adding the missing columns; no
existing rows are deleted or changed.

Version 3 adds the case fields (status, priority, agent, response target),
staff notes, user accounts, settings and an audit log. cases.py, accounts.py
and the pages use them.

Every function takes an optional database path (tests use a
temporary file instead of the real complaints.db).
"""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pandas as pd


# The tests set RESOLVEIQ_DB, so they never touch the real data.
DATABASE_PATH = os.environ.get("RESOLVEIQ_DB") or "complaints.db"

# Columns added in version 2: name -> SQL type.
NEW_COLUMNS = {
    "confidence": "REAL",
    "ml_category": "TEXT",
    "ml_confidence": "REAL",
    "review_status": "TEXT",      # 'pending', 'confirmed', 'corrected' or NULL
    "final_category": "TEXT",     # category after review (or the automatic one)
    "reviewed_at": "TEXT",
    "router_version": "TEXT",
    # Version 3: the work done on a complaint after it was analysed
    "case_status": "TEXT",        # one of cases.STATUSES
    "priority": "TEXT",           # 'High' or 'Normal': the detector's, or changed by staff
    "agent": "TEXT",              # username of the person working on it
    "response_due_at": "TEXT",    # NULL for complaints saved before targets existed
    "first_response_at": "TEXT",
    "resolved_at": "TEXT",
    "closed_at": "TEXT",
    "duplicate_of": "INTEGER",
    "created_by": "TEXT",
}

TABLES = """
    CREATE TABLE IF NOT EXISTS notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        complaint_id INTEGER NOT NULL,
        author TEXT NOT NULL,
        body TEXT NOT NULL,
        at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        role TEXT NOT NULL,           -- 'admin' or 'agent'
        password TEXT NOT NULL,       -- salted scrypt hash, never the password
        active INTEGER NOT NULL DEFAULT 1,
        failed_logins INTEGER NOT NULL DEFAULT 0,
        locked_until TEXT,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at TEXT NOT NULL,
        username TEXT NOT NULL,
        action TEXT NOT NULL,
        complaint_id INTEGER,
        detail TEXT
    );
    -- Complaints made in the customer chat. The tracking code is stored as a hash.
    CREATE TABLE IF NOT EXISTS chats (complaint_id INTEGER PRIMARY KEY, code TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        complaint_id INTEGER NOT NULL,
        author TEXT,                  -- username of the staff member, or NULL for the customer
        body TEXT NOT NULL,
        at TEXT NOT NULL
    );
    -- Audit entries can be added, but not changed or removed.
    CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'The audit log cannot be changed.'); END;
    CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'The audit log cannot be changed.'); END;
"""

# Demonstration response targets in minutes. An admin can change them (Settings page).
DEFAULT_SETTINGS = {"target_high": 30, "target_normal": 24 * 60}

CHAT_USER = "customer chat"   # who saved a complaint made in the chat; usernames cannot contain a space

REVIEW_STATUSES = ("review", "tie", "unassigned")
TIE_SEPARATOR = " | "


def first_category(stored):
    """First (suggested) category from a stored category value."""
    return stored.split(TIE_SEPARATOR)[0] if isinstance(stored, str) and stored else None


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def minutes_after(moment, minutes):
    start = datetime.strptime(moment, "%Y-%m-%d %H:%M:%S")
    return (start + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


def audit(connection, username, action, complaint_id=None, detail=None):
    """Add one audit entry inside the caller's transaction."""
    connection.execute("INSERT INTO audit_log (at, username, action, complaint_id, detail) VALUES (?, ?, ?, ?, ?)",
                       (now(), username or "system", action, complaint_id, detail))


def read_settings(connection):
    stored = dict(connection.execute("SELECT name, value FROM settings").fetchall())
    return {name: int(stored.get(name, default)) for name, default in DEFAULT_SETTINGS.items()}


def response_due(connection, received_at, priority):
    settings = read_settings(connection)
    return minutes_after(received_at, settings["target_high" if priority == "High" else "target_normal"])


def get_connection(path=DATABASE_PATH):
    return sqlite3.connect(path)


def initialize_database(path=DATABASE_PATH):
    with closing(get_connection(path)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS complaints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint TEXT NOT NULL,
                status TEXT,
                category TEXT,
                urgency TEXT,
                urgency_matches TEXT,
                scores TEXT,
                matched_keywords TEXT,
                created_at TEXT
            )
        """)
        existing = {row[1] for row in connection.execute("PRAGMA table_info(complaints)")}
        for name, sql_type in NEW_COLUMNS.items():
            if name not in existing:
                connection.execute(f"ALTER TABLE complaints ADD COLUMN {name} {sql_type}")
        # Rows saved by the version 1 app that still need a decision go
        # into the review queue (nothing else about them is changed).
        connection.execute("""
            UPDATE complaints SET review_status = 'pending'
            WHERE review_status IS NULL AND router_version IS NULL
              AND status IN ('review', 'tie', 'unassigned')
        """)
        connection.executescript(TABLES)
        # Complaints saved before version 3 get a starting status and priority.
        connection.execute("""
            UPDATE complaints
            SET case_status = CASE WHEN review_status = 'pending' THEN 'In Review' ELSE 'New' END,
                priority = COALESCE(priority, urgency)
            WHERE case_status IS NULL
        """)


def save_complaint(complaint, result, urgency, urgency_matches,
                   path=DATABASE_PATH, ml_result=None, router_version="v2", created_by=None):
    """Save one analysed complaint. Returns the new row id."""
    category = result["category"]
    if isinstance(category, list):
        # " | " because category names themselves contain commas
        category = TIE_SEPARATOR.join(category)

    needs_review = result["status"] in REVIEW_STATUSES
    final_category = None if needs_review else category

    received_at = now()
    with closing(get_connection(path)) as connection, connection:
        cursor = connection.execute("""
            INSERT INTO complaints (
                complaint, status, category, urgency, urgency_matches,
                scores, matched_keywords, created_at,
                confidence, ml_category, ml_confidence,
                review_status, final_category, router_version,
                case_status, priority, response_due_at, created_by
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            complaint,
            result["status"],
            category,
            urgency,
            json.dumps(urgency_matches),
            json.dumps(result["scores"]),
            json.dumps(result["matched_keywords"]),
            received_at,
            result.get("confidence"),
            ml_result["category"] if ml_result else None,
            ml_result["confidence"] if ml_result else None,
            "pending" if needs_review else None,
            final_category,
            router_version,
            "In Review" if needs_review else "New",
            urgency,
            response_due(connection, received_at, urgency),
            created_by,
        ))
        audit(connection, created_by, "Complaint received", cursor.lastrowid,
              f"{urgency} priority, {'needs review' if needs_review else 'routed automatically'}")
        return cursor.lastrowid


def load_history(path=DATABASE_PATH):
    with closing(get_connection(path)) as connection, connection:
        return pd.read_sql_query("""
            SELECT
                id, complaint, status, category, urgency, urgency_matches,
                created_at, confidence, ml_category, ml_confidence,
                review_status, final_category, reviewed_at, router_version,
                scores, matched_keywords, case_status, priority, agent, response_due_at,
                first_response_at, resolved_at, closed_at, duplicate_of, created_by
            FROM complaints
            ORDER BY id DESC
        """, connection)


def load_review_queue(path=DATABASE_PATH):
    history = load_history(path)
    return history[history["review_status"] == "pending"]


def resolve_review(complaint_id, final_category, path=DATABASE_PATH):
    """Record a reviewer's decision. 'confirmed' if it matches the
    router's suggestion, otherwise 'corrected'."""
    if not final_category:
        raise ValueError("A final category is required.")
    with closing(get_connection(path)) as connection, connection:
        row = connection.execute(
            "SELECT category FROM complaints WHERE id = ?", (complaint_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"No complaint with id {complaint_id}.")
        status = "confirmed" if final_category == first_category(row[0]) else "corrected"
        connection.execute("""
            UPDATE complaints
            SET final_category = ?, review_status = ?, reviewed_at = ?
            WHERE id = ?
        """, (final_category, status, now(), complaint_id))
    return status
