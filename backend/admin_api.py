from collections import defaultdict, deque
import logging
import os
import secrets
import sqlite3
import threading
import time
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from supabase import create_client
from supabase.lib.client_options import SyncClientOptions

from backend.auth_service import (
    AuthSession,
    SupabaseConfig,
    _clean_admin_name,
    _valid_admin_name,
    _valid_email,
    _valid_uuid,
    create_supabase_client,
    is_trusted_public_host,
    sign_in_admin,
    sign_out_admin,
    verify_admin_session,
)
from backend.auth_templates import render_login_html, render_logout_html
from backend.env_loader import load_local_env
from backend.session_store import (
    SESSION_COOKIE_MAX_AGE,
    SESSION_COOKIE_NAME,
    SESSION_ID_LENGTH,
    SESSION_ID_PATTERN,
    delete_session,
    load_session,
    new_session_id,
    save_session,
)

load_local_env()

logger = logging.getLogger(__name__)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
bearer_scheme = HTTPBearer(auto_error=False)
LOGIN_CSRF_COOKIE_NAME = "nilm_login_csrf"

_AUTH_CSP = (
    "default-src 'none'; "
    "style-src 'unsafe-inline'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'"
)
_LOGIN_RATE_WINDOW_SECONDS = 300.0
_LOGIN_MAX_ATTEMPTS_PER_KEY = 10
_login_attempts: dict[str, deque[float]] = defaultdict(deque)
_login_rate_lock = threading.Lock()


class AdminCreateRequest(BaseModel):
    full_name: str = Field(max_length=100)
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["admin", "super_admin"]


class AdminProfileResponse(BaseModel):
    id: str
    auth_user_id: str
    full_name: str
    email: str
    role: str
    created_at: str = ""


class SessionLookup(BaseModel):
    session_id: str = Field(
        min_length=SESSION_ID_LENGTH,
        max_length=SESSION_ID_LENGTH,
        pattern=SESSION_ID_PATTERN.pattern,
    )


class SessionUpdateRequest(SessionLookup):
    access_token: str = Field(min_length=1, max_length=8192)
    refresh_token: str = Field(max_length=8192)


class AuthSessionResponse(BaseModel):
    access_token: str
    refresh_token: str
    admin: AdminProfileResponse


def _client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for", "").strip()
    if forwarded_for:
        return forwarded_for.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def _prune_rate_buckets(now: float) -> float:
    cutoff = now - _LOGIN_RATE_WINDOW_SECONDS
    if len(_login_attempts) > 2048:
        stale = [
            k for k, vals in _login_attempts.items() if not vals or vals[-1] < cutoff
        ]
        for k in stale:
            del _login_attempts[k]
    return cutoff


