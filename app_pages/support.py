"""The customer chat. Works without signing in; chatbot.py decides the answers."""

from html import escape

import streamlit as st

import chatbot
import ui_design as ui
from ui_shared import get_ml, get_router


AVATARS = {"assistant": ":material/smart_toy:", "quote": ":material/smart_toy:",
           "staff": ":material/support_agent:", "user": ":material/person:"}

chat = st.session_state.setdefault("chat", chatbot.start())


def draw_message(who, text):
    with st.chat_message("user" if who == "user" else "assistant", avatar=AVATARS[who]):
        if who == "assistant":
            st.markdown(text)      # written by chatbot.py
        elif who == "staff":
            ui.draw(f'<b>Support team</b><p style="white-space:pre-wrap">{escape(text)}</p>')
        else:                      # typed by the customer, so it is escaped
            ui.draw(f'<p class="{"quote" if who == "quote" else ""}" style="white-space:pre-wrap">{escape(text)}</p>')


@st.fragment(run_every="5s" if chat["step"] == "open" else None)
def conversation():
    """The messages. While a complaint is open it looks for staff replies by itself."""
    chatbot.staff_news(chat)
    with st.container(height=470, key="chat_box"):
        for who, text in chat["messages"]:
            draw_message(who, text)


def press(label):
    st.session_state["chat_pressed"] = label


_, middle, _ = st.columns([1, 3, 1])
with middle:
    ui.title("Customer support", "Tell us about your problem, or check a complaint you already made.")
    typed = st.session_state.pop("chat_pressed", None)
    messages = st.container()
    buttons = st.container(horizontal=True)
    typed = st.chat_input("Type your message", key="chat_text", max_chars=4000, submit_mode="disable") or typed
    if typed:
        with st.spinner("One moment..."):
            chatbot.staff_news(chat)   # keep the messages in the right order
            chatbot.answer(chat, typed, get_router(), get_ml())
        st.rerun()   # the options and the automatic refresh depend on the new step
    with messages:
        conversation()
    with buttons:
        for label in chat["options"]:
            st.button(label, key=f"chat_{label}", on_click=press, args=(label,))
    st.caption("This assistant is an automated helper that follows fixed rules. Close this page and the "
               "conversation is gone, but your complaint stays saved.")

# Load both models while the customer is still typing, so the first answer is quick.
get_router()
get_ml()
