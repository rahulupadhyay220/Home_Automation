import asyncio
import re
import sqlite3

import httpx
from cryptography.fernet import Fernet

from NILM_Project.backend import admin_api
from NILM_Project.backend.auth_service import (
    AdminProfile,
    AuthOutcome,
    AuthSession,
)
from NILM_Project.backend.session_store import (
    delete_session,
    load_session,
    new_session_id,
    save_session,
)


def request_api(method, path, **kwargs):
    async def send_request():
        transport = httpx.ASGITransport(app=admin_api.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send_request())


def test_session_store_encrypts_and_round_trips(monkeypatch, tmp_path):
    session_id = "s" * 43
    session = AuthSession(
        access_token="access-token-value",
        refresh_token="refresh-token-value",
        admin=AdminProfile(
            id="profile-id",
            auth_user_id="user-id",
            full_name="Test Admin",
            email="admin@example.com",
            role="super_admin",
        ),
    )
    database_path = tmp_path / "sessions.sqlite3"
    monkeypatch.setenv("NILM_SESSION_DB_PATH", str(database_path))
    monkeypatch.setenv(
        "NILM_SESSION_ENCRYPTION_KEY",
        Fernet.generate_key().decode("ascii"),
    )

    save_session(session_id, session)
    restored = load_session(session_id)
    with sqlite3.connect(database_path) as connection:
        encrypted = connection.execute(
            "SELECT encrypted_session FROM admin_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()[0]

    assert restored == session
    assert b"access-token-value" not in encrypted
    assert b"refresh-token-value" not in encrypted

    delete_session(session_id)
    assert load_session(session_id) is None


def test_login_page_sets_http_only_csrf_cookie():
    response = request_api("GET", "/auth/login")

    csrf_cookie = response.cookies.get("nilm_login_csrf")
    assert response.status_code == 200
    assert csrf_cookie
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    assert response.headers["cache-control"] == "no-store"
    assert 'name="csrf_token"' in response.text


def test_login_rejects_invalid_csrf_before_authentication():
    response = request_api(
        "POST",
        "/auth/login",
        data={
            "email": "admin@example.com",
            "password": "password123",
            "csrf_token": "x" * 32,
        },
    )

    assert response.status_code == 403
    assert "Form verification failed" in response.text


def test_login_issues_persistent_http_only_session_cookie(monkeypatch, tmp_path):
    session = AuthSession(
        access_token="access-token-value",
        refresh_token="refresh-token-value",
        admin=AdminProfile(
            id="profile-id",
            auth_user_id="user-id",
            full_name="Test Admin",
            email="admin@example.com",
            role="super_admin",
        ),
    )
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("NILM_AUTH_COOKIE_SECURE", "false")
    monkeypatch.setenv("NILM_DASHBOARD_URL", "http://127.0.0.1:8501")
    monkeypatch.setenv("NILM_SESSION_DB_PATH", str(tmp_path / "sessions.sqlite3"))
    monkeypatch.setenv(
        "NILM_SESSION_ENCRYPTION_KEY",
        Fernet.generate_key().decode("ascii"),
    )
    monkeypatch.setattr(
        admin_api,
        "sign_in_admin",
        lambda email, password, config: AuthOutcome(
            ok=True,
            message="Signed in.",
            session=session,
        ),
    )

    async def sign_in():
        transport = httpx.ASGITransport(app=admin_api.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            login_page = await client.get("/auth/login")
            csrf_token = re.search(
                r'name="csrf_token" value="([^"]+)"',
                login_page.text,
            ).group(1)
            response = await client.post(
                "/auth/login",
                data={
                    "email": "admin@example.com",
                    "password": "password123",
                    "csrf_token": csrf_token,
                },
            )
            return response

    response = asyncio.run(sign_in())
    cookie = response.cookies.get("nilm_admin_session")
    session_cookie_header = next(
        value
        for value in response.headers.get_list("set-cookie")
        if value.startswith("nilm_admin_session=")
    )

    assert response.status_code == 303
    assert response.headers["location"] == "http://127.0.0.1:8501"
    assert cookie
    assert "httponly" in session_cookie_header.lower()
    assert "samesite=strict" in session_cookie_header.lower()
    assert "max-age=34560000" in session_cookie_header.lower()
    assert load_session(cookie) == session


def test_internal_session_endpoint_requires_api_key(monkeypatch):
    monkeypatch.setenv("NILM_SESSION_API_KEY", "a" * 32)

    response = request_api(
        "POST",
        "/internal/auth/session",
        json={"session_id": "s" * 43},
    )

    assert response.status_code == 401


def test_internal_session_endpoint_loads_and_verifies_stored_session(
    monkeypatch,
    tmp_path,
):
    session_id = new_session_id()
    session = AuthSession(
        access_token="access-token-value",
        refresh_token="refresh-token-value",
        admin=AdminProfile(
            id="profile-id",
            auth_user_id="user-id",
            full_name="Test Admin",
            email="admin@example.com",
            role="super_admin",
        ),
    )
    api_key = "a" * 32
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("NILM_SESSION_API_KEY", api_key)
    monkeypatch.setenv("NILM_SESSION_DB_PATH", str(tmp_path / "sessions.sqlite3"))
    monkeypatch.setenv(
        "NILM_SESSION_ENCRYPTION_KEY",
        Fernet.generate_key().decode("ascii"),
    )
    save_session(session_id, session)
    monkeypatch.setattr(
        admin_api,
        "verify_admin_session",
        lambda access_token, refresh_token, config: session,
    )

    response = request_api(
        "POST",
        "/internal/auth/session",
        headers={"X-NILM-Session-API-Key": api_key},
        json={"session_id": session_id},
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["access_token"] == session.access_token
    assert response.json()["admin"]["auth_user_id"] == session.admin.auth_user_id
