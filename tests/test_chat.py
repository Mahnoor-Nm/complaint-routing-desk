"""The customer chat: the conversation, the tracking code, and staff replies."""

import re

import pytest

import accounts
import cases
import chatbot
import chats
from database import initialize_database
from router import get_router
from test_zendesk import fake, settings   # noqa: F401 (fixtures)
from test_app import PASSWORD, analyze, fresh_database, go, open_app, sign_in   # noqa: F401 (fixture)
from tickets import initialize_tickets


CLEAR = ("My mortgage company added a late fee to my escrow account last month. I paid my monthly mortgage payment "
         "on time. Please ask the loan servicer to correct the escrow statement.")


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "chat.db")
    initialize_database(path)
    initialize_tickets(path)
    return path


def talk(db, *messages, chat=None):
    chat = chat or chatbot.start()
    for message in messages:
        chatbot.answer(chat, message, get_router(), path=db)
    return chat


def last(chat):
    return chat["messages"][-1][1]


def code_of(chat):
    return re.search(r"code: \*\*([A-Z0-9]{4}-[A-Z0-9]{4})", dict(chat["messages"])["code"])[1]


def test_a_complete_complaint_needs_no_questions(db):
    chat = talk(db, CLEAR)
    assert chat["step"] == "confirm" and ("quote", CLEAR) in chat["messages"]
    assert cases.load_cases(db).empty   # nothing is saved before the customer agrees
    talk(db, "yes", chat=chat)
    row = cases.load_cases(db).iloc[0]
    assert (row["complaint"], row["final_category"], row["created_by"]) == (CLEAR, "Mortgage", "customer chat")
    assert "RIQ-0001" in dict(chat["messages"])["code"] and "mortgage team" in last(chat)


def test_missing_details_are_asked_once_each(db):
    chat = talk(db, "They refuse to answer me and nobody helps.")
    assert chat["step"] == "product" and "Mortgage" in chat["options"]
    talk(db, "Mortgage", chat=chat)
    assert chat["step"] == "when"
    talk(db, "This week", chat=chat)
    assert chat["step"] == "wish"
    talk(db, "Skip", chat=chat)
    assert chat["step"] == "confirm"
    text = [t for who, t in chat["messages"] if who == "quote"][-1]
    assert "This is about my mortgage." in text and "It happened this week." in text


def test_a_topic_chosen_on_the_page_is_not_asked_again(db):
    chat = chatbot.start()
    chatbot.choose_topic(chat, "Mortgage")
    talk(db, "They refuse to answer me and nobody helps.", chat=chat)
    assert chat["step"] == "when" and "This is about my mortgage." in chat["parts"]
    chatbot.choose_topic(chat, chatbot.CHECK)
    assert chat["step"] == "number"


def test_text_in_the_chat_window_is_escaped():
    from chat_widget import bubble
    assert "<img" not in bubble("user", "<img src=x> **a**") and "<b>" not in bubble("user", "**a**")
    assert "<img" not in bubble("staff", "<img src=x>") and "<b>RIQ-1</b>" in bubble("assistant", "**RIQ-1**")


def test_targets_are_told_in_plain_words():
    assert [chatbot.in_words(m) for m in (30, 60, 1440, 90)] == ["30 minutes", "1 hour", "24 hours", "1 h 30 min"]


def test_not_sure_goes_to_a_person(db):
    chat = talk(db, "I am very unhappy with the service I received", "I'm not sure", "Skip", "Skip", "Send it")
    row = cases.load_cases(db).iloc[0]
    assert row["review_status"] == "pending" and "choose the right team" in last(chat)


def test_an_urgent_complaint_is_kept_short(db):
    chat = talk(db, "Someone stole my debit card and took money from my bank account")
    if chat["step"] == "product":
        talk(db, "I'm not sure", chat=chat)
    assert chat["step"] == "confirm"   # no question about the date or the wish
    talk(db, "Send it", chat=chat)
    assert cases.load_cases(db).iloc[0]["priority"] == "High" and "urgent" in last(chat)


def test_small_talk_saves_nothing(db):
    chat = talk(db, "hello", "Assalamualaikum", "thanks", "I want to talk to a human", "ok")
    assert chat["step"] == "problem" and not chat["parts"]
    talk(db, "card problem", chat=chat)
    assert "a little more" in last(chat)
    assert cases.load_cases(db).empty


def test_sensitive_details_never_reach_the_chat_or_the_database(db):
    chat = talk(db, "My credit card 4111 1111 1111 1111 was charged twice last week, please refund me")
    assert "4111 1111" not in str(chat) and "hid a sensitive detail" in str(chat)
    if chat["step"] == "product":
        talk(db, "I'm not sure", chat=chat)
    talk(db, "Send it", chat=chat)
    assert "4111 1111" not in cases.load_cases(db).iloc[0]["complaint"]


def test_a_complaint_opens_only_with_its_own_code(db):
    first, second = talk(db, CLEAR, "yes"), talk(db, CLEAR, "yes")
    code = code_of(first)
    visitor = talk(db, "Check my complaint", "RIQ-0002", code)
    assert visitor["step"] == "number" and "don't match" in last(visitor)
    assert code not in str(visitor)
    talk(db, "1", f"my code is {code.lower().replace('-', ' ')}", chat=visitor)
    assert visitor["step"] == "open" and "RIQ-0001: **New**" in last(visitor)
    assert code_of(second) != code


