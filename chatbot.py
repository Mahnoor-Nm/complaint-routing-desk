"""
The customer chat assistant: which question comes next, and what it says.

It follows fixed rules, with no outside AI service, so every answer can be
explained. It asks for a missing detail only when that helps:
  - the product, when the keyword router is not confident enough
  - when it happened, and what the customer wants, when the text does not say
An urgent complaint skips the last two questions.

A conversation is a plain dict, kept in the browser session by chat_widget.py.
"""

import re

import chats
from cases import CaseError, duration, load_settings, ticket_code
from database import DATABASE_PATH
from privacy import mask
from urgency import detect_urgency


MIN_WORDS = 5
MAX_CHARS = 10000       # the same limit as the Analyze page
MAX_WRONG_CODES = 5

REPORT, CHECK, SEND, CHANGE, SKIP, UNSURE = (
    "Report a problem", "Check my complaint", "Send it", "Start again", "Skip", "I'm not sure")
NO_CODE = "I don't have a code"
STATUS, ANOTHER = "What is the status?", "Report another problem"

# Button -> the sentence added to the complaint. The router reads it like any other sentence.
PRODUCTS = {
    "Bank account": ("Checking or savings account", "This is about my checking or savings account."),
    "Credit or prepaid card": ("Credit card or prepaid card", "This is about my credit card or prepaid card."),
    "Credit report": ("Credit reporting, credit repair services, or other personal consumer reports",
                      "This is about my credit report."),
    "Debt collector": ("Debt collection", "This is about a debt collector."),
    "Money transfer": ("Money transfer, virtual currency, or money service", "This is about a money transfer."),
    "Mortgage": ("Mortgage", "This is about my mortgage."),
    "Payday or personal loan": ("Payday loan, title loan, or personal loan",
                                "This is about a payday loan or personal loan."),
    "Student loan": ("Student loan", "This is about my student loan."),
    "Vehicle loan or lease": ("Vehicle loan or lease", "This is about my vehicle loan or lease."),
}
PRODUCT_NAMES = {category: name for name, (category, _) in PRODUCTS.items()}
WHEN = {"Today": "It happened today.", "This week": "It happened this week.",
        "This month": "It happened this month.", "Longer ago": "It happened more than a month ago."}

HELLO = re.compile(r"\W*(?:hi+|hello+|hey+|salam|assala\w*(?: o)?(?: \w*alaikum)?|good (?:morning|afternoon|evening))"
                   r"(?: there)?\W*", re.IGNORECASE)
THANKS = re.compile(r"\W*(?:ok(?:ay)?|thanks?(?: you)?(?: (?:so|very) much)?|thank u|great|bye|goodbye|no|nothing(?: else)?)"
                    r"(?:[\s,!.]+(?:thanks?|thank you|bye))?\W*", re.IGNORECASE)
WANTS_STATUS = re.compile(r"\b(?:status of|check (?:on )?(?:my|the|a) (?:complaint|ticket|case)|"
                          r"track(?:ing)? (?:my|the|a) (?:complaint|ticket|case)|what is the status|any (?:update|news)|"
                          r"riq-?\d+)\b", re.IGNORECASE)
WANTS_PERSON = re.compile(r"\b(?:talk|speak|chat|connect me) (?:to|with) (?:an? |the |your )?"
                          r"(?:real |live )?(?:human|person|agent|someone|staff|representative)\b", re.IGNORECASE)
LOST_CODE = re.compile(r"\b(?:no|not|don'?t|haven'?t|didn'?t|never|lost|lose|forgot|forgotten|where|what|which)\b",
                       re.IGNORECASE)
HAS_TIME = re.compile(r"\b(?:today|tonight|yesterday|ago|last|since|this (?:morning|week|month|year)|recently|"
                      r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|january|february|march|april|june|july|august|"
                      r"september|october|november|december|(?:19|20)\d\d|(?:days?|weeks?|months?|years?) (?:now|later))\b",
                      re.IGNORECASE)
HAS_WISH = re.compile(r"\b(?:i (?:just )?(?:want|need|would like|demand|expect)|i'd like|please|asking for|"
                      r"(?:give|get|send) (?:me )?my money back)\b", re.IGNORECASE)


def say(chat, text, options=()):
    chat["messages"].append(("assistant", text))
    chat["options"] = list(options)


def start():
    chat = {"messages": [], "options": [], "step": "problem", "parts": [], "asked": [], "wrong": 0,
            "number": None, "seen": 0, "own": [], "topic": None, "code": None}
    say(chat, "Hello! I'm the ResolveIQ assistant, an automated helper. Tell me what went wrong in your own words, "
              "and I'll pass it to the right team. Please don't share card numbers, PINs or passwords.",
        [REPORT, CHECK])
    return chat


def in_words(minutes):
    """A response target for customers: '30 minutes', '24 hours'."""
    if minutes % 60 or minutes > 48 * 60:
        return f"{minutes} minutes" if minutes < 60 else duration(minutes)
    return f"{minutes // 60} hour{'' if minutes == 60 else 's'}"


