import tempfile
from pathlib import Path

import streamlit as st

import ui_design as ui
from accounts import ROLES, AccountError, change_password, create_user, get_user, load_users, update_user
from backup import BackupError, create_backup, list_backups, restore_backup
from cases import CaseError, load_settings, save_settings
from session import current_user
from tickets import initialize_tickets


user = current_user()
me, admin = user["username"], user["role"] == "admin"
ui.title("Settings", "Your password, and for admins the users, response targets and backups." if admin else "Your account.")
if "settings_message" in st.session_state:
    st.success(st.session_state.pop("settings_message"), icon=":material/task_alt:")


def finish(message):
    st.session_state["settings_message"] = message
    st.rerun()


tabs = st.tabs(["My password", "Users", "Response targets", "Backup"] if admin else ["My password"])

with tabs[0]:
    with st.form("own_password", clear_on_submit=True):
        old = st.text_input("Current password", type="password", key="own_old", autocomplete="current-password")
        new = st.text_input("New password", type="password", key="own_new", autocomplete="new-password")
        again = st.text_input("New password again", type="password", key="own_again", autocomplete="new-password")
        if st.form_submit_button("Change password", type="primary"):
            try:
                if new != again:
                    raise AccountError("The two new passwords are not the same.")
                change_password(me, new, me, old)
            except AccountError as error:
                st.error(str(error))
            else:
                st.session_state["user"] = (me, get_user(me)["stamp"])   # stay signed in here
                finish("Your password was changed.")

if not admin:
    ui.stop()

with tabs[1]:
    users = load_users()
    st.dataframe(
        users.assign(role=users["role"].map(ROLES), active=users["active"].astype(bool)), hide_index=True,
        column_config={"username": "Username", "name": "Name", "role": "Role",
                       "active": st.column_config.CheckboxColumn("Active"), "created_at": "Created"},
        alt="User accounts")
    left, right = st.columns(2, gap="large")
    with left:
        with st.form("add_user", clear_on_submit=False):
            st.markdown("**Add a user**")
            name = st.text_input("Name", key="add_name")
            username = st.text_input("Username", key="add_username", autocomplete="off")
            password = st.text_input("First password", type="password", key="add_password", autocomplete="new-password",
                                     help="Tell it to them in person. They can change it here.")
            role = st.segmented_control("Role", list(ROLES), default="agent", required=True, format_func=ROLES.get,
                                        key="add_role")
            if st.form_submit_button("Add user", type="primary"):
                try:
                    create_user(username, name, password, role, by=me)
                except AccountError as error:
                    st.error(str(error))
                else:
                    for key in ("add_name", "add_username", "add_password"):
                        st.session_state.pop(key, None)
                    finish(f"{username.strip().lower()} can sign in now.")
    with right:
        with st.container(border=True):
            st.markdown("**Change a user**")
            chosen = st.selectbox("User", users["username"], key="edit_user")
            row = users[users["username"] == chosen].iloc[0]
            with st.form(f"edit_{chosen}", border=False):
                role = st.segmented_control("Role", list(ROLES), default=row["role"], required=True, format_func=ROLES.get)
                active = st.toggle("Can sign in", value=bool(row["active"]))
                if st.form_submit_button("Save"):
                    try:
                        update_user(chosen, role, active, me)
                    except AccountError as error:
                        st.error(str(error))
                    else:
                        finish(f"{chosen} was changed.")
            if chosen != me:
                with st.form(f"reset_{chosen}", border=False, clear_on_submit=True):
                    fresh = st.text_input("New password for this user", type="password", autocomplete="new-password")
                    if st.form_submit_button("Reset password"):
                        try:
                            change_password(chosen, fresh, me)
                        except AccountError as error:
                            st.error(str(error))
                        else:
                            finish(f"The password of {chosen} was changed.")

with tabs[2]:
    targets = load_settings()
    with st.form("targets"):
        st.caption("How soon someone should start work on a complaint. These are demonstration targets, "
                   "not commitments of any bank. A change applies to complaints received from now on.")
        high = st.number_input("High priority, minutes", 1, 7 * 24 * 60, targets["target_high"])
        normal = st.number_input("Normal priority, hours", 0.5, 30 * 24.0, targets["target_normal"] / 60, step=0.5)
        if st.form_submit_button("Save targets", type="primary"):
            try:
                save_settings({"target_high": int(high), "target_normal": round(normal * 60)}, me)
            except CaseError as error:
                st.error(str(error))
            else:
                finish("The targets were saved.")

with tabs[3]:
    st.caption("A backup holds every complaint, note, user and log entry. Keep downloaded copies private.")
    if st.button("Back up now", type="primary", icon=":material/save:", key="backup_now"):
        finish(f"Backup saved: {create_backup(me).name}")
    files = list_backups()
    upload = st.file_uploader("Or use a backup file from another place", type="db", key="backup_upload")
    if files or upload:
        with st.container(border=True):
            picked = st.selectbox("Backup", files, format_func=lambda file: file.name, disabled=upload is not None,
                                  placeholder="No backups in the folder yet")
            if picked and not upload:
                st.download_button("Download this backup", picked.read_bytes(), file_name=picked.name,
                                   icon=":material/download:", on_click="ignore")
            st.warning("Restoring replaces all current complaints, users and settings. The current data is backed up "
                       "first. Zendesk tickets made after the backup are forgotten here, so do not send those complaints again.")
            sure = st.checkbox("Yes, replace the current data", key="restore_sure")
            if st.button("Restore", icon=":material/settings_backup_restore:", disabled=not sure, key="restore"):
                try:
                    if upload:
                        with tempfile.TemporaryDirectory() as folder:
                            file = Path(folder) / "uploaded.db"
                            file.write_bytes(upload.getvalue())
                            safety = restore_backup(file, me)
                    else:
                        safety = restore_backup(picked, me)
                except BackupError as error:
                    st.error(str(error))
                else:
                    initialize_tickets()
                    st.session_state.pop("open_case", None)
                    st.session_state.pop("latest", None)
                    finish(f"Restored. The data from before is in {safety.name}.")
