"""The chat window at the bottom right of the customer page. chatbot.py decides the answers."""

import re
from html import escape

import streamlit as st

import chatbot
import ui_design as ui
from cases import ticket_code
from ui_shared import get_ml, get_router


def current_chat():
    if "chat" not in st.session_state:
        st.session_state["chat"] = chatbot.start()
    return st.session_state["chat"]


def open_chat(topic=None):
    st.session_state["chat_open"] = True
    if topic:
        chatbot.choose_topic(current_chat(), topic)


def close_chat():
    st.session_state["chat_open"] = False


def press(label):
    st.session_state["chat_pressed"] = label


def bubble(who, text):
    """One message as HTML. Everything is escaped; only **bold** in the assistant's own words is kept."""
    body = escape(text)
    if who in ("assistant", "code"):
        body = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", body)
    name = "<small>Support team</small>" if who == "staff" else ""
    return f'<div class="msg {who}">{name}{body}</div>'


def conversation(chat):
    @st.fragment(run_every="5s" if chat["step"] == "open" else None)
    def show():
        """While a complaint is open, this looks for staff replies by itself."""
        chatbot.staff_news(chat)
        ui.draw("".join(bubble(who, text) for who, text in chat["messages"]))

    with st.container(height=330, border=False, key="chat_messages", autoscroll=True):
        show()


def panel(chat):
    with st.container(key="chat_panel", gap="small"):
        with st.container(key="chat_head", horizontal=True, vertical_alignment="center"):
            ui.draw("<b>ResolveIQ support</b><p>Automated assistant. Our staff reply here too.</p>")
            st.button("", icon=":material/close:", key="chat_close", type="tertiary", help="Close the chat",
                      on_click=close_chat)
        if chat.get("code"):   # stays in view, however long the conversation gets
            with st.container(key="chat_code", gap=None):
                st.caption("Save your complaint number and tracking code:")
                st.code(f"{ticket_code(chat['number'])}   {chat['code']}", language=None)
        messages = st.container()
        buttons = st.container(horizontal=True, key="chat_options", gap="small")
        typed = st.session_state.pop("chat_pressed", None)
        typed = st.chat_input("Type your message", key="chat_text", max_chars=4000, submit_mode="disable") or typed
        if typed:
            with messages, st.spinner("One moment..."):
                chatbot.staff_news(chat)   # keep the messages in the right order
                chatbot.answer(chat, typed, get_router(), get_ml())
            st.rerun()   # the options and the automatic refresh depend on the new step
        with messages:
            conversation(chat)
        with buttons:
            for label in chat["options"]:
                st.button(label, key=f"chat_{label}", on_click=press, args=(label,))


def launcher(chat):
    @st.fragment(run_every="5s" if chat["step"] == "open" else None)
    def show():
        new = chatbot.unread(chat)
        with st.container(key="chat_new" if new else "chat_launcher"):
            words = f"{new} new repl{'y' if new == 1 else 'ies'}" if new else "Chat with us"
            if st.button(words, icon=":material/forum:", key="chat_start", type="primary", on_click=open_chat):
                st.rerun()   # the button is in a fragment, and the panel is outside it

    show()


def chat_widget():
    chat = current_chat()
    if st.session_state.get("chat_open"):
        panel(chat)
    else:
        launcher(chat)
    # Load both models while the customer is still reading, so the first answer is quick.
    get_router()
    get_ml()
