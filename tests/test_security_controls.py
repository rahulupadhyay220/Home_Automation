import asyncio
from types import SimpleNamespace

import httpx

from NILM_Project.backend import admin_api, auth_service
from NILM_Project.backend.auth_service import (
    AdminProfile,
    AuthSession,
    SupabaseConfig,
    register_admin,
    save_admin_settings,
    sign_in_admin,
)
from NILM_Project.scripts.check_secrets import populated_sensitive_settings


def post_admin_user(*, headers=None, payload):
    async def send_request():
        transport = httpx.ASGITransport(app=admin_api.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.post(
                "/admin-users",
                headers=headers,
                json=payload,
            )

    return asyncio.run(send_request())


def test_admin_api_rejects_missing_bearer_token():
    response = post_admin_user(
        payload={
            "full_name": "Admin",
            "email": "admin@example.com",
            "password": "password123",
            "role": "admin",
        },
    )

    assert response.status_code == 401


def test_admin_api_rejects_regular_admin(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "server-only-test-key")
    regular_admin = AuthSession(
        access_token="caller-token",
        refresh_token="",
        admin=AdminProfile(
            id="profile-id",
            auth_user_id="user-id",
            full_name="Admin",
            email="admin@example.com",
            role="admin",
        ),
    )
    monkeypatch.setattr(
        admin_api,
        "verify_admin_session",
        lambda access_token, config: regular_admin,
    )

    response = post_admin_user(
        headers={"Authorization": "Bearer caller-token"},
        payload={
            "full_name": "New Admin",
            "email": "new-admin@example.com",
            "password": "password123",
            "role": "admin",
        },
    )

    assert response.status_code == 403


def test_admin_api_uses_actor_jwt_for_audited_profile_insert(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "server-only-test-key")
    super_admin = AuthSession(
        access_token="caller-token",
        refresh_token="",
        admin=AdminProfile(
            id="profile-id",
            auth_user_id="super-user-id",
            full_name="Super Admin",
            email="super@example.com",
            role="super_admin",
        ),
    )
    monkeypatch.setattr(
        admin_api,
        "verify_admin_session",
        lambda access_token, config: super_admin,
    )
    service_key_used = []

    class FakeServiceAuth:
        class admin:
            @staticmethod
            def create_user(payload):
                return SimpleNamespace(
                    user=SimpleNamespace(id="11111111-1111-4111-8111-111111111111")
                )

    class FakeProfileClient:
        def __init__(self):
            self.actor_token = None
            self.inserted_profile = None

            class Postgrest:
                def __init__(inner_self):
                    inner_self.token = None

                def auth(inner_self, token):
                    inner_self.token = token
                    self.actor_token = token

            self.postgrest = Postgrest()

        def table(self, table_name):
            assert table_name == "admins"
            return self

        def insert(self, payload):
            self.inserted_profile = payload
            return self

        def execute(self):
            return SimpleNamespace(
                data=[
                    {
                        "id": "profile-id",
                        **self.inserted_profile,
                        "created_at": "2026-12-01T00:00:00Z",
                    }
                ]
            )

    profile_client = FakeProfileClient()
    monkeypatch.setattr(
        admin_api,
        "create_client",
        lambda url, key, options: (
            service_key_used.append(key) or SimpleNamespace(auth=FakeServiceAuth())
        ),
    )
    monkeypatch.setattr(
        admin_api, "create_supabase_client", lambda config: profile_client
    )

    response = post_admin_user(
        headers={"Authorization": "Bearer caller-token"},
        payload={
            "full_name": "New Admin",
            "email": "new-admin@example.com",
            "password": "password123",
            "role": "admin",
        },
    )

    assert response.status_code == 200
    assert service_key_used == ["server-only-test-key"]
    assert profile_client.actor_token == "caller-token"
    assert response.json()["auth_user_id"] == "11111111-1111-4111-8111-111111111111"


def test_invalid_login_email_is_rejected_before_supabase_call():
    outcome = sign_in_admin("not-an-email", "password")

    assert not outcome.ok
    assert outcome.message == "Invalid email or password."


def test_admin_registration_rejects_invalid_email_before_supabase_call():
    outcome = register_admin("Admin", "invalid", "password123", role="admin")

    assert not outcome.ok
    assert outcome.message == "Enter a valid email address."


def test_admin_registration_sends_actor_token_to_private_api(monkeypatch):
    actor = AuthSession(
        access_token="super-admin-token",
        refresh_token="",
        admin=AdminProfile(
            id="profile-id",
            auth_user_id="super-user-id",
            full_name="Super Admin",
            email="super@example.com",
            role="super_admin",
        ),
    )
    request_data = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "id": "admin-profile-id",
                "auth_user_id": "11111111-1111-4111-8111-111111111111",
                "full_name": "New Admin",
                "email": "new-admin@example.com",
                "role": "admin",
                "created_at": "",
            }

    monkeypatch.setattr(
        auth_service,
        "verify_admin_session",
        lambda access_token, refresh_token, config: actor,
    )

    def fake_post(url, *, headers, json, timeout, follow_redirects):
        request_data.update(
            url=url,
            headers=headers,
            payload=json,
            timeout=timeout,
            follow_redirects=follow_redirects,
        )
        return FakeResponse()

    monkeypatch.setattr(auth_service.httpx, "post", fake_post)
    outcome = register_admin(
        "New Admin",
        "new-admin@example.com",
        "password123",
        role="admin",
        actor_access_token=actor.access_token,
        config=SupabaseConfig(
            url="https://example.supabase.co",
            anon_key="anon-key",
            admin_api_url="http://127.0.0.1:8000",
        ),
    )

    assert outcome.ok
    assert request_data["url"] == "http://127.0.0.1:8000/admin-users"
    assert request_data["headers"]["Authorization"] == "Bearer super-admin-token"
    assert request_data["payload"]["role"] == "admin"
    assert request_data["follow_redirects"] is False


def test_settings_validation_rejects_out_of_range_value_before_authentication():
    outcome = save_admin_settings(
        "invalid",
        "",
        -1,
        2000,
        config=SupabaseConfig(url="", anon_key=""),
    )

    assert not outcome.ok
    assert outcome.message == "Tariff must be between 0 and 999999.99."


def test_settings_validation_rejects_fractional_threshold():
    outcome = save_admin_settings(
        "invalid",
        "",
        8,
        2000.5,
        config=SupabaseConfig(url="", anon_key=""),
    )

    assert not outcome.ok
    assert outcome.message == "Load threshold must be between 500 and 10000 watts."


def test_secret_scanner_detects_populated_privileged_settings_only():
    assert populated_sensitive_settings(
        '[supabase]\nservice_role_key = ""\npassword = "your-secret"\n'
    ) == []
    assert populated_sensitive_settings(
        '[supabase]\nservice_role_key = "private-value"\n'
    ) == [(2, "service_role_key")]
