import html
import logging
import os
import secrets
import sqlite3
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from supabase import create_client
from supabase.lib.client_options import SyncClientOptions

if __package__:
    from .env_loader import load_local_env
    from .auth_service import (
        AuthSession,
        SupabaseConfig,
        _clean_admin_name,
        _valid_admin_name,
        _valid_email,
        create_supabase_client,
        sign_in_admin,
        sign_out_admin,
        verify_admin_session,
    )
    from .session_store import (
        SESSION_COOKIE_MAX_AGE,
        SESSION_COOKIE_NAME,
        SESSION_ID_LENGTH,
        SESSION_ID_PATTERN,
        delete_session,
        load_session,
        new_session_id,
        save_session,
    )
else:
    from env_loader import load_local_env
    from auth_service import (
        AuthSession,
        SupabaseConfig,
        _clean_admin_name,
        _valid_admin_name,
        _valid_email,
        create_supabase_client,
        sign_in_admin,
        sign_out_admin,
        verify_admin_session,
    )
    from session_store import (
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
        forwarded_host = (
            request.headers.get("x-forwarded-host", "").split(",")[0].strip()
            or request.headers.get("host", "").strip()
        )
        host_only = urlsplit(f"//{forwarded_host}").hostname or "" if forwarded_host else ""
        if forwarded_host and (
            host_only not in {"localhost", "127.0.0.1", "::1"}
            or request.headers.get("x-nilm-gateway") == "1"
        ):
            proto = (
                request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
                or request.url.scheme.lower()
            )
            if proto in {"http", "https"}:
                dashboard_url = f"{proto}://{forwarded_host}"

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


def _login_page_response(
    request: Request,
    *,
    error: str = "",
    email: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    csrf_token = secrets.token_urlsafe(32)
    error_html = (
        f'<p class="error">{html.escape(error)}</p>' if error else ""
    )
    body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>NILM Admin Sign In</title>
  <style>
    :root {{
      color-scheme: light;
      --page: #f6f5f1;
      --surface: #ffffff;
      --surface-muted: #f7f8f5;
      --text: #1c2421;
      --muted: #6e7370;
      --border: #e2e0d8;
      --primary: #2b5b4e;
      --primary-hover: #234a40;
      --primary-contrast: #ffffff;
      --focus-ring: rgba(43, 91, 78, 0.16);
      --glow: rgba(43, 91, 78, 0.09);
      --error: #6e2323;
      --error-bg: #f9ebeb;
      --error-border: #edceca;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      display: grid;
      min-height: 100vh;
      margin: 0;
      padding: 24px;
      place-items: center;
      background: radial-gradient(ellipse at 12% 8%, var(--glow), transparent 38%), var(--page);
      color: var(--text);
      font: 16px/1.5 Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    main {{
      width: min(100%, 456px);
      padding: clamp(26px, 6vw, 40px);
      border: 1px solid var(--border);
      border-radius: 20px;
      background: var(--surface);
      box-shadow: 0 24px 70px rgba(28, 36, 33, 0.1);
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 32px;
    }}
    .brand-mark {{
      display: grid;
      width: 44px;
      height: 44px;
      flex: 0 0 44px;
      place-items: center;
      border-radius: 14px;
      background: var(--primary);
      color: var(--primary-contrast);
      font-size: 19px;
      font-weight: 700;
      letter-spacing: -0.04em;
    }}
    .brand-name, .brand-caption {{ display: block; }}
    .brand-name {{ font-size: 14px; font-weight: 700; letter-spacing: 0.01em; }}
    .brand-caption {{ color: var(--muted); font-size: 12px; }}
    h1 {{
      margin: 0 0 6px;
      font-size: clamp(25px, 5vw, 30px);
      font-weight: 650;
      letter-spacing: -0.04em;
      line-height: 1.2;
    }}
    .subtitle {{ margin: 0 0 26px; color: var(--muted); font-size: 14px; }}
    .field {{ margin-top: 18px; }}
    label {{
      display: block;
      margin-bottom: 7px;
      font-size: 13px;
      font-weight: 600;
    }}
    input {{
      width: 100%;
      min-height: 48px;
      padding: 12px 14px;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: var(--surface-muted);
      color: var(--text);
      font: inherit;
      font-size: 14px;
      transition: border-color 140ms ease, box-shadow 140ms ease;
    }}
    input:hover {{ border-color: var(--primary); }}
    input:focus-visible {{
      border-color: var(--primary);
      outline: 0;
      box-shadow: 0 0 0 3px var(--focus-ring);
    }}
    button {{
      width: 100%;
      min-height: 48px;
      margin-top: 25px;
      padding: 12px 16px;
      border: 0;
      border-radius: 10px;
      background: var(--primary);
      color: var(--primary-contrast);
      font: inherit;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      transition: background-color 140ms ease, box-shadow 140ms ease, transform 140ms ease;
    }}
    button:hover {{
      background: var(--primary-hover);
      box-shadow: 0 8px 18px rgba(43, 91, 78, 0.18);
      transform: translateY(-1px);
    }}
    button:focus-visible {{
      outline: 3px solid var(--focus-ring);
      outline-offset: 3px;
    }}
    .error {{
      margin: 0 0 18px;
      padding: 11px 13px;
      border: 1px solid var(--error-border);
      border-radius: 10px;
      background: var(--error-bg);
      color: var(--error);
      font-size: 13px;
    }}
    .secure-note {{
      display: flex;
      align-items: center;
      gap: 8px;
      margin: 24px 0 0;
      padding-top: 18px;
      border-top: 1px solid var(--border);
      color: var(--muted);
      font-size: 12px;
    }}
    .secure-dot {{
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--primary);
    }}
    @media (max-width: 480px) {{
      body {{ padding: 16px; }}
      main {{ border-radius: 16px; }}
      .brand {{ margin-bottom: 26px; }}
    }}
  </style>
</head>
<body>
  <main aria-labelledby="login-title">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">N</span>
      <div>
        <span class="brand-name">NILM Admin</span>
        <span class="brand-caption">Management dashboard</span>
      </div>
    </div>
    <h1 id="login-title">Welcome back</h1>
    <p class="subtitle">Sign in to securely access the administrator dashboard.</p>
    {error_html}
    <form method="post" action="/auth/login" autocomplete="on">
      <input type="hidden" name="csrf_token" value="{csrf_token}">
      <div class="field">
        <label for="email">Email address</label>
        <input id="email" type="email" name="email" maxlength="254" value="{html.escape(email)}" required autocomplete="username">
      </div>
      <div class="field">
        <label for="password">Password</label>
        <input id="password" type="password" name="password" maxlength="128" required autocomplete="current-password">
      </div>
      <button type="submit">Sign in</button>
    </form>
    <p class="secure-note"><span class="secure-dot" aria-hidden="true"></span>Protected administrator access</p>
  </main>
</body>
</html>"""
    response = HTMLResponse(body, status_code=status_code)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        key=LOGIN_CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=600,
        path="/auth/",
        secure=_secure_cookie(request),
        httponly=True,
        samesite="strict",
    )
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
    if not secrets.compare_digest(csrf_token, expected_csrf):
        return _login_page_response(
            request,
            error="Form verification failed. Reload and try again.",
            email=email,
            status_code=403,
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
        return _login_page_response(
            request,
            error=outcome.message,
            email=email,
            status_code=401,
        )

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

    response = RedirectResponse(_dashboard_url(request), status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        max_age=SESSION_COOKIE_MAX_AGE,
        path="/",
        secure=_secure_cookie(request),
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        key=LOGIN_CSRF_COOKIE_NAME,
        path="/auth/",
        secure=_secure_cookie(request),
        httponly=True,
        samesite="strict",
    )
    return response


@app.get("/auth/logout")
def auth_logout(request: Request) -> Response:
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

    response = RedirectResponse(_dashboard_url(request), status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=_secure_cookie(request),
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        key=LOGIN_CSRF_COOKIE_NAME,
        path="/auth/",
        secure=_secure_cookie(request),
        httponly=True,
        samesite="strict",
    )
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
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required.")
    config, _ = _supabase_config()
    session = verify_admin_session(credentials.credentials, config=config)
    if session is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if session.admin.role != "super_admin":
        raise HTTPException(status_code=403, detail="Super-admin access required.")
    return credentials.credentials


@app.post("/admin-users", response_model=AdminProfileResponse)
def create_admin_user(
    request: AdminCreateRequest,
    actor_access_token: str = Depends(_require_super_admin),
) -> AdminProfileResponse:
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
