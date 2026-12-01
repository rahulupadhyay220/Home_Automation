from dataclasses import dataclass
import math
import os
import re
import uuid
from typing import Any
from urllib.parse import urlsplit

import httpx

try:
    from supabase import Client, create_client
    from supabase.lib.client_options import SyncClientOptions
except ImportError:  # pragma: no cover
    # Minimal stubs for test environment when the real supabase package is absent.
    class Client:  # pylint: disable=too-few-public-methods
        pass

    def create_client(url: str, key: str, options=None):  # type: ignore
        """Return a dummy client object. In production the real supabase client is used.
        The tests only need the function to exist; they never call it.
        """
        return Client()

    class SyncClientOptions:  # pylint: disable=too-few-public-methods
        def __init__(self, **kwargs):
            pass
try:
    from .env_loader import load_local_env
except ImportError:  # pragma: no cover
    from env_loader import load_local_env

load_local_env()

ALLOWED_ADMIN_ROLES = ("admin", "super_admin")
_AUTH_SERVICE_VERSION = 7
_EMAIL_RE = re.compile(
    r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?"
    r"(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SupabaseConfig:
    url: str
    anon_key: str
    redirect_url: str = "http://localhost:8501"
    admin_api_url: str = "http://127.0.0.1:8000"
    auth_url: str = "http://127.0.0.1:8000"
    session_api_key: str = ""


@dataclass(frozen=True)
class AdminProfile:
    id: str
    auth_user_id: str
    full_name: str
    email: str
    role: str
    created_at: str = ""


@dataclass(frozen=True)
class AuthSession:
    access_token: str
    refresh_token: str
    admin: AdminProfile


@dataclass(frozen=True)
class AuthOutcome:
    ok: bool
    message: str
    session: AuthSession | None = None
    admin: AdminProfile | None = None


def _is_loopback_hostname(hostname: str) -> bool:
    clean = hostname.strip().lower().strip("[]")
    return clean in {"localhost", "127.0.0.1", "::1"}


def _is_loopback_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return bool(parsed.hostname and _is_loopback_hostname(parsed.hostname))


def resolve_public_auth_url(
    configured_url: str,
    *,
    host: str = "",
    forwarded_proto: str = "",
) -> str:
    """Resolve the browser-reachable auth origin, avoiding loopback URLs on deployed hosts."""
    cleaned = configured_url.strip().rstrip("/")
    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")

    if cleaned and not _is_loopback_url(cleaned):
        return cleaned

    host_value = host.split(",")[0].strip()
    if host_value:
        host_only = urlsplit(f"//{host_value}").hostname or ""
        if host_only and not _is_loopback_hostname(host_only):
            proto = forwarded_proto.split(",")[0].strip().lower()
            if proto not in {"http", "https"}:
                proto = "https" if ":" not in host_value else "http"
            return f"{proto}://{host_value}"

    if render_url and not _is_loopback_url(render_url):
        return render_url

    return cleaned or "http://127.0.0.1:8000"


def load_supabase_config() -> SupabaseConfig:
    secrets_section: dict[str, Any] = {}
    try:
        import streamlit as st

        if "supabase" in st.secrets:
            secrets_section = dict(st.secrets["supabase"])
    except Exception:
        secrets_section = {}

    public_origin = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    url = str(secrets_section.get("url") or os.getenv("SUPABASE_URL", "")).strip()
    anon_key = str(
        secrets_section.get("anon_key") or os.getenv("SUPABASE_ANON_KEY", "")
    ).strip()
    redirect_url = str(
        secrets_section.get("redirect_url")
        or os.getenv("SUPABASE_REDIRECT_URL")
        or public_origin
        or "http://localhost:8501"
    ).strip()
    admin_api_url = str(
        secrets_section.get("admin_api_url")
        or os.getenv("NILM_ADMIN_API_URL", "http://127.0.0.1:8000")
    ).strip()
    auth_url = str(
        secrets_section.get("auth_url")
        or os.getenv("NILM_AUTH_PUBLIC_URL")
        or public_origin
        or "http://127.0.0.1:8000"
    ).strip()
    session_api_key = str(
        secrets_section.get("session_api_key")
        or os.getenv("NILM_SESSION_API_KEY", "")
    ).strip()

    return SupabaseConfig(
        url=url,
        anon_key=anon_key,
        redirect_url=redirect_url,
        admin_api_url=admin_api_url,
        auth_url=auth_url,
        session_api_key=session_api_key,
    )


def is_supabase_configured(config: SupabaseConfig | None = None) -> bool:
    cfg = config or load_supabase_config()
    return bool(
        cfg.url
        and cfg.anon_key
        and "your-project-ref" not in cfg.url
        and "your-supabase-anon-key" not in cfg.anon_key
    )


def create_supabase_client(
    config: SupabaseConfig | None = None,
) -> Client:
    cfg = config or load_supabase_config()
    if not cfg.url or not cfg.anon_key:
        raise RuntimeError(
            "Supabase credentials are not configured. Set [supabase] in .streamlit/secrets.toml or SUPABASE_URL / SUPABASE_ANON_KEY."
        )
    options = SyncClientOptions(auto_refresh_token=False, persist_session=False)
    return create_client(cfg.url, cfg.anon_key, options=options)


def _clean_admin_name(full_name: str) -> str:
    return " ".join(full_name.split())


def _valid_admin_name(full_name: str) -> bool:
    return bool(
        full_name
        and len(full_name) <= 100
        and not any(ord(char) < 32 or ord(char) == 127 for char in full_name)
    )


def _valid_email(email: str) -> bool:
    return len(email) <= 254 and bool(_EMAIL_RE.fullmatch(email))


def _valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        return False
    return True


def _validate_admin_api_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        return False
    if parsed.scheme == "http" and parsed.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        return False
    return True


def _profile_from_row(row: dict[str, Any]) -> AdminProfile:
    return AdminProfile(
        id=str(row.get("id", "")),
        auth_user_id=str(row.get("auth_user_id", "")),
        full_name=str(row.get("full_name", "")),
        email=str(row.get("email", "")),
        role=str(row.get("role", "")),
        created_at=str(row.get("created_at", "")),
    )


def _fetch_admin_profile(
    client: Client,
    auth_user_id: str,
    access_token: str,
) -> AdminProfile | None:
    client.postgrest.auth(access_token)
    response = (
        client.table("admins")
        .select("id, auth_user_id, full_name, email, role, created_at")
        .eq("auth_user_id", auth_user_id)
        .limit(1)
        .execute()
    )
    rows = response.data or []
    if not rows:
        return None
    profile = _profile_from_row(rows[0])
    if profile.role not in ALLOWED_ADMIN_ROLES:
        return None
    return profile


def sign_in_admin(
    email: str,
    password: str,
    *,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    clean_email = email.strip().lower()
    if not _valid_email(clean_email) or not password or len(password) > 128:
        return AuthOutcome(ok=False, message="Invalid email or password.")

    cfg = config or load_supabase_config()
    if not is_supabase_configured(cfg):
        return AuthOutcome(
            ok=False,
            message="Supabase is not configured. Add your project URL and anon key first.",
        )

    client = create_supabase_client(cfg)
    try:
        auth_response = client.auth.sign_in_with_password(
            {"email": clean_email, "password": password}
        )
    except Exception as exc:
        return AuthOutcome(ok=False, message=f"Authentication failed: {exc}")

    user = getattr(auth_response, "user", None)
    session = getattr(auth_response, "session", None)
    if not user or not session or not getattr(session, "access_token", None):
        return AuthOutcome(ok=False, message="Invalid email or password.")

    try:
        profile = _fetch_admin_profile(client, str(user.id), session.access_token)
    except Exception as exc:
        return AuthOutcome(ok=False, message=f"Admin role check failed: {exc}")

    if profile is None:
        try:
            client.auth.sign_out()
        except Exception:
            pass
        return AuthOutcome(
            ok=False,
            message="Access denied: this account is not an authorized administrator.",
        )

    return AuthOutcome(
        ok=True,
        message="Signed in successfully.",
        session=AuthSession(
            access_token=session.access_token,
            refresh_token=session.refresh_token or "",
            admin=profile,
        ),
        admin=profile,
    )


def register_admin(
    full_name: str,
    email: str,
    password: str,
    *,
    role: str = "admin",
    actor_access_token: str | None = None,
    actor_refresh_token: str | None = None,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    clean_name = _clean_admin_name(full_name)
    clean_email = email.strip().lower()

    if not _valid_admin_name(clean_name):
        return AuthOutcome(ok=False, message="Enter a name of 1 to 100 characters.")
    if not _valid_email(clean_email):
        return AuthOutcome(ok=False, message="Enter a valid email address.")
    if len(password) < 8 or len(password) > 128:
        return AuthOutcome(
            ok=False, message="Password must be between 8 and 128 characters long."
        )
    if role not in ALLOWED_ADMIN_ROLES:
        return AuthOutcome(ok=False, message="Invalid role specified.")
    if not actor_access_token:
        return AuthOutcome(
            ok=False,
            message="Self-registration is disabled. Only a Super Admin can provision administrators.",
        )

    cfg = config or load_supabase_config()
    if not is_supabase_configured(cfg):
        return AuthOutcome(
            ok=False,
            message="Supabase is not configured. Add your project URL and anon key first.",
        )

    actor_session = verify_admin_session(
        actor_access_token,
        actor_refresh_token or "",
        config=cfg,
    )
    if actor_session is None:
        return AuthOutcome(
            ok=False,
            message="Your session is no longer valid. Please sign in again.",
        )
    if actor_session.admin.role != "super_admin":
        return AuthOutcome(
            ok=False,
            message="Only a Super Admin can register new administrators.",
        )

    try:
        if not _validate_admin_api_url(cfg.admin_api_url):
            return AuthOutcome(
                ok=False,
                message="Admin provisioning API must use HTTPS or loopback HTTP.",
            )
        response = httpx.post(
            f"{cfg.admin_api_url.rstrip('/')}/admin-users",
            headers={"Authorization": f"Bearer {actor_session.access_token}"},
            json={
                "full_name": clean_name,
                "email": clean_email,
                "password": password,
                "role": role,
            },
            timeout=15.0,
            follow_redirects=False,
        )
        response.raise_for_status()
        profile_data = response.json()
        if (
            not isinstance(profile_data, dict)
            or not _valid_uuid(str(profile_data.get("auth_user_id", "")))
            or profile_data.get("role") != role
        ):
            raise ValueError("Invalid provisioning response.")
        profile = _profile_from_row(profile_data)
    except (httpx.HTTPError, ValueError):
        return AuthOutcome(
            ok=False,
            message="Administrator provisioning failed. Check the admin API service.",
        )

    return AuthOutcome(
        ok=True,
        message="Administrator registered successfully.",
        admin=profile,
    )


def request_password_reset(
    email: str,
    *,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    clean_email = email.strip().lower()
    if not _valid_email(clean_email):
        return AuthOutcome(ok=False, message="Enter a valid email address.")

    cfg = config or load_supabase_config()
    if not is_supabase_configured(cfg):
        return AuthOutcome(ok=False, message="Supabase is not configured.")

    client = create_supabase_client(cfg)
    try:
        client.auth.reset_password_for_email(
            clean_email,
            {"redirect_to": cfg.redirect_url},
        )
    except Exception as exc:
        return AuthOutcome(
            ok=False, message=f"Failed to send password reset email: {exc}"
        )

    return AuthOutcome(
        ok=True,
        message=(
            "If that address is registered, a password reset link has been sent. "
            "Check your inbox to continue."
        ),
    )


def exchange_auth_code(
    auth_code: str,
    *,
    config: SupabaseConfig | None = None,
) -> tuple[str, str] | None:
    cfg = config or load_supabase_config()
    if not auth_code or len(auth_code) > 2048 or not is_supabase_configured(cfg):
        return None
    client = create_supabase_client(cfg)
    try:
        resp = client.auth.exchange_code_for_session({"auth_code": auth_code})
        sess = getattr(resp, "session", None)
        if sess and getattr(sess, "access_token", None):
            return sess.access_token, sess.refresh_token or ""
    except Exception:
        return None
    return None


def verify_recovery_otp(
    token_hash: str,
    otp_type: str = "recovery",
    *,
    config: SupabaseConfig | None = None,
) -> tuple[str, str] | None:
    cfg = config or load_supabase_config()
    if (
        not token_hash
        or len(token_hash) > 2048
        or otp_type != "recovery"
        or not is_supabase_configured(cfg)
    ):
        return None
    client = create_supabase_client(cfg)
    try:
        resp = client.auth.verify_otp({"token_hash": token_hash, "type": otp_type})
        sess = getattr(resp, "session", None)
        if sess and getattr(sess, "access_token", None):
            return sess.access_token, sess.refresh_token or ""
    except Exception:
        return None
    return None


def update_user_password(
    access_token: str,
    refresh_token: str,
    new_password: str,
    *,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    if len(new_password) < 8 or len(new_password) > 128:
        return AuthOutcome(
            ok=False,
            message="New password must be between 8 and 128 characters long.",
        )
    cfg = config or load_supabase_config()
    if not is_supabase_configured(cfg):
        return AuthOutcome(ok=False, message="Supabase is not configured.")

    client = create_supabase_client(cfg)
    try:
        if refresh_token:
            client.auth.set_session(access_token, refresh_token)
        else:
            client.auth.get_user(access_token)
        client.auth.update_user({"password": new_password})
        try:
            client.auth.sign_out()
        except Exception:
            pass
    except Exception as exc:
        return AuthOutcome(ok=False, message=f"Password update failed: {exc}")

    return AuthOutcome(
        ok=True,
        message="Password updated successfully. You can now sign in with your new password.",
    )


def _resolve_session(
    access_token: str,
    refresh_token: str,
    *,
    verified_session: AuthSession | None,
    cfg: SupabaseConfig,
) -> AuthSession:
    session = verified_session or verify_admin_session(
        access_token, refresh_token, config=cfg
    )
    if session is None:
        raise PermissionError("Admin authentication required.")
    return session


def get_supabase_user_details(
    access_token: str,
    refresh_token: str = "",
    *,
    verified_session: AuthSession | None = None,
    config: SupabaseConfig | None = None,
) -> dict[str, Any]:
    cfg = config or load_supabase_config()
    session = _resolve_session(
        access_token, refresh_token, verified_session=verified_session, cfg=cfg
    )

    client = create_supabase_client(cfg)
    user_resp = client.auth.get_user(session.access_token)
    user = getattr(user_resp, "user", None)
    app_meta = getattr(user, "app_metadata", None) or {}
    user_meta = getattr(user, "user_metadata", None) or {}

    return {
        "auth_user_id": session.admin.auth_user_id,
        "full_name": session.admin.full_name,
        "email": session.admin.email,
        "role": session.admin.role,
        "provider": str(app_meta.get("provider", "email")),
        "email_verified": bool(getattr(user, "email_confirmed_at", None)),
        "last_sign_in_at": str(getattr(user, "last_sign_in_at", "") or "—"),
        "created_at": str(getattr(user, "created_at", "") or session.admin.created_at),
        "display_name": str(user_meta.get("full_name") or session.admin.full_name),
    }


def update_own_profile(
    access_token: str,
    refresh_token: str,
    full_name: str,
    *,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    clean_name = _clean_admin_name(full_name)
    if not _valid_admin_name(clean_name):
        return AuthOutcome(ok=False, message="Enter a name of 1 to 100 characters.")

    cfg = config or load_supabase_config()
    session = verify_admin_session(access_token, refresh_token, config=cfg)
    if session is None:
        return AuthOutcome(ok=False, message="Session expired. Please sign in again.")

    client = create_supabase_client(cfg)
    try:
        if session.refresh_token:
            client.auth.set_session(session.access_token, session.refresh_token)
        client.auth.update_user({"data": {"full_name": clean_name}})
        client.postgrest.auth(session.access_token)
        client.table("admins").update({"full_name": clean_name}).eq(
            "auth_user_id", session.admin.auth_user_id
        ).execute()
    except Exception as exc:
        return AuthOutcome(ok=False, message=f"Profile update failed: {exc}")

    updated_admin = AdminProfile(
        id=session.admin.id,
        auth_user_id=session.admin.auth_user_id,
        full_name=clean_name,
        email=session.admin.email,
        role=session.admin.role,
        created_at=session.admin.created_at,
    )
    return AuthOutcome(
        ok=True,
        message="Profile updated.",
        session=AuthSession(
            access_token=session.access_token,
            refresh_token=session.refresh_token,
            admin=updated_admin,
        ),
        admin=updated_admin,
    )


def verify_admin_session(
    access_token: str,
    refresh_token: str = "",
    *,
    config: SupabaseConfig | None = None,
) -> AuthSession | None:
    if not access_token:
        return None
    cfg = config or load_supabase_config()
    if not is_supabase_configured(cfg):
        return None

    client = create_supabase_client(cfg)
    active_access = access_token
    active_refresh = refresh_token
    user = None

    try:
        user_resp = client.auth.get_user(active_access)
        user = getattr(user_resp, "user", None)
    except Exception:
        user = None

    if user is None and active_refresh:
        try:
            refreshed = client.auth.refresh_session(active_refresh)
            new_session = getattr(refreshed, "session", None)
            user = getattr(refreshed, "user", None)
            if new_session and getattr(new_session, "access_token", None):
                active_access = new_session.access_token
                active_refresh = new_session.refresh_token or active_refresh
        except Exception:
            return None

    if user is None:
        return None

    try:
        profile = _fetch_admin_profile(client, str(user.id), active_access)
    except Exception:
        return None

    if profile is None:
        return None

    return AuthSession(
        access_token=active_access,
        refresh_token=active_refresh,
        admin=profile,
    )


def sign_out_admin(
    access_token: str,
    refresh_token: str = "",
    *,
    config: SupabaseConfig | None = None,
) -> None:
    if not access_token:
        return
    cfg = config or load_supabase_config()
    if not is_supabase_configured(cfg):
        return

    client = create_supabase_client(cfg)
    try:
        if refresh_token:
            client.auth.set_session(access_token, refresh_token)
        client.auth.sign_out()
    except Exception:
        pass


def list_admins(
    access_token: str,
    refresh_token: str = "",
    *,
    verified_session: AuthSession | None = None,
    config: SupabaseConfig | None = None,
) -> list[AdminProfile]:
    cfg = config or load_supabase_config()
    session = _resolve_session(
        access_token, refresh_token, verified_session=verified_session, cfg=cfg
    )

    client = create_supabase_client(cfg)
    client.postgrest.auth(session.access_token)
    response = (
        client.table("admins")
        .select("id, auth_user_id, full_name, email, role, created_at")
        .order("created_at", desc=False)
        .execute()
    )
    return [_profile_from_row(row) for row in (response.data or [])]


def update_admin_role(
    access_token: str,
    refresh_token: str,
    target_auth_user_id: str,
    new_role: str,
    *,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    if not _valid_uuid(target_auth_user_id):
        return AuthOutcome(ok=False, message="Invalid administrator identifier.")
    if new_role not in ALLOWED_ADMIN_ROLES:
        return AuthOutcome(ok=False, message="Invalid role.")
    cfg = config or load_supabase_config()
    session = verify_admin_session(access_token, refresh_token, config=cfg)
    if session is None:
        return AuthOutcome(ok=False, message="Admin authentication required.")
    if session.admin.role != "super_admin":
        return AuthOutcome(
            ok=False, message="Only a Super Admin can modify admin roles."
        )
    if target_auth_user_id == session.admin.auth_user_id:
        return AuthOutcome(ok=False, message="You cannot change your own role.")

    client = create_supabase_client(cfg)
    client.postgrest.auth(session.access_token)
    try:
        client.table("admins").update({"role": new_role}).eq(
            "auth_user_id", target_auth_user_id
        ).execute()
    except Exception as exc:
        return AuthOutcome(ok=False, message=f"Failed to update role: {exc}")
    return AuthOutcome(ok=True, message="Administrator role updated.")


def delete_admin(
    access_token: str,
    refresh_token: str,
    target_auth_user_id: str,
    *,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    if not _valid_uuid(target_auth_user_id):
        return AuthOutcome(ok=False, message="Invalid administrator identifier.")
    cfg = config or load_supabase_config()
    session = verify_admin_session(access_token, refresh_token, config=cfg)
    if session is None:
        return AuthOutcome(ok=False, message="Admin authentication required.")
    if session.admin.role != "super_admin":
        return AuthOutcome(
            ok=False, message="Only a Super Admin can remove administrators."
        )
    if target_auth_user_id == session.admin.auth_user_id:
        return AuthOutcome(ok=False, message="You cannot remove your own account.")

    client = create_supabase_client(cfg)
    client.postgrest.auth(session.access_token)
    try:
        client.table("admins").delete().eq(
            "auth_user_id", target_auth_user_id
        ).execute()
    except Exception as exc:
        return AuthOutcome(ok=False, message=f"Failed to remove admin: {exc}")
    return AuthOutcome(ok=True, message="Administrator access revoked.")


def get_admin_settings(
    access_token: str,
    refresh_token: str = "",
    *,
    verified_session: AuthSession | None = None,
    config: SupabaseConfig | None = None,
) -> dict[str, Any]:
    cfg = config or load_supabase_config()
    session = _resolve_session(
        access_token, refresh_token, verified_session=verified_session, cfg=cfg
    )

    client = create_supabase_client(cfg)
    client.postgrest.auth(session.access_token)
    response = (
        client.table("admin_settings")
        .select("id, default_tariff_inr, high_load_threshold_w, updated_at")
        .limit(1)
        .execute()
    )
    rows = response.data or []
    if not rows:
        return {"id": None, "default_tariff_inr": 8.0, "high_load_threshold_w": 2000}
    return rows[0]


def save_admin_settings(
    access_token: str,
    refresh_token: str,
    default_tariff_inr: float,
    high_load_threshold_w: int | float,
    *,
    setting_id: str | None = None,
    config: SupabaseConfig | None = None,
) -> AuthOutcome:
    if (
        isinstance(default_tariff_inr, bool)
        or not isinstance(default_tariff_inr, (int, float))
        or not math.isfinite(float(default_tariff_inr))
        or not 0 <= float(default_tariff_inr) <= 999999.99
    ):
        return AuthOutcome(
            ok=False, message="Tariff must be between 0 and 999999.99."
        )
    if (
        isinstance(high_load_threshold_w, bool)
        or not isinstance(high_load_threshold_w, (int, float))
        or not math.isfinite(float(high_load_threshold_w))
        or not float(high_load_threshold_w).is_integer()
        or not 500 <= float(high_load_threshold_w) <= 10000
    ):
        return AuthOutcome(
            ok=False, message="Load threshold must be between 500 and 10000 watts."
        )
    if setting_id is not None and not _valid_uuid(setting_id):
        return AuthOutcome(ok=False, message="Invalid settings identifier.")

    cfg = config or load_supabase_config()
    session = verify_admin_session(access_token, refresh_token, config=cfg)
    if session is None:
        return AuthOutcome(ok=False, message="Admin authentication required.")

    client = create_supabase_client(cfg)
    client.postgrest.auth(session.access_token)
    payload = {
        "default_tariff_inr": float(default_tariff_inr),
        "high_load_threshold_w": int(high_load_threshold_w),
        "updated_by": session.admin.auth_user_id,
    }
    try:
        if setting_id:
            client.table("admin_settings").update(payload).eq("id", setting_id).execute()
        else:
            client.table("admin_settings").insert(payload).execute()
    except Exception as exc:
        return AuthOutcome(ok=False, message=f"Failed to save settings: {exc}")
    return AuthOutcome(ok=True, message="Admin settings saved.")