def complaint_text(chat):
    return " ".join(part if part[-1] in ".!?" else part + "." for part in chat["parts"])


def restart(chat, words="No problem. Please tell me what went wrong."):
    chat.update(step="problem", parts=[], asked=[], number=None, seen=0, topic=None, code=None)
    say(chat, words, [CHECK])


def ask_number(chat):
    chat["step"] = "number"
    chat["code"] = None
    say(chat, "I need two things: your complaint number, such as RIQ-0012, and your tracking code. You got both in "
              "this chat when you sent the complaint. Please type the number first.", [NO_CODE, REPORT])


def explain_code(chat):
    chat["step"] = "number"
    say(chat, "The tracking code is shown in this chat right after you send a complaint, together with the number. "
              "It keeps your complaint private, so I can't show anything with the number alone.\n\n"
              "If you lost the code, or if our staff wrote the complaint down for you, please ask our staff for a new "
              "code. If you have not sent a complaint yet, choose **Report a problem**.", [CHECK, REPORT])


def choose_topic(chat, topic):
    """A button outside the chat: check a complaint, or start one about a product."""
    if topic == CHECK:
        ask_number(chat)
    else:
        restart(chat, f"You chose **{topic}**. Please tell me what went wrong, with as much detail as you can.")
        chat["topic"] = topic


def next_question(chat, router):
    """Ask for the first missing detail, or show the complaint for a last check."""
    text = complaint_text(chat)
    result, urgent = router.route(text), detect_urgency(text)[0] == "High"

    if result["status"] != "assigned" and "product" not in chat["asked"]:
        chat["asked"].append("product")
        chat["step"] = "product"
        if result["status"] == "unassigned":
            names = list(PRODUCTS)
        else:
            names = [PRODUCT_NAMES[c] for c, _ in result["top_alternatives"]]
        say(chat, "Which product is this about?", [*names, UNSURE])
    elif not urgent and "when" not in chat["asked"] and not HAS_TIME.search(text):
        chat["asked"].append("when")
        chat["step"] = "when"
        say(chat, "When did this happen?", [*WHEN, SKIP])
    elif not urgent and "wish" not in chat["asked"] and not HAS_WISH.search(text):
        chat["asked"].append("wish")
        chat["step"] = "wish"
        say(chat, "What would you like us to do about it?", [SKIP])
    else:
        chat["step"] = "confirm"
        chat["messages"] += [("assistant", "Here is what I'll send:"), ("quote", text)]
        say(chat, "Is that right? You can also type something to add.", [SEND, CHANGE])


def add_part(chat, text, router):
    if len(complaint_text(chat)) + len(text) > MAX_CHARS:
        say(chat, "That is too long for one complaint. Please shorten it.", chat["options"])
        return
    chat["parts"].append(text)
    if chat["topic"]:   # chosen on the page before the chat started
        chat["parts"].append(PRODUCTS[chat["topic"]][1])
        chat["asked"].append("product")
        chat["topic"] = None
    next_question(chat, router)


def send(chat, router, ml, path):
    number, code = chats.register(complaint_text(chat), router, ml, path)
    view, targets = chats.customer_view(number, path), load_settings(path)
    chat.update(step="open", number=number, seen=0, parts=[], code=code)
    high = view["priority"] == "High"
    team = (f"I've sent it to our {PRODUCT_NAMES[view['team']].lower()} team." if view["team"]
            else "One of our staff will read it and choose the right team.")
    say(chat, "Thank you, your complaint is saved. **Please write down these two things now.** You need both to check "
              "your complaint later, and the code can't be shown again after you close or refresh this page.")
    chat["messages"].append(("code", f"Complaint number: **{ticket_code(number)}**\nTracking code: **{code}**"))
    lines = [team]
    lines.append(f"It is marked **{'urgent' if high else 'normal priority'}**. Our target for a first reply is "
                 f"{in_words(targets['target_high' if high else 'target_normal'])}. Replies appear in this chat.")
    if high:
        lines.append("If someone may be using your card or account right now, also call your bank on the number "
                     "printed on your card.")
    say(chat, "\n\n".join(lines), [STATUS, ANOTHER])


def show_status(chat, path):
    view = chats.customer_view(chat["number"], path)
    team = f" Team: {PRODUCT_NAMES.get(view['team'], view['team'])}." if view["team"] else ""
    say(chat, f"{ticket_code(chat['number'])}: **{view['status']}**. {view['words']}{team}", [STATUS, ANOTHER])


def answer(chat, typed, router, ml=None, path=DATABASE_PATH):
    """Handle one customer message or button and add the assistant's answer to `chat`."""
    text = mask(typed.strip())
    if not text:
        return
    step = chat["step"]
    # A tracking code is a secret, so it is not repeated on the screen.
    chat["messages"].append(("user", "••••-••••" if step == "code" and not LOST_CODE.search(text) and text not in (REPORT, CHECK) else text))
    if text != typed.strip():
        say(chat, "I hid a sensitive detail in your message. We never need full card numbers, PINs or passwords.",
            chat["options"])
    try:
        _answer(chat, step, text, router, ml, path)
    except (chats.ChatError, CaseError) as error:
        say(chat, str(error), chat["options"])


