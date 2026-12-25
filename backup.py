"""
Database backups. A backup is a complete copy of complaints.db in the backups/
folder, made with SQLite's own backup function, so it is safe while the app runs.
"""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from cases import record
from database import DATABASE_PATH, initialize_database


BACKUP_DIR = Path(DATABASE_PATH).parent / "backups"


class BackupError(ValueError):
    """A problem to show to the user."""


def copy_database(source, target):
    with closing(sqlite3.connect(source)) as old, closing(sqlite3.connect(target)) as new:
        old.backup(new)


def create_backup(by, path=DATABASE_PATH, folder=BACKUP_DIR, label="complaints"):
    folder = Path(folder)
    folder.mkdir(exist_ok=True)
    target = folder / f"{label}_{datetime.now():%Y-%m-%d_%H-%M-%S-%f}.db"
    copy_database(path, target)
    record(by, "Backup created", detail=target.name, path=path)
    return target


def list_backups(folder=BACKUP_DIR):
    return sorted(Path(folder).glob("*.db"), key=lambda file: file.stat().st_mtime, reverse=True)


def check_backup(file):
    """Raise BackupError unless the file is a healthy ResolveIQ database."""
    try:
        with closing(sqlite3.connect(f"{Path(file).resolve().as_uri()}?mode=ro", uri=True)) as db:
            healthy = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            columns = {row[1] for row in db.execute("PRAGMA table_info(complaints)")}
    except sqlite3.Error:
        raise BackupError("This file is not a database.") from None
    if not healthy or not {"id", "complaint", "status", "category"} <= columns:
        raise BackupError("This is not a ResolveIQ backup, or it is damaged.")


def restore_backup(file, by, path=DATABASE_PATH, folder=BACKUP_DIR):
    """Replace all data with a backup. The current data is backed up first; returns that file."""
    check_backup(file)
    safety = create_backup(by, path, folder, label="before_restore")
    with closing(sqlite3.connect(path)) as db:
        users = db.execute("SELECT username, name, role, password, active, created_at FROM users").fetchall()
    copy_database(file, path)
    initialize_database(path)   # upgrades a backup from an older version
    with closing(sqlite3.connect(path)) as db, db:
        # A backup without a working admin would lock everybody out: keep today's accounts.
        if not db.execute("SELECT 1 FROM users WHERE role = 'admin' AND active = 1").fetchone():
            db.executemany("INSERT OR REPLACE INTO users (username, name, role, password, active, created_at) "
                           "VALUES (?, ?, ?, ?, ?, ?)", users)
    record(by, "Database restored", detail=f"from {Path(file).name}; previous data in {safety.name}", path=path)
    return safety
