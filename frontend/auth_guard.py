from collections.abc import Mapping
import time
from typing import NoReturn

import httpx
import streamlit as st

from backend.auth_service import (
    AdminProfile,
    AuthSession,
    _validate_admin_api_url,
    load_supabase_config,
)
from backend.session_store import SESSION_COOKIE_NAME, SESSION_ID_PATTERN

AUTH_SESSION_KEY = "nilm_admin_auth"
SESSION_VERIFY_TTL_SECONDS = 30.0
_SESSION_HTTP_CLIENT = httpx.Client(
    timeout=15.0,
    follow_redirects=False,
    trust_env=False,
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
)

_LEGACY_TOKEN_CLEANUP_JS = """
let cleanupDone = false

export default function () {
  if (cleanupDone) return
  cleanupDone = true
  try {
    window.localStorage.removeItem("nilm_admin_supabase_session")
  } catch (_err) {}
}
"""

_LEGACY_TOKEN_CLEANUP = st.components.v2.component(
    "legacy_supabase_token_cleanup",
    html="<div></div>",
    css=":host { display: none; }",
    js=_LEGACY_TOKEN_CLEANUP_JS,
)


def clear_legacy_browser_tokens() -> None:
    _LEGACY_TOKEN_CLEANUP(key="legacy_supabase_token_cleanup")


def _session_cookie_value() -> str:
    cookies = st.context.cookies
    if not isinstance(cookies, Mapping):
        return ""
    value = cookies.get(SESSION_COOKIE_NAME, "")
    return value if isinstance(value, str) else ""


def _show_session_api_error(message: str) -> NoReturn:
    st.error(message, icon=":material/error:")
    st.stop()


def _session_api_request(method: str, path: str, payload: dict) -> httpx.Response:
    config = load_supabase_config()
    if len(config.session_api_key) < 32:
        _show_session_api_error(
            "Persistent sign-in is not configured. Set the session API key."
        )
    if not _validate_admin_api_url(config.admin_api_url):
        _show_session_api_error("The persistent session API URL is invalid.")

    try:
        return _SESSION_HTTP_CLIENT.request(
            method,
            f"{config.admin_api_url.rstrip('/')}{path}",
            headers={"X-NILM-Session-API-Key": config.session_api_key},
            json=payload,
        )
    except httpx.HTTPError:
        _show_session_api_error(
            "The persistent session service could not be reached. Please try again."
        )


def _session_from_response(response: httpx.Response) -> AuthSession:
    if response.status_code != 200:
        _show_session_api_error(
            "The persistent session service returned an unexpected response."
        )
    try:
        data = response.json()
        return AuthSession(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            admin=AdminProfile(**data["admin"]),
        )
    except (KeyError, TypeError, ValueError):
        _show_session_api_error(
            "The persistent session service returned invalid session data."
        )


def _cache_session(session_id: str, auth_session: AuthSession) -> None:
    st.session_state[AUTH_SESSION_KEY] = {
        "session_id": session_id,
        "access_token": auth_session.access_token,
        "refresh_token": auth_session.refresh_token,
        "verified_at": time.monotonic(),
        "admin": {
            "id": auth_session.admin.id,
            "auth_user_id": auth_session.admin.auth_user_id,
            "full_name": auth_session.admin.full_name,
            "email": auth_session.admin.email,
            "role": auth_session.admin.role,
            "created_at": auth_session.admin.created_at,
        },
    }


def _cached_session(stored: dict, session_id: str) -> AuthSession | None:
    verified_at = stored.get("verified_at")
    admin_data = stored.get("admin")
    if (
        stored.get("session_id") != session_id
        or not isinstance(verified_at, (int, float))
        or not isinstance(admin_data, dict)
        or time.monotonic() - verified_at > SESSION_VERIFY_TTL_SECONDS
    ):
        return None
    return AuthSession(
        access_token=str(stored.get("access_token", "")),
        refresh_token=str(stored.get("refresh_token", "")),
        admin=AdminProfile(**admin_data),
    )


def get_authenticated_admin(*, force_verify: bool = False) -> AuthSession | None:
    session_id = _session_cookie_value()
    stored = st.session_state.get(AUTH_SESSION_KEY)
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        st.session_state.pop(AUTH_SESSION_KEY, None)
        return None

    if isinstance(stored, dict) and not force_verify:
        cached = _cached_session(stored, session_id)
        if cached is not None:
            return cached

    response = _session_api_request(
        "POST",
        "/internal/auth/session",
        {"session_id": session_id},
    )
    if response.status_code == 401:
        st.session_state.pop(AUTH_SESSION_KEY, None)
        return None

    verified = _session_from_response(response)
    _cache_session(session_id, verified)
    return verified


def set_auth_session(auth_session: AuthSession) -> None:
    session_id = _session_cookie_value()
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        _show_session_api_error(
            "The persistent session cookie is missing. Please sign in again."
        )

    response = _session_api_request(
        "PUT",
        "/internal/auth/session",
        {
            "session_id": session_id,
            "access_token": auth_session.access_token,
            "refresh_token": auth_session.refresh_token,
        },
    )
    if response.status_code == 401:
        st.session_state.pop(AUTH_SESSION_KEY, None)
        _show_session_api_error("Your session expired. Please sign in again.")

    updated = _session_from_response(response)
    _cache_session(session_id, updated)


def require_admin(
    allowed_roles: tuple[str, ...] = ("admin", "super_admin"),
    *,
    force_verify: bool = False,
) -> AuthSession:
    session = get_authenticated_admin(force_verify=force_verify)
    if session is None or session.admin.role not in allowed_roles:
        st.error(
            "Unauthorized access. Please sign in with an authorized administrator account.",
            icon=":material/lock:",
        )
        st.stop()
    return session
