import streamlit as st

from backend.auth_service import AuthSession, get_admin_settings, list_admins


@st.cache_data(ttl=60, max_entries=32, show_spinner=False)
def _fetch_admin_settings_cached(
    cache_scope: str,
    _session: AuthSession,
) -> dict:
    return get_admin_settings(
        _session.access_token,
        _session.refresh_token,
        verified_session=_session,
    )


def cached_admin_settings(session: AuthSession) -> dict:
    return _fetch_admin_settings_cached(session.admin.auth_user_id, session)


def clear_admin_settings_cache() -> None:
    _fetch_admin_settings_cached.clear()


@st.cache_data(ttl=30, max_entries=32, show_spinner=False)
def _fetch_admins_cached(
    cache_scope: str,
    _session: AuthSession,
):
    return list_admins(
        _session.access_token,
        _session.refresh_token,
        verified_session=_session,
    )


def cached_list_admins(session: AuthSession):
    return _fetch_admins_cached(session.admin.auth_user_id, session)


def clear_admins_cache() -> None:
    _fetch_admins_cached.clear()
