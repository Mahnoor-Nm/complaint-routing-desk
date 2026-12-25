"""
User accounts for the app: sign-in, roles and passwords.

Roles: 'admin' can do everything. 'agent' works on complaints, but cannot open
the audit log, Zendesk page, user list, targets or backups.

Passwords are stored only as salted scrypt hashes (Python's own hashlib). There
is no default account: the first person to open the app creates the admin.
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import closing

import pandas as pd

from database import DATABASE_PATH, audit, get_connection, minutes_after, now


ROLES = {"admin": "Admin", "agent": "Support agent"}
MIN_PASSWORD = 8
MAX_FAILURES, LOCK_MINUTES = 5, 5
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


class AccountError(ValueError):
    """A problem to show to the user."""


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    return f"{salt.hex()}:{hashlib.scrypt(password.encode(), salt=salt, **SCRYPT).hex()}"


def password_matches(password, stored):
    salt = bytes.fromhex(stored.split(":")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


NOBODY = hash_password(secrets.token_hex(16))   # compared when the username does not exist


def connect(path):
    connection = get_connection(path)
    connection.row_factory = sqlite3.Row
    return closing(connection)


def check_new_password(password):
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"The password needs at least {MIN_PASSWORD} characters.")


def has_users(path=DATABASE_PATH):
    with connect(path) as db:
        return db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None


def create_user(username, name, password, role, by=None, path=DATABASE_PATH, first=False):
    """Add an account. With first=True it only works while there are no accounts."""
    username, name = username.strip().lower(), name.strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,29}", username) or username == "system":
        raise AccountError("The username needs 3 to 30 letters, numbers, dots or dashes.")
    if not name:
        raise AccountError("Please enter the person's name.")
    if role not in ROLES:
        raise AccountError("Unknown role.")
    check_new_password(password)
    stored = hash_password(password)
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if first and db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise AccountError("An admin account already exists. Please sign in.")
        if db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            raise AccountError(f"The username {username} is already taken.")
        db.execute("INSERT INTO users (username, name, role, password, created_at) VALUES (?, ?, ?, ?, ?)",
                   (username, name, role, stored, now()))
        audit(db, by or username, "User created", detail=f"{username} ({ROLES[role]})")
    return username


def sign_in(username, password, path=DATABASE_PATH):
    """Return the username, or raise AccountError. Five wrong tries lock the account for a while."""
    username = username.strip().lower()
    with connect(path) as db:
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        locked = user and user["locked_until"] and user["locked_until"] > now()
        good = password_matches(password, user["password"] if user else NOBODY)
        if locked:
            raise AccountError(f"Too many wrong tries. Please wait {LOCK_MINUTES} minutes.")
        if user is None or not user["active"] or not good:
            if user:
                with db:
                    db.execute("UPDATE users SET failed_logins = failed_logins + 1 WHERE username = ?", (username,))
                    failures = db.execute("SELECT failed_logins FROM users WHERE username = ?",
                                          (username,)).fetchone()[0]
                    if failures >= MAX_FAILURES:
                        db.execute("UPDATE users SET failed_logins = 0, locked_until = ? WHERE username = ?",
                                   (minutes_after(now(), LOCK_MINUTES), username))
                    audit(db, username, "Sign-in failed")
            raise AccountError("The username or password is not correct.")
        with db:
            db.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE username = ?", (username,))
            audit(db, username, "Signed in")
    return username


def get_user(username, path=DATABASE_PATH):
    """An active user as a dict, or None. `stamp` changes with the password, which ends old sessions."""
    with connect(path) as db:
        row = db.execute("SELECT username, name, role, password FROM users WHERE username = ? AND active = 1",
                         (username,)).fetchone()
    if row is None:
        return None
    return {"username": row["username"], "name": row["name"], "role": row["role"],
            "stamp": hashlib.sha256(row["password"].encode()).hexdigest()}


def load_users(path=DATABASE_PATH):
    with connect(path) as db:
        return pd.read_sql_query(
            "SELECT username, name, role, active, created_at FROM users ORDER BY username", db)


def user_names(path=DATABASE_PATH, active_only=False):
    users = load_users(path)
    if active_only:
        users = users[users["active"] == 1]
    return dict(zip(users["username"], users["name"]))


def log_sign_out(username, path=DATABASE_PATH):
    with connect(path) as db, db:
        audit(db, username, "Signed out")


def change_password(username, new_password, by, old_password=None, path=DATABASE_PATH):
    """Set a new password. Users changing their own must give the old one."""
    check_new_password(new_password)
    with connect(path) as db:
        user = db.execute("SELECT password FROM users WHERE username = ?", (username,)).fetchone()
        if user is None:
            raise AccountError("This user does not exist.")
        if username == by and not password_matches(old_password or "", user["password"]):
            raise AccountError("Your current password is not correct.")
        with db:
            db.execute("UPDATE users SET password = ?, failed_logins = 0, locked_until = NULL WHERE username = ?",
                       (hash_password(new_password), username))
            audit(db, by, "Password changed", detail=username)


def update_user(username, role, active, by, path=DATABASE_PATH):
    """Change a role or switch an account on or off. One active admin must always be left."""
    if role not in ROLES:
        raise AccountError("Unknown role.")
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("UPDATE users SET role = ?, active = ? WHERE username = ?",
                          (role, int(active), username)).rowcount:
            raise AccountError("This user does not exist.")
        if not db.execute("SELECT 1 FROM users WHERE role = 'admin' AND active = 1").fetchone():
            raise AccountError("At least one active admin is needed.")   # rolls the change back
        audit(db, by, "User changed", detail=f"{username}: {ROLES[role]}, {'active' if active else 'switched off'}")
