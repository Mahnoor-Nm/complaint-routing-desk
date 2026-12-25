"""Tests for case work, accounts, masking, duplicates, reports and backups."""

import sqlite3

import pytest

import accounts
import backup
import cases
from accounts import AccountError
from cases import CaseError
from database import initialize_database, save_complaint
from duplicates import similar_pairs
from privacy import mask
from reports import to_csv, to_pdf
from router import route_complaint
from urgency import detect_urgency

ROUTED = ("I applied for a loan modification with my mortgage servicer. They lost my paperwork, my escrow "
          "account is wrong, and the mortgage company will not correct my monthly mortgage payment.")
UNSURE = "I am very unhappy with the service I received and nobody helps me."
PASSWORD = "test-password-1"


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "test.db")
    initialize_database(path)
    accounts.create_user("boss", "Boss", PASSWORD, "admin", first=True, path=path)
    accounts.create_user("sara", "Sara", PASSWORD, "agent", by="boss", path=path)
    return path


def save(text, db):
    return save_complaint(text, route_complaint(text), *detect_urgency(text), path=db, created_by="sara")


def one(db, number):
    data = cases.load_cases(db)
    return data[data["id"] == number].iloc[0]


def change(db, sql, *values):
    with sqlite3.connect(db) as connection:
        connection.execute(sql, values)


# ---------------- Status, assignment, priority ----------------

def test_a_complaint_goes_from_new_to_closed(db):
    number = save(ROUTED, db)
    assert one(db, number)["case_status"] == "New"
    cases.assign(number, "sara", "boss", db)
    assert one(db, number)["case_status"] == "Assigned"
    cases.set_status(number, "In Progress", "sara", db)
    assert isinstance(one(db, number)["first_response_at"], str)
    cases.set_status(number, "Resolved", "sara", db)
    cases.set_status(number, "Closed", "sara", db)
    row = one(db, number)
    assert row["case_status"] == "Closed" and isinstance(row["resolved_at"], str)
    cases.set_status(number, "In Progress", "boss", db)   # reopened
    assert one(db, number)["resolved_at"] is None
    actions = list(cases.load_audit(number, path=db)["action"])[::-1]
    assert actions == ["Complaint received", "Assigned", "Status: In Progress", "Status: Resolved", "Status: Closed",
                       "Reopened"]


def test_steps_cannot_be_skipped(db):
    number, unsure = save(ROUTED, db), save(UNSURE, db)
    with pytest.raises(CaseError):
        cases.set_status(number, "Closed", "sara", db)
    with pytest.raises(CaseError):   # the department must be decided first
        cases.set_status(unsure, "In Progress", "sara", db)
    with pytest.raises(CaseError):
        cases.assign(number, "nobody-here", "boss", db)


def test_review_moves_a_complaint_on_and_happens_once(db):
    number = save(UNSURE, db)
    assert one(db, number)["case_status"] == "In Review"
    assert cases.decide_department(number, "Mortgage", "sara", db) == "corrected"
    assert one(db, number)["case_status"] == "New"
    with pytest.raises(CaseError):
        cases.decide_department(number, "Student loan", "boss", db)


def test_priority_change_keeps_the_detector_result(db):
    number = save(ROUTED, db)
    before = one(db, number)["response_due_at"]
    cases.set_priority(number, "High", "sara", db)
    row = one(db, number)
    assert (row["priority"], row["urgency"]) == ("High", "Normal")
    assert row["response_due_at"] < before


def test_notes_are_masked(db):
    number = save(ROUTED, db)
    cases.add_note(number, "Caller gave 4111 1111 1111 1111", "sara", db)
    assert "4111 1111" not in cases.load_notes(number, db)[0]["body"]


# ---------------- Response targets ----------------

def test_overdue_until_work_starts(db):
    number = save(ROUTED, db)
    assert not one(db, number)["overdue"]
    change(db, "UPDATE complaints SET response_due_at = '2020-01-01 00:00:00' WHERE id = ?", number)
    assert one(db, number)["overdue"] and cases.target_state(one(db, number))[0] == "urg"
    cases.set_status(number, "In Progress", "sara", db)
    row = one(db, number)
    assert not row["overdue"] and cases.target_state(row)[1] == "Responded late"
    assert cases.summary(cases.load_cases(db))["target_met"] == 0


def test_new_targets_apply_to_new_complaints(db):
    old = save(ROUTED, db)
    due = one(db, old)["response_due_at"]
    cases.save_settings({"target_high": 10, "target_normal": 60}, "boss", db)
    assert one(db, old)["response_due_at"] == due
    assert one(db, save(ROUTED, db))["response_due_at"] < due


def test_old_complaints_have_no_target(tmp_path):
    path = str(tmp_path / "old.db")
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE complaints (id INTEGER PRIMARY KEY, complaint TEXT NOT NULL, status TEXT, "
                           "category TEXT, urgency TEXT, urgency_matches TEXT, scores TEXT, matched_keywords TEXT, "
                           "created_at TEXT)")
        connection.execute("INSERT INTO complaints (complaint, status, urgency, created_at) "
                           "VALUES ('x', 'unassigned', 'High', '2020-01-01 00:00:00')")
    initialize_database(path)
    row = one(path, 1)
    assert (row["case_status"], row["priority"], bool(row["overdue"])) == ("In Review", "High", False)
    assert cases.target_state(row)[1] == "No target"


