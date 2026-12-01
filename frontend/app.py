import importlib
from pathlib import Path
import sys

_APP_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _APP_DIR.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from backend import auth_service

if getattr(auth_service, "_AUTH_SERVICE_VERSION", None) != 7:
    importlib.reload(auth_service)

from frontend import auth_guard

if getattr(auth_guard, "_AUTH_GUARD_VERSION", None) != 2:
    importlib.reload(auth_guard)

from frontend.auth_guard import (
    clear_legacy_browser_tokens,
    get_authenticated_admin,
    set_auth_session,
)
from backend.auth_service import (
    get_supabase_user_details,
    load_supabase_config,
    resolve_public_auth_url,
    update_own_profile,
)

st.set_page_config(
    page_title="NILM Admin Portal",
    page_icon=":material/bolt:",
    layout="wide",
)

clear_legacy_browser_tokens()
session = get_authenticated_admin()
_headers = getattr(getattr(st, "context", None), "headers", {}) or {}
auth_url = resolve_public_auth_url(
    load_supabase_config().auth_url,
    host=str(_headers.get("host", "")),
    forwarded_proto=str(_headers.get("x-forwarded-proto", "")),
)
logout_url = f"{auth_url}/auth/logout"

if session is None:
    login_page = st.Page(
        str(_APP_DIR / "app_pages" / "login.py"),
        title="Admin Login",
        icon=":material/lock:",
        help="Sign in as Super Admin or reset your password via Supabase.",
    )
    page = st.navigation([login_page], position="hidden")
    page.run()
else:
    with st.sidebar:
        st.text(f"Signed in as {session.admin.full_name} ({session.admin.role})")
        st.link_button(
            "Sign out",
            url=logout_url,
            key="admin_signout_btn",
            icon=":material/logout:",
            width="stretch",
        )

    pages = {
        "Operations": [
            st.Page(
                str(_APP_DIR / "app_pages" / "dashboard.py"),
                title="Admin Dashboard",
                icon=":material/electric_meter:",
                default=True,
                help=(
                    "Real-time NILM appliance simulator, AI load disaggregation, "
                    "energy cost analytics, and ON/OFF switching history."
                ),
            ),
            st.Page(
                str(_APP_DIR / "app_pages" / "analytics.py"),
                title="Analytics",
                icon=":material/bar_chart:",
                help=(
                    "Explore the 5,000-row synthetic NILM dataset, activation "
                    "frequencies, power distribution, and model metadata."
                ),
            ),
        ],
        "Administration": [
            st.Page(
                str(_APP_DIR / "app_pages" / "users.py"),
                title="User Management",
                icon=":material/group:",
                help=(
                    "View registered administrators, provision new admin accounts, "
                    "and manage roles (Super Admin only)."
                ),
            ),
            st.Page(
                str(_APP_DIR / "app_pages" / "settings.py"),
                title="Admin Settings",
                icon=":material/settings:",
                help=(
                    "Configure default tariff, high-load alert threshold, and "
                    "inspect active RBAC/RLS security controls."
                ),
            ),
        ],
    }

    page = st.navigation(pages, position="sidebar")

    initials = "".join(
        part[0].upper() for part in session.admin.full_name.split()[:2] if part
    ) or "AD"

    header_left, header_right = st.columns([6, 1], vertical_alignment="center")
    with header_left:
        st.title(f":green[:material/bolt:] {page.title}")
        st.caption(
            "AI-based non-intrusive load monitoring system · Protected Admin Workspace"
        )
    with header_right:
        profile_pop = st.popover(
            initials,
            icon=":material/account_circle:",
            help="Supabase Admin Profile",
            key="header_profile_popover",
            on_change="rerun",
            width="stretch",
        )
        if profile_pop.open:
            with profile_pop:
                st.text(session.admin.full_name)
                st.text(session.admin.email)
                st.badge(
                    session.admin.role,
                    icon=":material/verified_user:",
                    color="green",
                )
                try:
                    sb_user = get_supabase_user_details(
                        session.access_token,
                        session.refresh_token,
                        verified_session=session,
                    )
                    verified_label = (
                        "Verified" if sb_user["email_verified"] else "Pending"
                    )
                    st.text(
                        f"Provider: {sb_user['provider']} · Email: {verified_label}"
                    )
                    st.text(f"Last sign-in: {sb_user['last_sign_in_at'][:19]}")
                    st.text(f"Auth ID: {sb_user['auth_user_id']}")
                except Exception as exc:
                    st.text(f"Profile sync note: {exc}")

                with st.form("header_profile_update_form"):
                    updated_name = st.text_input(
                        "Display name",
                        value=session.admin.full_name,
                    )
                    save_name = st.form_submit_button(
                        "Update Profile",
                        icon=":material/save:",
                        width="stretch",
                    )
                if save_name:
                    res = update_own_profile(
                        session.access_token,
                        session.refresh_token,
                        updated_name,
                    )
                    if res.ok and res.session is not None:
                        set_auth_session(res.session)
                        st.success("Profile updated.")
                        st.rerun()
                    else:
                        st.text(res.message)

                st.link_button(
                    "Sign out",
                    url=logout_url,
                    key="header_signout_btn",
                    icon=":material/logout:",
                    width="stretch",
                )

    page.run()
