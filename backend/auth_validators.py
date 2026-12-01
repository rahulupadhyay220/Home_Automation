from dataclasses import dataclass
import os
import re
from typing import Any
from urllib.parse import urlsplit
import uuid

from backend.env_loader import load_local_env

load_local_env()

ALLOWED_ADMIN_ROLES = ("admin", "super_admin")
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


def _is_loopback_hostname(hostname: str) -> bool:
    clean = hostname.strip().lower().strip("[]")
    return clean in {"localhost", "127.0.0.1", "::1"}


def _is_loopback_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return bool(parsed.hostname and _is_loopback_hostname(parsed.hostname))


def allowed_public_hosts() -> set[str]:
    hosts: set[str] = set()
    for raw in os.getenv("NILM_ALLOWED_HOSTS", "").split(","):
        cleaned = raw.strip().lower()
        if cleaned:
            hosts.add(cleaned)
    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip()
    if render_url:
        render_host = (urlsplit(render_url).hostname or "").lower()
        if render_host:
            hosts.add(render_host)
    dashboard_url = os.getenv("NILM_DASHBOARD_URL", "").strip()
    if dashboard_url:
        dash_host = (urlsplit(dashboard_url).hostname or "").lower()
        if dash_host:
            hosts.add(dash_host)
    return hosts


def is_trusted_public_host(host_header: str) -> bool:
    host_only = (urlsplit(f"//{host_header}").hostname or "").lower()
    if not host_only or _is_loopback_hostname(host_only):
        return False
    allowlist = allowed_public_hosts()
    if allowlist:
        return host_only in allowlist
    return host_only.endswith(".onrender.com")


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

    if render_url and not _is_loopback_url(render_url):
        return render_url

    host_value = host.split(",")[0].strip()
    if host_value and is_trusted_public_host(host_value):
        proto = forwarded_proto.split(",")[0].strip().lower()
        if proto not in {"http", "https"}:
            proto = "https" if ":" not in host_value else "http"
        return f"{proto}://{host_value}"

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