def test_duration_words():
    assert [cases.duration(m) for m in (5, 60, 95, 1440, 1500)] == ["5 min", "1 h", "1 h 35 min", "1 d", "1 d 1 h"]


# ---------------- Duplicates ----------------

def test_similar_complaints_are_found_and_linked(db):
    first, second = save(ROUTED, db), save(ROUTED.replace("lost", "misplaced"), db)
    save("My student loan servicer reports the wrong balance to everyone.", db)
    data = cases.load_cases(db)
    pairs = similar_pairs(dict(zip(data["id"], data["complaint"])))
    assert [set(pair[:2]) for pair in pairs] == [{first, second}]
    cases.mark_duplicate(second, first, "sara", db)
    assert (one(db, second)["case_status"], one(db, second)["duplicate_of"]) == ("Closed", first)
    with pytest.raises(CaseError):
        cases.mark_duplicate(first, second, "sara", db)


# ---------------- Accounts and audit log ----------------

def test_sign_in_and_lock(db):
    assert accounts.sign_in(" Sara ", PASSWORD, db) == "sara"
    for _ in range(accounts.MAX_FAILURES):
        with pytest.raises(AccountError):
            accounts.sign_in("sara", "wrong", db)
    with pytest.raises(AccountError, match="wait"):
        accounts.sign_in("sara", PASSWORD, db)
    with pytest.raises(AccountError):
        accounts.sign_in("unknown", PASSWORD, db)


def test_passwords_are_hashed(db):
    with sqlite3.connect(db) as connection:
        assert PASSWORD not in str(connection.execute("SELECT * FROM users").fetchall())


def test_password_change_ends_old_sessions(db):
    stamp = accounts.get_user("sara", db)["stamp"]
    with pytest.raises(AccountError):
        accounts.change_password("sara", "another-pass-2", "sara", "wrong", db)
    accounts.change_password("sara", "another-pass-2", "sara", PASSWORD, db)
    assert accounts.get_user("sara", db)["stamp"] != stamp


def test_one_admin_must_stay(db):
    with pytest.raises(AccountError):
        accounts.update_user("boss", "agent", True, "boss", db)
    assert accounts.get_user("boss", db)["role"] == "admin"
    with pytest.raises(AccountError):   # the first-start form is closed for good
        accounts.create_user("intruder", "X", PASSWORD, "admin", first=True, path=db)


def test_audit_log_cannot_be_changed(db):
    for sql in ("DELETE FROM audit_log", "UPDATE audit_log SET username = 'x'"):
        with pytest.raises(sqlite3.IntegrityError):
            change(db, sql)


# ---------------- Masking ----------------

@pytest.mark.parametrize("text, hidden", [
    ("card 4111 1111 1111 1111", "4111 1111 1111 1"), ("CNIC 42101-1234567-1", "42101"),
    ("call +92 300 1234567", "300"), ("my cvv is 123", "123"), ("password: hunter2", "hunter2"),
    ("write to ali.khan@example.com", "ali.khan"),
])
def test_sensitive_details_are_hidden(text, hidden):
    assert hidden not in mask(text)


@pytest.mark.parametrize("text", ["I paid $12,000.50 on 2024-12-25 12:30.", "My password was stolen.",
                                  "{$2200.00} on XX/XX/2016", None])
def test_ordinary_text_is_not_changed(text):
    assert mask(text) == text


# ---------------- Reports and backups ----------------

def test_reports(db):
    save("=HYPERLINK(1) my mortgage \u0627\u0631\u062f\u0648 payment is wrong", db)
    data = cases.load_cases(db)
    assert b"'=HYPERLINK" in to_csv(data[["complaint"]])
    assert to_pdf(data, lambda row: "Mortgage", "All time").startswith(b"%PDF")
    assert to_pdf(data.head(0), lambda row: "", "All time").startswith(b"%PDF")


def test_backup_and_restore(db, tmp_path):
    first = save(ROUTED, db)
    saved = backup.create_backup("boss", db, tmp_path / "backups")
    save(UNSURE, db)
    safety = backup.restore_backup(saved, "boss", db, tmp_path / "backups")
    assert list(cases.load_cases(db)["id"]) == [first]
    assert len(cases.load_cases(str(safety))) == 2


def test_bad_backup_changes_nothing(db, tmp_path):
    save(ROUTED, db)
    bad = tmp_path / "bad.db"
    bad.write_text("not a database")
    with pytest.raises(backup.BackupError):
        backup.restore_backup(bad, "boss", db, tmp_path / "backups")
    assert len(cases.load_cases(db)) == 1


def test_old_backup_keeps_todays_accounts(db, tmp_path):
    old = str(tmp_path / "old.db")
    initialize_database(old)
    backup.restore_backup(old, "boss", db, tmp_path / "backups")
    assert accounts.get_user("boss", db)["role"] == "admin"
