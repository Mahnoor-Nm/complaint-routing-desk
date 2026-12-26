"""The page for customers: what we can help with, and the chat. Works without signing in."""

import streamlit as st

import ui_design as ui
from cases import load_settings
from chat_widget import chat_widget, open_chat
from chatbot import CHECK, PRODUCTS, in_words


targets = load_settings()

with st.container(key="help_top"):
    ui.draw("<h1>How can we help?</h1><p>Tell us about a problem with your bank, card, loan or credit report. "
            "Our assistant passes it to the right team.</p>")
    with st.container(horizontal=True):
        st.button("Report a problem", icon=":material/edit_note:", key="help_report", type="primary", on_click=open_chat)
        st.button("Check my complaint", icon=":material/search:", key="help_check", on_click=open_chat, args=(CHECK,))

ui.draw('<h2>What is your problem about?</h2><p class="mute">Choose one to start the chat.</p>')
with st.container(horizontal=True, key="help_topics"):
    for name in PRODUCTS:
        st.button(name, key=f"topic_{name}", on_click=open_chat, args=(name,), width="stretch")

ui.draw('<h2>Common questions</h2>')
with st.expander("What happens after I send a complaint?"):
    st.write("You get a complaint number and a tracking code. The complaint goes to the team for your product. "
             "If the right team is not clear, a member of our staff decides.")
with st.expander("How fast will you reply?"):
    st.write(f"Our target for a first reply is {in_words(targets['target_high'])} for urgent complaints and "
             f"{in_words(targets['target_normal'])} for others. Replies appear in the chat.")
with st.expander("How do I read a reply later?"):
    st.write("Open the chat, choose **Check my complaint**, and enter your complaint number and tracking code. "
             "Both are shown when you send the complaint. If you lost the code, our staff can give you a new one.")
with st.expander("What should I not share?"):
    st.write("Never send full card numbers, PINs, security codes or passwords. We don't need them, and the chat "
             "hides the common formats before anything is saved.")

chat_widget()
