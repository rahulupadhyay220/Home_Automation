import streamlit as st

from backend.auth_service import (
    exchange_auth_code,
    is_supabase_configured,
    load_supabase_config,
    request_password_reset,
    resolve_public_auth_url,
    update_user_password,
    verify_recovery_otp,
)

_HASH_BRIDGE_JS = """
export default function (component) {
  const { setTriggerValue } = component
  const hash = window.location.hash || ""
  if (!hash || hash.length < 2) return

  const params = new URLSearchParams(hash.slice(1))
  const accessToken = params.get("access_token")
  const refreshToken = params.get("refresh_token") || ""
  const authType = params.get("type") || ""
  const errorDesc = params.get("error_description") || params.get("error") || ""

  if (accessToken || errorDesc) {
    window.history.replaceState(
      null,
      "",
      window.location.pathname + window.location.search
    )
    setTriggerValue("callback", {
      accessToken: accessToken || "",
      refreshToken,
      authType,
      error: errorDesc,
    })
  }
}
"""

_URL_HASH_BRIDGE = st.components.v2.component(
    "supabase_auth_hash_bridge",
    html="<div></div>",
    js=_HASH_BRIDGE_JS,
)


def _process_recovery_callbacks(cfg) -> None:
    bridge_res = _URL_HASH_BRIDGE(
        key="supabase_hash_bridge",
        on_callback_change=lambda: None,
    )
    payload = bridge_res.callback if hasattr(bridge_res, "callback") else None
    if isinstance(payload, dict):
        if payload.get("error"):
            st.text(f"Supabase link error: {payload['error']}")
        elif payload.get("accessToken") and payload.get("authType") == "recovery":
            st.session_state["recovery_tokens"] = {
                "access_token": payload["accessToken"],
                "refresh_token": payload.get("refreshToken", ""),
            }
            st.rerun()

    qp = st.query_params
    code = qp.get("code")
    token_hash = qp.get("token_hash")
    otp_type = qp.get("type", "recovery")

    if code:
        tokens = exchange_auth_code(str(code), config=cfg)
        st.query_params.clear()
        if tokens:
            st.session_state["recovery_tokens"] = {
                "access_token": tokens[0],
                "refresh_token": tokens[1],
            }
            st.rerun()
        else:
            st.error("Reset link is invalid or expired.", icon=":material/error:")
    elif token_hash:
        tokens = verify_recovery_otp(str(token_hash), str(otp_type), config=cfg)
        st.query_params.clear()
        if tokens:
            st.session_state["recovery_tokens"] = {
                "access_token": tokens[0],
                "refresh_token": tokens[1],
            }
            st.rerun()
        else:
            st.error("Reset link is invalid or expired.", icon=":material/error:")


cfg = load_supabase_config()
configured = is_supabase_configured(cfg)
persistent_login_configured = configured and len(cfg.session_api_key) >= 32

if configured:
    _process_recovery_callbacks(cfg)
    if not persistent_login_configured:
        st.warning(
            "Persistent sign-in is not configured. Set the session API key before signing in.",
            icon=":material/settings_suggest:",
        )
else:
    st.warning(
        "Supabase credentials are not configured yet. Set SUPABASE_URL and SUPABASE_ANON_KEY "
        "in `.env` or environment variables, and apply `supabase/schema.sql` in your Supabase SQL Editor.",
        icon=":material/settings_suggest:",
    )

col_left, col_center, col_right = st.columns([1, 2, 1])

with col_center:
    recovery = st.session_state.get("recovery_tokens")
    if isinstance(recovery, dict) and recovery.get("access_token"):
        with st.container(border=True):
            st.subheader("Set new password")
            st.caption("Complete your Supabase password reset below.")
            with st.form("reset_password_form"):
                new_pwd = st.text_input(
                    "New password (min 8 characters)",
                    type="password",
                )
                confirm_pwd = st.text_input(
                    "Confirm new password",
                    type="password",
                )
                reset_submit = st.form_submit_button(
                    "Update Password",
                    type="primary",
                    icon=":material/lock_reset:",
                    width="stretch",
                )

            if reset_submit:
                if new_pwd != confirm_pwd:
                    st.error("Passwords do not match.", icon=":material/error:")
                else:
                    outcome = update_user_password(
                        recovery["access_token"],
                        recovery.get("refresh_token", ""),
                        new_pwd,
                        config=cfg,
                    )
                    if outcome.ok:
                        st.session_state.pop("recovery_tokens", None)
                        st.success(outcome.message, icon=":material/check_circle:")
                    else:
                        st.text(outcome.message)

            if st.button("Back to Sign In", width="stretch", icon=":material/arrow_back:"):
                st.session_state.pop("recovery_tokens", None)
                st.rerun()
    else:
        tab_login, tab_forgot = st.tabs(["Sign In", "Forgot Password"])

        with tab_login:
            with st.container(border=True):
                st.subheader("Administrator Login")
                st.caption(
                    "Sign in using the authorized Supabase Super Admin credentials."
                )

                _headers = getattr(getattr(st, "context", None), "headers", {}) or {}
                _public_auth_url = resolve_public_auth_url(
                    cfg.auth_url,
                    host=str(_headers.get("host", "")),
                    forwarded_proto=str(_headers.get("x-forwarded-proto", "")),
                )
                st.link_button(
                    "Continue to secure sign in",
                    url=f"{_public_auth_url}/auth/login",
                    type="primary",
                    icon=":material/login:",
                    width="stretch",
                    disabled=not persistent_login_configured,
                )

        with tab_forgot:
            with st.container(border=True):
                st.subheader("Forgot password")
                st.caption(
                    "Enter your registered administrator email address to receive a Supabase password reset link."
                )

                with st.form("forgot_password_form"):
                    reset_email = st.text_input(
                        "Registered email address",
                        placeholder="admin@yourdomain.com",
                        disabled=not configured,
                    )
                    reset_req_submitted = st.form_submit_button(
                        "Send Reset Link",
                        type="primary",
                        icon=":material/mail:",
                        width="stretch",
                        disabled=not configured,
                    )

                if reset_req_submitted:
                    outcome = request_password_reset(reset_email, config=cfg)
                    if outcome.ok:
                        st.success(
                            outcome.message, icon=":material/mark_email_read:"
                        )
                    else:
                        st.text(outcome.message)
