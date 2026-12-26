"""Sign-in screens and the signed-in user of this browser tab.

The sign-in lasts until the tab is closed or reloaded. Every page run checks the
account again, so a switched-off user or a changed password ends it at once.
"""

import streamlit as st

import ui_design as ui
from accounts import MIN_PASSWORD, ROLES, AccountError, create_user, get_user, has_users, log_sign_out, sign_in


def start(username):
    # Nothing from an earlier user of this tab may stay behind.
    st.session_state.clear()
    st.session_state["user"] = (username, get_user(username)["stamp"])


def current_user():
    """The signed-in user as a dict, or None."""
    username, stamp = st.session_state.get("user", (None, None))
    user = get_user(username) if username else None
    return user if user and user["stamp"] == stamp else None


def require_admin():
    """Stop a page that only an admin may use (the menu hides it as well)."""
    user = current_user()
    if user is None or user["role"] != "admin":
        st.error("Only an admin can open this page.", icon=":material/lock:")
        ui.stop()
    return user


def sign_in_page():
    _, middle, _ = st.columns([1, 2, 1])
    with middle:
        if has_users():
            ui.title("Sign in to ResolveIQ", "Use the username and password your admin gave you.")
            with st.form("sign_in"):
                username = st.text_input("Username", key="login_username", autocomplete="username")
                password = st.text_input("Password", type="password", key="login_password",
                                         autocomplete="current-password")
                if st.form_submit_button("Sign in", type="primary", width="stretch", key="login_button"):
                    try:
                        start(sign_in(username, password))
                    except AccountError as error:
                        st.error(str(error), icon=":material/error:")
                    else:
                        st.rerun()
            st.page_link("app_pages/support.py", label="Are you a customer? Get help here",
                         icon=":material/forum:")
            return

        ui.title("Create the admin account",
                 "This is the first start, so there are no users yet. The admin can add support agents later.")
        with st.form("first_admin"):
            name = st.text_input("Your name", key="first_name")
            username = st.text_input("Username", key="first_username", autocomplete="username")
            password = st.text_input("Password", type="password", key="first_password", autocomplete="new-password",
                                     help=f"At least {MIN_PASSWORD} characters.")
            again = st.text_input("Password again", type="password", key="first_again", autocomplete="new-password")
            if st.form_submit_button("Create account", type="primary", width="stretch", key="first_button"):
                try:
                    if password != again:
                        raise AccountError("The two passwords are not the same.")
                    start(create_user(username, name, password, "admin", first=True))
                except AccountError as error:
                    st.error(str(error), icon=":material/error:")
                else:
                    st.rerun()


def sidebar(user):
    with st.sidebar.container(border=True):
        st.markdown(f":material/account_circle: **{ui.literal(user['name'])}**  \n{ROLES[user['role']]}")
        # A new tab is not signed in, so it shows exactly what a customer sees.
        st.link_button("Open customer page", "/support", icon=":material/open_in_new:", width="stretch")
        if st.button("Sign out", icon=":material/logout:", width="stretch", key="sign_out"):
            log_sign_out(user["username"])
            st.session_state.clear()
            st.rerun()
