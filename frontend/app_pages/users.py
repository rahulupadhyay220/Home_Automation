import pandas as pd
import streamlit as st

from backend.auth_service import (
    ALLOWED_ADMIN_ROLES,
    delete_admin,
    list_admins,
    register_admin,
    update_admin_role,
)
from frontend.auth_guard import require_admin

session = require_admin(force_verify=True)
is_super_admin = session.admin.role == "super_admin"

st.subheader("Administrator directory")
st.caption("Manage Supabase administrator accounts and role-based access permissions.")

try:
    admins = list_admins(
        session.access_token,
        session.refresh_token,
        verified_session=session,
    )
except Exception:
    st.error("Failed to load administrators. Please try again.")
    st.stop()

if admins:
    admin_df = pd.DataFrame(
        [
            {
                "Full Name": adm.full_name,
                "Email": adm.email,
                "Role": adm.role,
                "Auth User ID": adm.auth_user_id,
                "Created At": adm.created_at,
            }
            for adm in admins
        ]
    )
    st.dataframe(
        admin_df,
        width="stretch",
        alt="Table of registered administrators and roles",
    )
else:
    st.info("No administrator records returned.")

if not is_super_admin:
    st.info(
        "Your account has the `admin` role. Provisioning new administrators or changing "
        "roles requires a `super_admin` account.",
        icon=":material/shield_lock:",
    )
    st.stop()

st.subheader("Provision new administrator")
with st.container(border=True):
    with st.form("provision_admin_form", clear_on_submit=True):
        new_name = st.text_input("Full name", placeholder="Alex Morgan")
        new_email = st.text_input("Email address", placeholder="alex@yourdomain.com")
        new_password = st.text_input(
            "Temporary password (min 8 characters)", type="password"
        )
        new_role = st.selectbox("Assigned role", list(ALLOWED_ADMIN_ROLES), index=0)
        create_submitted = st.form_submit_button(
            "Create Administrator",
            type="primary",
            icon=":material/person_add:",
        )

    if create_submitted:
        outcome = register_admin(
            new_name,
            new_email,
            new_password,
            role=new_role,
            actor_access_token=session.access_token,
            actor_refresh_token=session.refresh_token,
        )
        if outcome.ok:
            st.success(outcome.message, icon=":material/check_circle:")
            st.rerun()
        else:
            st.text(outcome.message)

other_admins = [
    adm for adm in admins if adm.auth_user_id != session.admin.auth_user_id
]
if other_admins:
    st.subheader("Modify or revoke administrator access")
    with st.container(border=True):
        target = st.selectbox(
            "Select administrator",
            other_admins,
            format_func=lambda adm: f"{adm.full_name} ({adm.email}) [{adm.role}]",
        )

        col_role, col_btn1, col_btn2 = st.columns([2, 1, 1], vertical_alignment="bottom")
        with col_role:
            updated_role = st.selectbox(
                "Target role",
                list(ALLOWED_ADMIN_ROLES),
                index=list(ALLOWED_ADMIN_ROLES).index(target.role),
                key="target_role_select",
            )
        with col_btn1:
            if st.button("Update role", width="stretch", icon=":material/save:"):
                outcome = update_admin_role(
                    session.access_token,
                    session.refresh_token,
                    target.auth_user_id,
                    updated_role,
                )
                if outcome.ok:
                    st.success(outcome.message)
                    st.rerun()
                else:
                    st.text(outcome.message)
        with col_btn2:
            if st.button("Revoke access", width="stretch", icon=":material/person_remove:"):
                outcome = delete_admin(
                    session.access_token,
                    session.refresh_token,
                    target.auth_user_id,
                )
                if outcome.ok:
                    st.success(outcome.message)
                    st.rerun()
                else:
                    st.text(outcome.message)
