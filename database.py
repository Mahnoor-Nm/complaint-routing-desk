"""
SQLite storage for analysed complaints, so results survive a restart.

Version 2 adds: router confidence, the ML second opinion, and review
fields (a reviewer can confirm or correct a category). Older
databases are upgraded in place by adding the missing columns; no
existing rows are deleted or changed.

Every function takes an optional database path (tests use a
temporary file instead of the real complaints.db).
"""

import json
import sqlite3
from datetime import datetime

import pandas as pd


DATABASE_PATH = "complaints.db"

# Columns added in version 2: name -> SQL type.
NEW_COLUMNS = {
    "confidence": "REAL",
    "ml_category": "TEXT",
    "ml_confidence": "REAL",
    "review_status": "TEXT",      # 'pending', 'confirmed', 'corrected' or NULL
    "final_category": "TEXT",     # category after review (or the automatic one)
    "reviewed_at": "TEXT",
    "router_version": "TEXT",
}

REVIEW_STATUSES = ("review", "tie", "unassigned")
TIE_SEPARATOR = " | "


def first_category(stored):
    """First (suggested) category from a stored category value."""
    return stored.split(TIE_SEPARATOR)[0] if isinstance(stored, str) and stored else None


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_connection(path=DATABASE_PATH):
    return sqlite3.connect(path)


def initialize_database(path=DATABASE_PATH):
    with get_connection(path) as connection:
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


def save_complaint(complaint, result, urgency, urgency_matches,
                   path=DATABASE_PATH, ml_result=None, router_version="v2"):
    """Save one analysed complaint. Returns the new row id."""
    category = result["category"]
    if isinstance(category, list):
        # " | " because category names themselves contain commas
        category = TIE_SEPARATOR.join(category)

    needs_review = result["status"] in REVIEW_STATUSES
    final_category = None if needs_review else category

    with get_connection(path) as connection:
        cursor = connection.execute("""
            INSERT INTO complaints (
                complaint, status, category, urgency, urgency_matches,
                scores, matched_keywords, created_at,
                confidence, ml_category, ml_confidence,
                review_status, final_category, router_version
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            complaint,
            result["status"],
            category,
            urgency,
            json.dumps(urgency_matches),
            json.dumps(result["scores"]),
            json.dumps(result["matched_keywords"]),
            now(),
            result.get("confidence"),
            ml_result["category"] if ml_result else None,
            ml_result["confidence"] if ml_result else None,
            "pending" if needs_review else None,
            final_category,
            router_version,
        ))
        return cursor.lastrowid


def load_history(path=DATABASE_PATH):
    with get_connection(path) as connection:
        return pd.read_sql_query("""
            SELECT
                id, complaint, status, category, urgency, urgency_matches,
                created_at, confidence, ml_category, ml_confidence,
                review_status, final_category, reviewed_at, router_version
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
    with get_connection(path) as connection:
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
