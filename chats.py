"""
Storage of the customer chat: who may read which complaint, and the messages.

A customer has no account. Each complaint made in the chat gets a tracking code,
shown once. Reading a complaint needs its number and that code. Only a hash of
the code is stored, so a lost code can only be replaced, by staff. chatbot.py decides what the assistant says.
"""

import hashlib
import hmac
import secrets

from cases import OPEN, CaseError, connect, get_case, set_priority
from database import CHAT_USER, DATABASE_PATH, audit, minutes_after, now, save_complaint
from privacy import mask
from tickets import submit
from urgency import detect_urgency


CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # without letters that look like numbers
CODE_LENGTH = 8
MAX_PER_HOUR = 20              # new chat complaints for the whole app, because nobody signs in
MAX_MESSAGES = 50              # customer messages on one complaint

STATUS_WORDS = {
    "In Review": "One of our staff is checking which team should handle it.",
    "New": "It is waiting for someone in the team to start.",
    "Assigned": "It has been given to a member of the team.",
    "In Progress": "Someone is working on it now.",
    "Resolved": "The team has marked it as solved.",
    "Closed": "It is closed.",
}


class ChatError(ValueError):
    """A problem to show to the customer."""


def clean_code(code):
    return "".join(letter for letter in code.upper() if letter.isalnum())


def hash_code(code):
    return hashlib.sha256(clean_code(code).encode()).hexdigest()


def register(text, router, ml=None, path=DATABASE_PATH):
    """Route and save a complaint like the Analyze page does. Returns (number, tracking code)."""
    text = mask(text)
    with connect(path) as db:
        recent = db.execute("SELECT COUNT(*) FROM complaints WHERE created_by = ? AND created_at > ?",
                            (CHAT_USER, minutes_after(now(), -60))).fetchone()[0]
    if recent >= MAX_PER_HOUR:
        raise ChatError("We are receiving many complaints right now. Please try again later.")
    number = save_complaint(text, router.route(text), *detect_urgency(text), path=path,
                            ml_result=ml.predict(text) if ml else None, created_by=CHAT_USER)
    with connect(path) as db, db:
        code = save_code(db, number)
    submit(number, path)   # creates the Zendesk ticket, if connected
    return number, code


def save_code(db, number):
    """Make a tracking code. An earlier code of the complaint stops working."""
    code = "".join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
    db.execute("INSERT INTO chats (complaint_id, code) VALUES (?, ?) "
               "ON CONFLICT (complaint_id) DO UPDATE SET code = excluded.code", (number, hash_code(code)))
    return f"{code[:4]}-{code[4:]}"


def new_code(number, by, path=DATABASE_PATH):
    """Staff replace a lost code, or give one to a complaint that was not made in the chat."""
    with connect(path) as db, db:
        get_case(db, number)
        code = save_code(db, number)
        audit(db, by, "New tracking code", number)   # the code itself is never logged
    return code


def find(number, code, path=DATABASE_PATH):
    """True if this tracking code belongs to this complaint."""
    with connect(path) as db:
        row = db.execute("SELECT code FROM chats WHERE complaint_id = ?", (number,)).fetchone()
    return hmac.compare_digest(row["code"] if row else hash_code(secrets.token_hex(8)), hash_code(code)) and row is not None


def has_chat(number, path=DATABASE_PATH):
    with connect(path) as db:
        return db.execute("SELECT 1 FROM chats WHERE complaint_id = ?", (int(number),)).fetchone() is not None


def load_messages(number, after=0, path=DATABASE_PATH):
    with connect(path) as db:
        return [dict(row) for row in db.execute(
            "SELECT id, author, body, at FROM chat_messages WHERE complaint_id = ? AND id > ? ORDER BY id",
            (int(number), after))]


def customer_message(number, body, path=DATABASE_PATH):
    """Save a later message from the customer. Returns (message id, did it make the complaint urgent)."""
    body = mask(body.strip())
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        case = get_case(db, number)
        sent = db.execute("SELECT COUNT(*) FROM chat_messages WHERE complaint_id = ? AND author IS NULL",
                          (number,)).fetchone()[0]
        if sent >= MAX_MESSAGES:
            raise ChatError("This complaint already has many messages. Our staff will read them first.")
        saved = db.execute("INSERT INTO chat_messages (complaint_id, author, body, at) VALUES (?, NULL, ?, ?)",
                           (number, body, now())).lastrowid
        audit(db, CHAT_USER, "Customer message", number)
    raised = (case["case_status"] in OPEN and case["priority"] == "Normal" and detect_urgency(body)[0] == "High")
    if raised:
        set_priority(number, "High", CHAT_USER, path)
        submit(number, path)
    return saved, raised


def staff_reply(number, body, by, path=DATABASE_PATH):
    """Send a reply that the customer sees in the chat. It counts as the first response."""
    body = mask(body.strip())
    if not body:
        raise CaseError("The reply is empty.")
    with connect(path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM chats WHERE complaint_id = ?", (number,)).fetchone():
            raise CaseError("This customer has no tracking code yet, so nobody could read the reply.")
        db.execute("INSERT INTO chat_messages (complaint_id, author, body, at) VALUES (?, ?, ?, ?)",
                   (number, by, body, now()))
        db.execute("UPDATE complaints SET first_response_at = COALESCE(first_response_at, ?) WHERE id = ?",
                   (now(), number))
        audit(db, by, "Reply to customer", number)


def waiting_for_reply(path=DATABASE_PATH):
    """Complaints whose last chat message is from the customer."""
    with connect(path) as db:
        return {row["complaint_id"] for row in db.execute("""
            SELECT complaint_id FROM chat_messages
            WHERE id IN (SELECT MAX(id) FROM chat_messages GROUP BY complaint_id) AND author IS NULL
        """)}


def customer_view(number, path=DATABASE_PATH):
    """What a customer may know about their complaint."""
    with connect(path) as db:
        case = get_case(db, number)
        return {"status": case["case_status"], "words": STATUS_WORDS[case["case_status"]],
                "team": case["final_category"], "priority": case["priority"],
                "responded": case["first_response_at"] is not None}
