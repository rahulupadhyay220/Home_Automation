import streamlit as st

from backend.auth_service import get_admin_settings, save_admin_settings
from frontend.auth_guard import require_admin

session = require_admin(force_verify=True)
admin = session.admin

st.subheader("Admin profile & session")
with st.container(border=True):
    info_grid = st.grid(4, min_column_width=160, gap="small")
    info_grid.metric("Name", admin.full_name, border=True)
    info_grid.metric("Email", admin.email, border=True)
    info_grid.metric("Role", admin.role, border=True)
    info_grid.metric("Session Status", "Verified", border=True)
    st.caption(f"Supabase Auth User ID: `{admin.auth_user_id}`")

st.subheader("Platform defaults (persisted in Supabase)")
try:
    current_settings = get_admin_settings(
        session.access_token,
        session.refresh_token,
        verified_session=session,
    )
except Exception:
    st.error("Could not read admin settings. No changes were made.")
    st.stop()

with st.container(border=True):
    with st.form("admin_settings_form"):
        default_tariff = st.number_input(
            "Default electricity tariff (₹/kWh)",
            min_value=0.0,
            max_value=999999.99,
            value=float(current_settings.get("default_tariff_inr", 8.0)),
            step=0.5,
        )
        high_load_threshold = st.number_input(
            "High aggregate power alert threshold (W)",
            min_value=500,
            max_value=10000,
            value=int(current_settings.get("high_load_threshold_w", 2000)),
            step=100,
        )
        save_submitted = st.form_submit_button(
            "Save Settings",
            type="primary",
            icon=":material/save:",
        )

    if save_submitted:
        outcome = save_admin_settings(
            session.access_token,
            session.refresh_token,
            default_tariff,
            high_load_threshold,
            setting_id=current_settings.get("id"),
        )
        if outcome.ok:
            st.cache_data.clear()
            st.success(outcome.message, icon=":material/check_circle:")
        else:
            st.text(outcome.message)

st.subheader("Security controls")
with st.container(border=True):
    st.markdown(
        "- **Authentication:** Supabase Auth (`signInWithPassword`, JWT verification via `get_user`, session refresh, `signOut`).\n"
        "- **Authorization (RBAC):** Every protected page verifies `role IN ('admin', 'super_admin')` against `public.admins`.\n"
        "- **Database Protection:** PostgreSQL Row Level Security (RLS) enforced via `private.is_admin()` and `private.is_super_admin()`.\n"
        "- **Provisioning Guard:** Public self-registration is disabled; administrators are provisioned exclusively by a `super_admin` or seeded via SQL."
    )
