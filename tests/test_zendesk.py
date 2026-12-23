"""Tests for the Zendesk connection, run against the local stand-in (fake_zendesk.py)."""

import os
import sqlite3
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest  # noqa: E402

import tickets  # noqa: E402
import zendesk  # noqa: E402
from category_mapping import NORMALIZED_CATEGORIES  # noqa: E402
from database import initialize_database, resolve_review, save_complaint  # noqa: E402
from fake_zendesk import CLIENT_ID, CLIENT_SECRET, FakeZendesk  # noqa: E402
from router import route_complaint  # noqa: E402
from urgency import detect_urgency  # noqa: E402

ROUTED = ("I applied for a loan modification with my mortgage servicer. They lost my paperwork, my escrow "
          "account is wrong, and the mortgage company will not correct my monthly mortgage payment.")
URGENT = "My debit card has been stolen, and I cannot access my bank account."
UNSURE = "I am very unhappy with the service I received and nobody helps me."


@pytest.fixture
def fake():
    server = FakeZendesk()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def settings(fake, monkeypatch):
    value = zendesk.Settings(fake.url, CLIENT_ID, CLIENT_SECRET, True)
    monkeypatch.setattr(tickets, "load_settings", lambda: (value, None))
    return value


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "test.db")
    initialize_database(path)
    tickets.initialize_tickets(path)
    return path


def save(text, db):
    return save_complaint(text, route_complaint(text), *detect_urgency(text), path=db)


def send(text, db):
    number = save(text, db)
    tickets.submit(number, db)
    return number, tickets.load_ticket(number, path=db)


def change(db, sql, *values):
    with sqlite3.connect(db) as connection:
        connection.execute(sql, values)


# ---------------- Which complaints become tickets ----------------

def test_routed_complaint_becomes_a_ticket(fake, settings, db):
    _, row = send(ROUTED, db)
    assert (row["status"], row["ticket_id"], row["last_error"]) == ("created", 1, None)
    ticket = fake.tickets[0]
    assert ticket["priority"] == "normal"
    assert {"resolveiq", "mortgage"} <= set(ticket["tags"])
    assert ROUTED in ticket["comment"]["body"] and "Deciding keywords: " in ticket["comment"]["body"]
    assert ticket["comment"]["public"] is False
    assert list(tickets.load_log(path=db)["result"]) == ["ok"]


def test_urgent_complaint_is_sent_before_review_and_updated_after(fake, settings, db):
    number, row = send(URGENT, db)
    assert row["status"] == "created"
    assert fake.tickets[0]["priority"] == "high"
    assert "needs_review" in fake.tickets[0]["tags"]
    assert "Not decided yet" in fake.tickets[0]["comment"]["body"]
    assert "still too weak: bank account, " in fake.tickets[0]["comment"]["body"]

    resolve_review(number, "Checking or savings account", path=db)
    tickets.submit(number, db)
    assert len(fake.tickets) == 1
    assert "Checking or savings account" in fake.tickets[0]["notes"][0]["body"]
    assert tickets.load_ticket(number, path=db)["note"] is None


def test_other_uncertain_complaint_waits_for_review(fake, settings, db):
    number, row = send(UNSURE, db)
    assert row is None and fake.tickets == []
    resolve_review(number, "Debt collection", path=db)
    tickets.submit(number, db)
    assert "debt_collection" in fake.tickets[0]["tags"]


def test_nothing_is_sent_without_settings(fake, db, monkeypatch):
    monkeypatch.setattr(tickets, "load_settings", lambda: (None, None))
    _, row = send(ROUTED, db)
    assert row is None and fake.requests == []


def test_every_category_has_a_tag():
    assert set(tickets.TAG_NAMES) == set(NORMALIZED_CATEGORIES)


# ---------------- Failures and retries ----------------

@pytest.mark.parametrize("code", [409, 429, 500, 503])
def test_temporary_failure_is_retried(fake, settings, db, code):
    fake.failures = [("POST", code, {"Retry-After": "600"})]
    number, row = send(ROUTED, db)
    assert row["status"] == "waiting" and str(code) in row["last_error"]
    assert row["next_attempt_at"] > tickets.later(minutes=9)   # respects Retry-After
    tickets.deliver_due(settings, db)
    assert fake.tickets == []                                  # not before its time
    change(db, "UPDATE zendesk_tickets SET next_attempt_at = ?", tickets.later(minutes=-1))
    tickets.deliver_due(settings, db)
    assert tickets.load_ticket(number, path=db)["status"] == "created"
    assert len(fake.tickets) == 1


@pytest.mark.parametrize("two_hours_later", [False, True])
def test_lost_answer_does_not_create_a_second_ticket(fake, settings, db, two_hours_later):
    fake.failures = [("POST", "lost")]
    number, row = send(ROUTED, db)
    assert row["status"] == "waiting" and row["ticket_id"] is None and len(fake.tickets) == 1
    if two_hours_later:
        fake.expire_keys()
    tickets.retry_now(settings, db)
    assert tickets.load_ticket(number, path=db)["ticket_id"] == 1
    assert len(fake.tickets) == 1


def test_repeated_request_is_identical(fake, settings, db):
    """If the lookup misses the ticket, the idempotency key still protects us."""
    number, row = send(ROUTED, db)
    client = zendesk.get_client(settings)
    assert client.create_ticket(tickets.json.loads(row["content"]), row["external_id"]) == 1
    assert len(fake.tickets) == 1