def _answer(chat, step, text, router, ml, path):
    if text in (REPORT, ANOTHER):
        restart(chat, "I'm sorry you had a problem. Please tell me what went wrong, with as much detail as you can.")
    elif text == CHECK or (step == "problem" and not chat["parts"] and len(text.split()) <= 8
                           and WANTS_STATUS.search(text)):
        ask_number(chat)

    elif text == NO_CODE or (step in ("number", "code") and LOST_CODE.search(text)):
        explain_code(chat)
    elif step == "number":
        found = re.search(r"\d{1,9}", text)
        if not found:
            say(chat, "I need the number, such as RIQ-0012.", [NO_CODE, REPORT])
            return
        chat["number"], chat["step"] = int(found.group()), "code"
        say(chat, "Now your tracking code. It has 8 letters and numbers, such as ABCD-2345, and was shown together with your "
                  "complaint number.", [NO_CODE, REPORT])
    elif step == "code":
        if chat["wrong"] >= MAX_WRONG_CODES:
            raise chats.ChatError("There were too many wrong tries in this chat. Please try again later.")
        code = re.search(r"[a-z0-9]{4}[\s-]?[a-z0-9]{4}(?=\W*$)", text, re.IGNORECASE)
        if code and chats.find(chat["number"], code.group(), path):
            chat.update(step="open", seen=0, wrong=0)
            show_status(chat, path)
        else:
            chat["wrong"] += 1
            chat["step"] = "number"
            say(chat, "That number and code don't match. Please type your complaint number again.", [NO_CODE, REPORT])

    elif step == "open":
        if text == STATUS or (len(text.split()) <= 8 and WANTS_STATUS.search(text)):
            show_status(chat, path)
        elif THANKS.fullmatch(text):
            say(chat, "You're welcome. Come back any time with your number and tracking code.", [STATUS, ANOTHER])
        else:
            saved, raised = chats.customer_message(chat["number"], text, path)
            chat["own"].append(saved)
            say(chat, f"I've added that to {ticket_code(chat['number'])}."
                + (" It sounds urgent, so I marked the complaint as urgent." if raised else ""), [STATUS, ANOTHER])

    elif step == "confirm":
        if text == SEND or re.fullmatch(r"\W*(?:yes|yep|yeah|ok(?:ay)?|correct|right|send(?: it)?)\W*", text, re.IGNORECASE):
            send(chat, router, ml, path)
        elif text == CHANGE or re.fullmatch(r"\W*(?:no|wrong|start (?:again|over))\W*", text, re.IGNORECASE):
            restart(chat)
        else:
            add_part(chat, text, router)

    elif step == "product":
        if text == UNSURE:
            next_question(chat, router)
        else:
            add_part(chat, PRODUCTS[text][1] if text in PRODUCTS else text, router)
    elif step in ("when", "wish"):
        if text == SKIP or re.fullmatch(r"\W*(?:skip|no|nothing)\W*", text, re.IGNORECASE):
            next_question(chat, router)
        else:
            add_part(chat, WHEN.get(text, text), router)

    elif WANTS_PERSON.search(text) and len(text.split()) <= 10:
        say(chat, "Our staff read every complaint and reply in this chat. Tell me what went wrong first, "
                  "so I can pass it to the right person.", [CHECK])
    elif HELLO.fullmatch(text):
        say(chat, "Hello! What went wrong?", [CHECK])
    elif THANKS.fullmatch(text):
        say(chat, "You're welcome. If something went wrong, just tell me about it.", [REPORT, CHECK])
    elif len(complaint_text(chat).split()) + len(text.split()) < MIN_WORDS:
        chat["parts"].append(text)
        say(chat, "Please tell me a little more. What happened, and with which company or product?")
    else:
        add_part(chat, text, router)


def unread(chat, path=DATABASE_PATH):
    """How many staff replies the customer has not seen, because the chat window is closed."""
    if chat["step"] != "open":
        return 0
    return sum(m["author"] is not None for m in chats.load_messages(chat["number"], chat["seen"], path))


def staff_news(chat, path=DATABASE_PATH):
    """Add messages saved since the last look to an open conversation. Returns how many there were."""
    if chat["step"] != "open":
        return 0
    new = chats.load_messages(chat["number"], chat["seen"], path)
    for message in new:
        chat["seen"] = message["id"]
        if message["id"] in chat["own"]:
            continue   # typed in this window, so it is already shown
        if message["author"] is None:
            chat["messages"].append(("user", message["body"]))   # typed earlier, or in another window
        else:
            chat["messages"].append(("staff", message["body"]))
    return len(new)
