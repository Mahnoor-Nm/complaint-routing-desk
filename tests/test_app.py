"""Runs the real pages without a browser (Streamlit's AppTest)."""

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import accounts
import cases
from database import DATABASE_PATH, initialize_database

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PASSWORD = "test-password-1"
PAGES = ["dashboard", "analyze", "inbox", "review", "urgent", "analytics", "about", "integrations", "audit", "settings"]


@pytest.fixture(autouse=True)
def fresh_database():
    assert "resolveiq_tests_" in DATABASE_PATH
    if os.path.exists(DATABASE_PATH):
        os.remove(DATABASE_PATH)
    initialize_database()
    os.chdir(Path(APP).parent)


def open_app():
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    return app


def sign_in(username):
    app = open_app()
    app.text_input(key="login_username").input(username)
    app.text_input(key="login_password").input(PASSWORD)
    app.button(key="login_button").click().run()
    assert not app.exception
    return app


def go(app, page):
    app.switch_page(f"app_pages/{page}.py").run()
    assert not app.exception, page
    return app


def shown(app):
    """The HTML the page drew."""
    return " ".join(str(part.proto.body) for part in app.get("html"))


def analyze(app, text):
    go(app, "analyze")
    app.text_area(key="complaint_text").input(text)
    next(b for b in app.button if b.label == "Analyze complaint").click().run()
    assert not app.exception


def test_first_start_creates_the_admin():
    app = open_app()
    app.text_input(key="first_name").input("Test Admin")
    app.text_input(key="first_username").input("admin")
    app.text_input(key="first_password").input(PASSWORD)
    app.text_input(key="first_again").input(PASSWORD)
    app.button(key="first_button").click().run()
    assert not app.exception
    assert accounts.get_user("admin")["role"] == "admin"
    for page in PAGES:   # every page works while there is no data
        go(app, page)


def test_the_whole_way_of_a_complaint():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    app = sign_in("admin")
    analyze(app, "My debit card 4111 1111 1111 1111 was stolen and the bank did not refund me.")
    row = cases.load_cases().iloc[0]
    assert row["priority"] == "High" and "4111 1111" not in row["complaint"]
    if row["review_status"] == "pending":
        go(app, "review")
        next(b for b in app.button if b.label == "Save decision").click().run()
        assert not app.exception
    app.session_state["open_case"] = 1
    go(app, "inbox")
    app.button(key="to_In Progress_1").click().run()
    app.text_area(key="note_1").input("Called the customer.")
    next(b for b in app.button if b.label == "Save note").click().run()
    app.button(key="to_Resolved_1").click().run()
    assert not app.exception
    assert cases.load_cases().iloc[0]["case_status"] == "Resolved"
    assert cases.load_notes(1)[0]["body"] == "Called the customer."
    for page in PAGES:
        go(app, page)


def test_a_duplicate_is_closed_from_the_inbox():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    app = sign_in("admin")
    for _ in range(2):
        analyze(app, "My mortgage servicer misapplied my escrow payment and says I am behind on the mortgage.")
    assert app.warning
    app.session_state["open_case"] = 2
    go(app, "inbox")
    app.button(key="dup_2_1").click().run()
    assert not app.exception
    row = cases.load_cases().iloc[0]
    assert (row["case_status"], row["duplicate_of"]) == ("Closed", 1)


def test_backup_and_restore_on_the_settings_page():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    app = sign_in("admin")
    go(app, "settings")
    app.button(key="backup_now").click().run()
    analyze(app, "My student loan servicer has not applied my last two student loan payments.")
    assert len(cases.load_cases()) == 1
    go(app, "settings")
    app.checkbox(key="restore_sure").check().run()
    app.button(key="restore").click().run()
    assert not app.exception and app.success
    assert len(cases.load_cases()) == 0


def test_an_agent_cannot_open_admin_pages():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    accounts.create_user("sara", "Sara", PASSWORD, "agent", by="admin")
    app = sign_in("sara")
    for page, words in (("audit", "Who did what, and when"), ("integrations", "Activity log")):
        try:
            app.switch_page(f"app_pages/{page}.py").run()
        except Exception:
            app = sign_in("sara")   # the page is not in an agent's menu at all
            continue
        assert words not in str(app.main)
    go(app, "settings")
    assert [tab.label for tab in app.tabs] == ["My password"]


def test_wrong_password_shows_nothing():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    app = open_app()
    app.text_input(key="login_username").input("admin")
    app.text_input(key="login_password").input("wrong-password")
    app.button(key="login_button").click().run()
    assert app.error and "user" not in app.session_state


def test_a_decided_complaint_is_shown_alone_and_no_longer_asks_for_review():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    app = sign_in("admin")
    analyze(app, "My debit card was stolen.")
    assert "Needs review</span>" in shown(app)
    go(app, "urgent")
    assert app.button(key="open_1")
    go(app, "review")
    next(b for b in app.button if b.label == "Save decision").click().run()
    go(app, "analyze")   # the page still remembers this complaint
    assert "Decided</span>" in shown(app) and "Needs review</span>" not in shown(app)

    app.query_params["case"] = "1"   # what the Open button on Urgent cases does
    go(app, "inbox")
    assert "Decided</span>" in shown(app)
    assert not any(box.key == "inbox_search" for box in app.text_input)
    app.button(key="all_complaints").click().run()
    assert not app.exception
    assert any(box.key == "inbox_search" for box in app.text_input)