def test_two_senders_at_once_make_one_ticket(fake, settings, db):
    number = save(ROUTED, db)
    threads = [threading.Thread(target=tickets.submit, args=(number, db)) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(fake.tickets) == 1
    assert fake.requests.count(("POST", "/api/v2/tickets.json")) == 1


def test_claim_left_by_a_closed_app_is_picked_up(fake, settings, db):
    fake.failures = [("POST", 500, {})]
    send(ROUTED, db)
    change(db, "UPDATE zendesk_tickets SET status = 'sending', claimed_at = ?", tickets.later(minutes=-1))
    tickets.deliver_due(settings, db)
    assert fake.tickets == []       # may still be busy
    change(db, "UPDATE zendesk_tickets SET claimed_at = ?", tickets.later(minutes=-10))
    tickets.deliver_due(settings, db)
    assert len(fake.tickets) == 1


def test_gives_up_after_the_last_try(fake, settings, db):
    fake.failures = [("POST", 500, {})] * tickets.MAX_ATTEMPTS
    number, _ = send(ROUTED, db)
    for _ in range(tickets.MAX_ATTEMPTS - 1):
        change(db, "UPDATE zendesk_tickets SET next_attempt_at = NULL")
        tickets.deliver_due(settings, db)
    row = tickets.load_ticket(number, path=db)
    assert (row["status"], row["attempts"]) == ("failed", tickets.MAX_ATTEMPTS)
    assert list(tickets.load_log(path=db)["result"]) == ["failed"] + ["retry"] * (tickets.MAX_ATTEMPTS - 1)


def test_rejected_ticket_is_not_retried(fake, settings, db):
    fake.failures = [("POST", 422, {})]
    _, row = send(ROUTED, db)
    assert row["status"] == "failed" and "Planned failure" in row["last_error"]


def test_failed_note_is_retried_without_a_new_ticket(fake, settings, db):
    number, _ = send(URGENT, db)
    fake.failures = [("PUT", 503, {})]
    resolve_review(number, "Mortgage", path=db)
    tickets.submit(number, db)
    row = tickets.load_ticket(number, path=db)
    assert row["status"] == "waiting" and row["ticket_id"] == 1
    tickets.retry_now(settings, db)
    assert len(fake.tickets) == 1 and len(fake.tickets[0]["notes"]) == 1


def test_another_accounts_rows_are_left_alone(fake, settings, db):
    fake.failures = [("POST", 500, {})]
    send(ROUTED, db)
    other = zendesk.Settings("http://127.0.0.1:9", "a", "b", True)
    tickets.retry_now(other, db)
    assert len(tickets.load_log(path=db)) == 1


# ---------------- Sign-in ----------------

def test_ended_token_is_renewed(fake, settings, db):
    send(ROUTED, db)
    fake.expire_tokens()
    _, row = send(ROUTED, db)
    assert row["status"] == "created" and row["ticket_id"] == 2


def test_wrong_secret_is_reported_and_never_stored(fake, db, monkeypatch):
    wrong = zendesk.Settings(fake.url, CLIENT_ID, "hidden-value-123", True)
    monkeypatch.setattr(tickets, "load_settings", lambda: (wrong, None))
    _, row = send(ROUTED, db)
    assert row["status"] == "failed" and "refused the sign-in" in row["last_error"]
    assert "refused the sign-in" in tickets.check_connection(wrong, db)
    assert "hidden-value-123" not in repr(wrong)
    with open(db, "rb") as file:
        assert b"hidden-value-123" not in file.read()


def test_unreachable_server_is_a_temporary_failure(db, monkeypatch):
    gone = zendesk.Settings("http://127.0.0.1:9", CLIENT_ID, CLIENT_SECRET, True)
    monkeypatch.setattr(tickets, "load_settings", lambda: (gone, None))
    _, row = send(ROUTED, db)
    assert row["status"] == "waiting" and "Could not reach Zendesk" in row["last_error"]


# ---------------- Settings file ----------------

def settings_from(tmp_path, text):
    file = tmp_path / "secrets.toml"
    file.write_text(text, encoding="utf-8")
    return zendesk.load_settings(file)


def test_no_settings_file_means_not_connected(tmp_path):
    assert zendesk.load_settings(tmp_path / "missing.toml") == (None, None)


@pytest.mark.parametrize("name", ["acme", "acme.zendesk.com", "https://Acme.zendesk.com/agent"])
def test_subdomain_forms(tmp_path, name):
    value, problem = settings_from(
        tmp_path, f'[zendesk]\nsubdomain = "{name}"\nclient_id = "a"\nclient_secret = "b"')
    assert problem is None and value.base_url == "https://acme.zendesk.com" and not value.is_test
    assert value.ticket_link(7) == "https://acme.zendesk.com/agent/tickets/7"


@pytest.mark.parametrize("line", ['subdomain = "evil.com/x"', 'subdomain = "a@evil.com"', 'subdomain = ""',
                                  'test_url = "http://example.com"', 'test_url = "http://127.0.0.1@example.com"'])
def test_bad_addresses_are_refused(tmp_path, line):
    value, problem = settings_from(tmp_path, f'[zendesk]\n{line}\nclient_id = "a"\nclient_secret = "b"')
    assert value is None and problem


def test_broken_settings_file_is_reported(tmp_path):
    value, problem = settings_from(tmp_path, '[zendesk]\nsubdomain = acme')
    assert value is None and "could not be read" in problem
