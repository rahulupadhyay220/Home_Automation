import asyncio
from types import SimpleNamespace

from cryptography.fernet import Fernet
import httpx
import pytest

from backend import admin_api, auth_service, nilm_engine
from backend.auth_service import (
    AdminProfile,
    AuthSession,
    SupabaseConfig,
    delete_admin,
    request_password_reset,
    sign_in_admin,
    update_admin_role,
)
from backend.session_store import load_session, new_session_id, save_session
from scripts.check_secrets import populated_sensitive_settings


def test_corrupted_or_rotated_session_returns_none_and_401(monkeypatch, tmp_path):
    db_path = tmp_path / "sessions.sqlite3"
    api_key = "k" * 32
    old_key = Fernet.generate_key().decode("ascii")
    new_key = Fernet.generate_key().decode("ascii")
    session_id = new_session_id()
    session = AuthSession(
        access_token="access-token",
        refresh_token="refresh-token",
        admin=AdminProfile(
            id="p1",
            auth_user_id="11111111-1111-4111-8111-111111111111",
            full_name="Admin",
            email="admin@example.com",
            role="admin",
        ),
    )

    monkeypatch.setenv("NILM_SESSION_DB_PATH", str(db_path))
    monkeypatch.setenv("NILM_SESSION_API_KEY", api_key)
    monkeypatch.setenv("NILM_SESSION_ENCRYPTION_KEY", old_key)
    save_session(session_id, session)

    # Rotate Fernet key -> load_session cleans row and returns None, endpoint returns 401
    monkeypatch.setenv("NILM_SESSION_ENCRYPTION_KEY", new_key)
    assert load_session(session_id) is None

    save_session(session_id, session)
    monkeypatch.setenv("NILM_SESSION_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))

    async def call_api():
        transport = httpx.ASGITransport(app=admin_api.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.post(
                "/internal/auth/session",
                headers={"X-NILM-Session-API-Key": api_key},
                json={"session_id": session_id},
            )

    response = asyncio.run(call_api())
    assert response.status_code == 401


def test_secret_scanner_catches_unquoted_dotenv_and_inline_secrets():
    clean_env = "SUPABASE_URL=https://example.supabase.co\nNILM_SESSION_API_KEY=\n"
    assert populated_sensitive_settings(clean_env) == []

    dirty_env = (
        "SUPABASE_URL=https://example.supabase.co\n"
        "SUPABASE_SERVICE_ROLE_KEY=sb_secret_AbCdEfGh123456\n"
        "NILM_SESSION_ENCRYPTION_KEY=1Rs3uY8l_rN3FCsZkLA-uSby9ywh3QgG8ta59svuWng=\n"
    )
    findings = populated_sensitive_settings(dirty_env)
    assert (2, "SUPABASE_SERVICE_ROLE_KEY") in findings
    assert (3, "NILM_SESSION_ENCRYPTION_KEY") in findings


def test_login_endpoint_emits_security_headers_and_rate_limits(monkeypatch):
    admin_api._login_attempts.clear()
    monkeypatch.setattr(
        admin_api,
        "sign_in_admin",
        lambda email, password, config: auth_service.AuthOutcome(
            ok=False, message="Invalid email or password."
        ),
    )
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")

    async def hit_login():
        transport = httpx.ASGITransport(app=admin_api.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            page = await client.get("/auth/login")
            csrf = page.cookies["nilm_login_csrf"]
            responses = []
            for _ in range(admin_api._LOGIN_MAX_ATTEMPTS_PER_KEY + 1):
                resp = await client.post(
                    "/auth/login",
                    data={
                        "email": "admin@example.com",
                        "password": "wrongpassword",
                        "csrf_token": csrf,
                    },
                )
                csrf = resp.cookies.get("nilm_login_csrf", csrf)
                responses.append(resp)
            return page, responses

    page, responses = asyncio.run(hit_login())
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "prefers-color-scheme: dark" in page.text
    assert responses[-1].status_code == 429


def test_password_reset_rate_limits_and_sign_in_sanitizes_errors(monkeypatch):
    auth_service._reset_attempts.clear()

    class BrokenClient:
        class auth:
            @staticmethod
            def sign_in_with_password(_payload):
                raise RuntimeError("sensitive internal supabase trace detail")

            @staticmethod
            def reset_password_for_email(_email, _opts):
                return None

    cfg = SupabaseConfig(url="https://example.supabase.co", anon_key="anon-key")
    monkeypatch.setattr(auth_service, "create_supabase_client", lambda config=None: BrokenClient())

    outcome = sign_in_admin("admin@example.com", "password123", config=cfg)
    assert not outcome.ok
    assert "sensitive internal" not in outcome.message
    assert outcome.message == "Invalid email or password."

    for _ in range(auth_service._RESET_MAX_ATTEMPTS):
        res = request_password_reset("admin@example.com", config=cfg)
        assert res.ok
    throttled = request_password_reset("admin@example.com", config=cfg)
    assert not throttled.ok
    assert "Too many password reset requests" in throttled.message


def test_model_checksum_verification_rejects_tampering(monkeypatch, tmp_path):
    fake_model = tmp_path / "model.pkl"
    fake_model.write_bytes(b"payload")
    monkeypatch.setenv("NILM_MODEL_SHA256", "0" * 64)

    with pytest.raises(RuntimeError, match="checksum verification failed"):
        nilm_engine._verify_model_digest(str(fake_model))


def test_admin_delete_endpoint_and_update_role_row_check(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "server-only-test-key")
    target_uuid = "22222222-2222-4222-8222-222222222222"
    super_admin = AuthSession(
        access_token="caller-token",
        refresh_token="",
        admin=AdminProfile(
            id="p1",
            auth_user_id="11111111-1111-4111-8111-111111111111",
            full_name="Super Admin",
            email="super@example.com",
            role="super_admin",
        ),
    )

    monkeypatch.setattr(
        admin_api, "verify_admin_session", lambda token, config: super_admin
    )
    deleted_auth_ids: list[str] = []

    class FakeServiceAuth:
        class admin:
            @staticmethod
            def delete_user(uid):
                deleted_auth_ids.append(uid)

    class FakeProfileClient:
        def __init__(self, rows):
            self._rows = rows

            class Postgrest:
                @staticmethod
                def auth(_token):
                    return None

            self.postgrest = Postgrest()

        def table(self, _name):
            return self

        def delete(self):
            return self

        def update(self, _payload):
            return self

        def eq(self, _col, _val):
            return self

        def execute(self):
            return SimpleNamespace(data=self._rows)

    monkeypatch.setattr(
        admin_api,
        "create_client",
        lambda url, key, options: SimpleNamespace(auth=FakeServiceAuth()),
    )
    monkeypatch.setattr(
        admin_api,
        "create_supabase_client",
        lambda config: FakeProfileClient([{"auth_user_id": target_uuid}]),
    )

    async def run_delete(uid: str):
        transport = httpx.ASGITransport(app=admin_api.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.delete(
                f"/admin-users/{uid}",
                headers={"Authorization": "Bearer caller-token"},
            )

    self_del = asyncio.run(run_delete(super_admin.admin.auth_user_id))
    ok_del = asyncio.run(run_delete(target_uuid))
    assert self_del.status_code == 400
    assert ok_del.status_code == 204
    assert deleted_auth_ids == [target_uuid]

    # update_admin_role returns ok=False if 0 rows matched
    monkeypatch.setattr(auth_service, "verify_admin_session", lambda a, r, config: super_admin)
    monkeypatch.setattr(
        auth_service,
        "create_supabase_client",
        lambda config: FakeProfileClient([]),
    )
    empty_update = update_admin_role(
        "caller-token",
        "",
        target_uuid,
        "admin",
        config=SupabaseConfig(url="https://example.supabase.co", anon_key="anon"),
    )
    assert not empty_update.ok
    assert "not found" in empty_update.message.lower()

    # delete_admin routes through DELETE /admin-users/{id}
    called_delete = {}
    monkeypatch.setattr(
        auth_service.httpx,
        "delete",
        lambda url, *, headers, timeout, follow_redirects: (
            called_delete.update(url=url, headers=headers)
            or SimpleNamespace(status_code=204, raise_for_status=lambda: None)
        ),
    )
    del_outcome = delete_admin(
        "caller-token",
        "",
        target_uuid,
        config=SupabaseConfig(
            url="https://example.supabase.co",
            anon_key="anon",
            admin_api_url="http://127.0.0.1:8000",
        ),
    )
    assert del_outcome.ok
    assert called_delete["url"] == f"http://127.0.0.1:8000/admin-users/{target_uuid}"


def test_session_store_derives_fernet_for_long_custom_key_and_rejects_short(
    monkeypatch, tmp_path
):
    db_path = tmp_path / "custom_key_sessions.sqlite3"
    sid = new_session_id()
    session = AuthSession(
        access_token="access-token",
        refresh_token="refresh-token",
        admin=AdminProfile(
            id="p1",
            auth_user_id="11111111-1111-4111-8111-111111111111",
            full_name="Admin",
            email="admin@example.com",
            role="admin",
        ),
    )
    monkeypatch.setenv("NILM_SESSION_DB_PATH", str(db_path))
    monkeypatch.setenv("NILM_SESSION_ENCRYPTION_KEY", "9f3b7c1d5e8a2f4b6c9d0e1a3b5ca3b5c7d9e1f2a4b6c8d0e2")
    save_session(sid, session)
    assert load_session(sid) == session

    monkeypatch.setenv("NILM_SESSION_ENCRYPTION_KEY", "too-short")
    with pytest.raises(RuntimeError, match="invalid"):
        save_session(sid, session)


def test_session_store_falls_back_when_configured_db_path_unwritable(
    monkeypatch, tmp_path
):
    blocker_file = tmp_path / "not_a_dir"
    blocker_file.write_text("x", encoding="utf-8")
    unwritable_db = blocker_file / "sessions.sqlite3"
    sid = new_session_id()
    session = AuthSession(
        access_token="access-token",
        refresh_token="refresh-token",
        admin=AdminProfile(
            id="p1",
            auth_user_id="11111111-1111-4111-8111-111111111111",
            full_name="Admin",
            email="admin@example.com",
            role="admin",
        ),
    )
    monkeypatch.setenv("NILM_SESSION_DB_PATH", str(unwritable_db))
    monkeypatch.setenv(
        "NILM_SESSION_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii")
    )
    save_session(sid, session)
    assert load_session(sid) == session