def _is_login_rate_limited(client_ip: str, clean_email: str) -> bool:
    now = time.monotonic()
    keys = (f"ip:{client_ip}", f"email:{clean_email}")
    with _login_rate_lock:
        cutoff = _prune_rate_buckets(now)
        for key in keys:
            bucket = _login_attempts[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= _LOGIN_MAX_ATTEMPTS_PER_KEY:
                return True
    return False


def _record_login_failure(client_ip: str, clean_email: str) -> None:
    now = time.monotonic()
    with _login_rate_lock:
        _prune_rate_buckets(now)
        _login_attempts[f"ip:{client_ip}"].append(now)
        _login_attempts[f"email:{clean_email}"].append(now)


def _clear_login_failures(clean_email: str) -> None:
    with _login_rate_lock:
        _login_attempts.pop(f"email:{clean_email}", None)


def _public_supabase_config() -> SupabaseConfig:
    url = os.getenv("SUPABASE_URL", "").strip()
    anon_key = os.getenv("SUPABASE_ANON_KEY", "").strip()
    if not url or not anon_key:
        raise HTTPException(
            status_code=503,
            detail="Supabase public credentials are not configured.",
        )
    return SupabaseConfig(url=url, anon_key=anon_key)


def _dashboard_url(request: Request | None = None) -> str:
    configured = os.getenv("NILM_DASHBOARD_URL", "").strip()
    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    dashboard_url = configured or render_url

    if not dashboard_url and request is not None:
        forwarded_host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
        raw_host = request.headers.get("host", "").strip()
        candidate_host = (
            forwarded_host
            if forwarded_host and request.headers.get("x-nilm-gateway") == "1"
            else raw_host
        )
        if candidate_host and is_trusted_public_host(candidate_host):
            proto = (
                request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
                or request.url.scheme.lower()
            )
            if proto in {"http", "https"}:
                dashboard_url = f"{proto}://{candidate_host}"

    if not dashboard_url:
        dashboard_url = "http://127.0.0.1:8501"

    parsed = urlsplit(dashboard_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username
        or parsed.password
    ):
        raise HTTPException(
            status_code=503,
            detail="NILM_DASHBOARD_URL must be an absolute HTTP(S) URL.",
        )
    return dashboard_url


def _secure_cookie(request: Request) -> bool:
    configured = os.getenv("NILM_AUTH_COOKIE_SECURE")
    if configured is not None:
        value = configured.strip().lower()
        if value not in {"true", "false"}:
            raise RuntimeError("NILM_AUTH_COOKIE_SECURE must be true or false.")
        return value == "true"
    return (
        request.url.scheme.lower() == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )


def _apply_auth_page_headers(
    response: Response,
    request: Request,
    *,
    csrf_token: str | None = None,
) -> None:
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Content-Security-Policy": _AUTH_CSP,
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    if csrf_token is not None:
        response.set_cookie(
            key=LOGIN_CSRF_COOKIE_NAME,
            value=csrf_token,
            max_age=600,
            path="/auth/",
            secure=_secure_cookie(request),
            httponly=True,
            samesite="strict",
        )


def _clear_auth_cookies(response: Response, request: Request) -> None:
    response.headers["Cache-Control"] = "no-store"
    secure = _secure_cookie(request)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        key=LOGIN_CSRF_COOKIE_NAME,
        path="/auth/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )


def _login_page_response(
    request: Request,
    *,
    error: str = "",
    email: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    csrf_token = secrets.token_urlsafe(32)
    body = render_login_html(csrf_token=csrf_token, error=error, email=email)
    response = HTMLResponse(body, status_code=status_code)
    _apply_auth_page_headers(response, request, csrf_token=csrf_token)
    return response


def _logout_page_response(request: Request, *, status_code: int = 200) -> HTMLResponse:
    csrf_token = secrets.token_urlsafe(32)
    body = render_logout_html(csrf_token=csrf_token, back_url=_dashboard_url(request))
    response = HTMLResponse(body, status_code=status_code)
    _apply_auth_page_headers(response, request, csrf_token=csrf_token)
    return response


def _auth_session_response(session: AuthSession) -> AuthSessionResponse:
    return AuthSessionResponse(
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        admin=AdminProfileResponse(
            id=session.admin.id,
            auth_user_id=session.admin.auth_user_id,
            full_name=session.admin.full_name,
            email=session.admin.email,
            role=session.admin.role,
            created_at=session.admin.created_at,
        ),
    )


def _require_session_api_key(
    x_session_api_key: str = Header(
        default="",
        alias="X-NILM-Session-API-Key",
    ),
) -> None:
    expected = os.getenv("NILM_SESSION_API_KEY", "").strip()
    if len(expected) < 32:
        raise HTTPException(
            status_code=503,
            detail="Persistent session API key is not configured.",
        )
    if not secrets.compare_digest(x_session_api_key, expected):
        raise HTTPException(status_code=401, detail="Authentication required.")


def _load_stored_session(session_id: str) -> AuthSession | None:
    try:
        return load_session(session_id)
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        logger.exception("Could not read persistent admin session.")
        raise HTTPException(
            status_code=503,
            detail="Persistent session storage is unavailable.",
        ) from exc


def _save_stored_session(session_id: str, session: AuthSession) -> None:
    try:
        save_session(session_id, session)
    except (OSError, RuntimeError, sqlite3.Error, ValueError) as exc:
        logger.exception("Could not save persistent admin session.")
        raise HTTPException(
            status_code=503,
            detail="Persistent session storage is unavailable.",
        ) from exc


def _delete_stored_session(session_id: str) -> None:
    try:
        delete_session(session_id)
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        logger.exception("Could not delete persistent admin session.")
        raise HTTPException(
            status_code=503,
            detail="Persistent session storage is unavailable.",
        ) from exc


@app.get("/internal/health")
def internal_health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/auth/login", response_class=HTMLResponse)
def auth_login_page(request: Request) -> HTMLResponse:
    return _login_page_response(request)


@app.post("/auth/login")
def auth_login(
    request: Request,
    email: str = Form(max_length=254),
    password: str = Form(max_length=128),
    csrf_token: str = Form(min_length=20, max_length=128),
) -> Response:
    expected_csrf = request.cookies.get(LOGIN_CSRF_COOKIE_NAME, "")
    if not expected_csrf or not secrets.compare_digest(csrf_token, expected_csrf):
        return _login_page_response(
            request,
            error="Form verification failed. Reload and try again.",
            email=email,
            status_code=403,
        )

    client_ip = _client_ip(request)
    clean_email = email.strip().lower()
    if _is_login_rate_limited(client_ip, clean_email):
        return _login_page_response(
            request,
            error="Too many sign-in attempts. Wait a few minutes and try again.",
            email=email,
            status_code=429,
        )

    try:
        config = _public_supabase_config()
    except HTTPException as exc:
        return _login_page_response(
            request,
            error=str(exc.detail),
            email=email,
            status_code=exc.status_code,
        )

    outcome = sign_in_admin(email, password, config=config)
    if not outcome.ok or outcome.session is None:
        _record_login_failure(client_ip, clean_email)
        logger.info("auth_event=login_failure")
        return _login_page_response(
            request,
            error=outcome.message,
            email=email,
            status_code=401,
        )
    _clear_login_failures(clean_email)

    session_id = new_session_id()
    try:
        _save_stored_session(session_id, outcome.session)
    except HTTPException as exc:
        sign_out_admin(
            outcome.session.access_token,
            outcome.session.refresh_token,
            config=config,
        )
        return _login_page_response(
            request,
            error=str(exc.detail),
            email=email,
            status_code=exc.status_code,
        )

    logger.info("auth_event=login_success role=%s", outcome.session.admin.role)
    response = RedirectResponse(_dashboard_url(request), status_code=303)
    response.headers["Cache-Control"] = "no-store"
    secure = _secure_cookie(request)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        max_age=SESSION_COOKIE_MAX_AGE,
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        key=LOGIN_CSRF_COOKIE_NAME,
        path="/auth/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )
    return response


@app.get("/auth/logout", response_class=HTMLResponse)
def auth_logout_page(request: Request) -> HTMLResponse:
    return _logout_page_response(request)


@app.post("/auth/logout")
def auth_logout(
    request: Request,
    csrf_token: str = Form(min_length=20, max_length=128),
) -> Response:
    expected_csrf = request.cookies.get(LOGIN_CSRF_COOKIE_NAME, "")
    if not expected_csrf or not secrets.compare_digest(csrf_token, expected_csrf):
        return _logout_page_response(request, status_code=403)

    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if session_id and SESSION_ID_PATTERN.fullmatch(session_id):
        session = _load_stored_session(session_id)
        _delete_stored_session(session_id)
        if session is not None:
            try:
                config = _public_supabase_config()
            except HTTPException:
                logger.warning(
                    "Removed the local admin session, but Supabase sign-out was unavailable."
                )
            else:
                sign_out_admin(
                    session.access_token,
                    session.refresh_token,
                    config=config,
                )

    logger.info("auth_event=logout")
    response = RedirectResponse(_dashboard_url(request), status_code=303)
    _clear_auth_cookies(response, request)
    return response


@app.post("/internal/auth/session", response_model=AuthSessionResponse)
def get_persistent_session(
    request: SessionLookup,
    response: Response,
    _: None = Depends(_require_session_api_key),
) -> AuthSessionResponse:
    session = _load_stored_session(request.session_id)
    if session is None:
        raise HTTPException(status_code=401, detail="Admin session not found.")

    verified = verify_admin_session(
        session.access_token,
        session.refresh_token,
        config=_public_supabase_config(),
    )
    if verified is None:
        _delete_stored_session(request.session_id)
        raise HTTPException(status_code=401, detail="Admin session is no longer valid.")

    _save_stored_session(request.session_id, verified)
    response.headers["Cache-Control"] = "no-store"
    return _auth_session_response(verified)


@app.post("/internal/auth/logout", status_code=204)
def logout_persistent_session(
    request: SessionLookup,
    response: Response,
    _: None = Depends(_require_session_api_key),
) -> Response:
    session = _load_stored_session(request.session_id)
    _delete_stored_session(request.session_id)
    if session is not None:
        try:
            config = _public_supabase_config()
        except HTTPException:
            logger.warning(
                "Removed the local admin session, but Supabase sign-out was unavailable."
            )
        else:
            sign_out_admin(
                session.access_token,
                session.refresh_token,
                config=config,
            )
    response.status_code = 204
    response.headers["Cache-Control"] = "no-store"
    return response


@app.put("/internal/auth/session", response_model=AuthSessionResponse)
def update_persistent_session(
    request: SessionUpdateRequest,
    response: Response,
    _: None = Depends(_require_session_api_key),
) -> AuthSessionResponse:
    current = _load_stored_session(request.session_id)
    if current is None:
        raise HTTPException(status_code=401, detail="Admin session not found.")

    verified = verify_admin_session(
        request.access_token,
        request.refresh_token,
        config=_public_supabase_config(),
    )
    if verified is None:
        _delete_stored_session(request.session_id)
        raise HTTPException(status_code=401, detail="Admin session is no longer valid.")
    if verified.admin.auth_user_id != current.admin.auth_user_id:
        raise HTTPException(status_code=401, detail="Admin session is no longer valid.")

    _save_stored_session(request.session_id, verified)
    response.headers["Cache-Control"] = "no-store"
    return _auth_session_response(verified)


def _supabase_config() -> tuple[SupabaseConfig, str]:
    url = os.getenv("SUPABASE_URL", "").strip()
    anon_key = os.getenv("SUPABASE_ANON_KEY", "").strip()
    service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not anon_key or not service_role_key:
        raise HTTPException(
            status_code=503,
            detail="Admin provisioning service is not configured.",
        )
    return SupabaseConfig(url=url, anon_key=anon_key), service_role_key


def create_admin_client():
    """Create a privileged server-side Supabase client using the service-role key."""
    url = os.getenv("SUPABASE_URL", "").strip()
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not service_key:
        raise RuntimeError("Supabase credentials missing")
    options = SyncClientOptions(auto_refresh_token=False, persist_session=False)
    return create_client(url, service_key, options=options)


def _require_super_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> tuple[str, AuthSession]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required.")
    config, _ = _supabase_config()
    session = verify_admin_session(credentials.credentials, config=config)
    if session is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if session.admin.role != "super_admin":
        raise HTTPException(status_code=403, detail="Super-admin access required.")
    return credentials.credentials, session


@app.post("/admin-users", response_model=AdminProfileResponse)
def create_admin_user(
    request: AdminCreateRequest,
    actor: tuple[str, AuthSession] = Depends(_require_super_admin),
) -> AdminProfileResponse:
    actor_access_token, _ = actor
    config, _ = _supabase_config()
    clean_name = _clean_admin_name(request.full_name)
    clean_email = request.email.strip().lower()
    if not _valid_admin_name(clean_name):
        raise HTTPException(
            status_code=422, detail="Enter a name of 1 to 100 characters."
        )
    if not _valid_email(clean_email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")

    service_client = create_admin_client()
    try:
        auth_response = service_client.auth.admin.create_user(
            {
                "email": clean_email,
                "password": request.password,
                "email_confirm": True,
                "user_metadata": {"full_name": clean_name},
            }
        )
        created_user = getattr(auth_response, "user", None)
        if created_user is None:
            raise RuntimeError("Supabase Auth returned no user.")

        profile_client = create_supabase_client(config)
        profile_client.postgrest.auth(actor_access_token)
        response = (
            profile_client.table("admins")
            .insert(
                {
                    "auth_user_id": str(created_user.id),
                    "full_name": clean_name,
                    "email": clean_email,
                    "role": request.role,
                }
            )
            .execute()
        )
        rows = response.data or []
        if rows:
            return AdminProfileResponse(
                id=str(rows[0].get("id", "")),
                auth_user_id=str(rows[0].get("auth_user_id", "")),
                full_name=str(rows[0].get("full_name", "")),
                email=str(rows[0].get("email", "")),
                role=str(rows[0].get("role", "")),
                created_at=str(rows[0].get("created_at", "")),
            )
        return AdminProfileResponse(
            id="",
            auth_user_id=str(created_user.id),
            full_name=clean_name,
            email=clean_email,
            role=request.role,
        )
    except Exception as exc:
        created_user_id = getattr(locals().get("created_user"), "id", None)
        if created_user_id:
            try:
                service_client.auth.admin.delete_user(str(created_user_id))
            except Exception:
                logger.exception("Could not roll back failed admin provisioning.")
        logger.exception("Admin provisioning failed.")
        raise HTTPException(
            status_code=502,
            detail="Administrator provisioning failed.",
        ) from exc


@app.delete("/admin-users/{target_auth_user_id}", status_code=204)
def remove_admin_user(
    target_auth_user_id: str,
    response: Response,
    actor: tuple[str, AuthSession] = Depends(_require_super_admin),
) -> Response:
    actor_access_token, actor_session = actor
    if not _valid_uuid(target_auth_user_id):
        raise HTTPException(status_code=422, detail="Invalid administrator identifier.")
    if target_auth_user_id == actor_session.admin.auth_user_id:
        raise HTTPException(status_code=400, detail="You cannot remove your own account.")

    config, _ = _supabase_config()
    profile_client = create_supabase_client(config)
    profile_client.postgrest.auth(actor_access_token)
    try:
        delete_resp = (
            profile_client.table("admins")
            .delete()
            .eq("auth_user_id", target_auth_user_id)
            .execute()
        )
    except Exception as exc:
        logger.exception("Admin profile deletion failed.")
        raise HTTPException(
            status_code=502, detail="Administrator removal failed."
        ) from exc

    if not (delete_resp.data or []):
        raise HTTPException(status_code=404, detail="Administrator account not found.")

    service_client = create_admin_client()
    try:
        service_client.auth.admin.delete_user(target_auth_user_id)
    except Exception as exc:
        logger.exception("Failed deleting Supabase Auth user during admin revocation.")
        raise HTTPException(
            status_code=502,
            detail="Administrator profile was removed, but auth user deletion failed.",
        ) from exc

    response.status_code = 204
    return response