@pytest.mark.parametrize("words", ["I don't have a code", "i dont haave any", "i dont have", "where is the code?"])
def test_a_customer_without_a_code_gets_an_explanation(db, words):
    talk(db, CLEAR, "yes")
    visitor = talk(db, "Check my complaint", "RIQ-0001", words)
    assert "ask our staff for a new code" in last(visitor)
    assert ("user", words) in visitor["messages"] and visitor["wrong"] == 0
    assert "Mortgage" not in str(visitor)   # the number alone shows nothing about the complaint


def test_staff_can_replace_a_code_or_give_a_first_one(db):
    from database import save_complaint
    old = code_of(talk(db, CLEAR, "yes"))
    new = chats.new_code(1, "sara", db)
    assert not chats.find(1, old, db) and chats.find(1, new, db)
    office = save_complaint(CLEAR, get_router().route(CLEAR), "Normal", [], path=db)
    visitor = talk(db, "Check my complaint", str(office), chats.new_code(office, "sara", db))
    assert "RIQ-0002: **New**" in last(visitor)
    log = cases.load_audit(1, path=db)
    assert log.iloc[0]["action"] == "New tracking code" and new not in log.to_string()


def test_wrong_codes_are_limited(db):
    code = code_of(talk(db, CLEAR, "yes"))
    visitor = talk(db, "Check my complaint", *["1", "AAAA-AAAA"] * chatbot.MAX_WRONG_CODES, "1", code)
    assert "too many wrong tries" in last(visitor) and visitor["step"] != "open"


def test_a_complaint_from_the_office_cannot_be_opened(db):
    from database import save_complaint
    number = save_complaint(CLEAR, get_router().route(CLEAR), "Normal", [], path=db)
    assert not chats.find(number, "", db) and not chats.has_chat(number, db)
    with pytest.raises(cases.CaseError):
        chats.staff_reply(number, "Hello", "sara", db)


def test_the_code_is_stored_only_as_a_hash(db):
    code = code_of(talk(db, CLEAR, "yes"))
    with cases.connect(db) as connection:
        stored = "\n".join(connection.iterdump())
    assert code not in stored and code.replace("-", "") not in stored


def test_a_chat_complaint_becomes_a_zendesk_ticket(fake, settings, db):   # noqa: F811
    talk(db, CLEAR, "yes")
    assert {"customer_chat", "mortgage"} <= set(fake.tickets[0]["tags"])


def test_staff_and_customer_can_write_to_each_other(db):
    chat = talk(db, CLEAR, "yes")
    chats.staff_reply(1, "We asked the servicer. Call 03001234567.", "sara", db)
    assert cases.load_cases(db).iloc[0]["first_response_at"]   # the response target is met
    assert chatbot.staff_news(chat, db) == 1 and chat["messages"][-1][0] == "staff"
    assert "0300123" not in last(chat)
    assert chats.waiting_for_reply(db) == set()
    talk(db, "It was charged again", chat=chat)
    before = len(chat["messages"])
    chatbot.staff_news(chat, db)
    assert len(chat["messages"]) == before   # the customer's own message is not shown twice
    assert chats.waiting_for_reply(db) == {1}


def test_a_later_urgent_message_raises_the_priority(db):
    chat = talk(db, CLEAR, "yes", "Now they started foreclosure on my house")
    assert "marked the complaint as urgent" in last(chat)
    row = cases.load_cases(db).iloc[0]
    assert (row["urgency"], row["priority"]) == ("Normal", "High")


def test_new_complaints_are_limited_per_hour(db, monkeypatch):
    monkeypatch.setattr(chats, "MAX_PER_HOUR", 1)
    talk(db, CLEAR, "yes")
    chat = talk(db, CLEAR, "yes")
    assert "try again later" in last(chat) and len(cases.load_cases(db)) == 1


def test_the_page_works_without_signing_in_and_shows_no_staff_page():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    app = go(open_app(), "support")
    app.button(key="help_report").click().run()
    app.chat_input(key="chat_text").set_value(CLEAR).run()
    app.button(key="chat_Send it").click().run()
    assert not app.exception
    chat = app.session_state["chat"]
    assert app.code[0].value == f"RIQ-0001   {chat['code']}"   # stays above the messages
    assert "user" not in app.session_state
    try:
        app.switch_page("app_pages/inbox.py").run()
    except Exception:
        return   # the page does not exist for a visitor
    assert "Complaint inbox" not in str(app.main)


def test_staff_answer_a_customer_from_the_inbox():
    accounts.create_user("admin", "Test Admin", PASSWORD, "admin", first=True)
    customer = go(open_app(), "support")
    customer.button(key="chat_start").click().run()
    customer.chat_input(key="chat_text").set_value(CLEAR).run()
    customer.button(key="chat_Send it").click().run()
    app = sign_in("admin")
    app.session_state["open_case"] = 1
    go(app, "inbox")
    app.text_area(key="reply_1").input("We are looking into it.")
    next(b for b in app.button if b.label == "Send reply").click().run()
    assert not app.exception and app.success
    customer.run()
    assert customer.session_state["chat"]["messages"][-1] == ("staff", "We are looking into it.")
    customer.button(key="chat_close").click().run()
    chats.staff_reply(1, "It is solved.", "admin")
    customer.run()
    assert customer.button(key="chat_start").label == "1 new reply"
    customer.button(key="chat_start").click().run()
    assert customer.session_state["chat"]["messages"][-1] == ("staff", "It is solved.")
    analyze(app, "My student loan servicer has not applied my last two student loan payments.")
    app.session_state["open_case"] = 2
    go(app, "inbox")
    assert not [t for t in app.text_area if t.key == "reply_2"]   # no tracking code: nobody could read a reply
    app.button(key="code_2").click().run()
    assert not app.exception and chats.find(2, app.code[0].value.split()[1])
    assert [t for t in app.text_area if t.key == "reply_2"]
