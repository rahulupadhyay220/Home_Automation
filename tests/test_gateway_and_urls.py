import asyncio

import httpx

from NILM_Project.backend import admin_api, gateway
from NILM_Project.backend.auth_service import (
    load_supabase_config,
    resolve_public_auth_url,
)


def test_resolve_public_auth_url_uses_public_request_host_instead_of_loopback(
    monkeypatch,
):
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)

    resolved = resolve_public_auth_url(
        "http://127.0.0.1:8000",
        host="nilm-dashboard.onrender.com",
        forwarded_proto="https",
    )

    assert resolved == "https://nilm-dashboard.onrender.com"


def test_resolve_public_auth_url_keeps_loopback_for_local_dev(monkeypatch):
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)

    resolved = resolve_public_auth_url(
        "http://127.0.0.1:8000",
        host="127.0.0.1:8501",
        forwarded_proto="http",
    )

    assert resolved == "http://127.0.0.1:8000"


def test_load_supabase_config_uses_render_external_url(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://nilm-dashboard.onrender.com")
    monkeypatch.delenv("NILM_AUTH_PUBLIC_URL", raising=False)
    monkeypatch.delenv("SUPABASE_REDIRECT_URL", raising=False)

    cfg = load_supabase_config()

    assert cfg.auth_url == "https://nilm-dashboard.onrender.com"
    assert cfg.redirect_url == "https://nilm-dashboard.onrender.com"


def test_dashboard_url_uses_forwarded_origin_when_unset(monkeypatch):
    monkeypatch.delenv("NILM_DASHBOARD_URL", raising=False)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)

    async def check():
        transport = httpx.ASGITransport(app=admin_api.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
        ) as client:
            return await client.get(
                "/auth/logout",
                headers={
                    "host": "nilm-dashboard.onrender.com",
                    "x-forwarded-proto": "https",
                    "x-nilm-gateway": "1",
                },
            )

    response = asyncio.run(check())

    assert response.status_code == 303
    assert response.headers["location"] == "https://nilm-dashboard.onrender.com"


def test_gateway_routes_auth_blocks_internal_and_forwards_app():
    seen_targets: list[tuple[str, str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_targets.append((request.method, request.url.host, request.url.path))
        if request.url.port == 8000:
            headers = [
                ("set-cookie", "cookie_a=1; Path=/; HttpOnly"),
                ("set-cookie", "cookie_b=2; Path=/auth/; HttpOnly"),
                ("location", "https://nilm-dashboard.onrender.com"),
            ]
            return httpx.Response(303, headers=headers)
        return httpx.Response(200, text="streamlit-home")

    async def run_checks():
        upstream_client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=False,
        )
        app = gateway.create_gateway_app(
            auth_origin="http://auth-upstream:8000",
            app_origin="http://app-upstream:8501",
            http_client=upstream_client,
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="https://nilm-dashboard.onrender.com",
            follow_redirects=False,
        ) as client:
            auth_res = await client.get("/auth/login")
            home_res = await client.get("/")
            internal_res = await client.post("/internal/auth/session", json={})
            admin_users_res = await client.post("/admin-users", json={})
        await upstream_client.aclose()
        return auth_res, home_res, internal_res, admin_users_res

    auth_res, home_res, internal_res, admin_users_res = asyncio.run(run_checks())

    assert auth_res.status_code == 303
    assert len(auth_res.headers.get_list("set-cookie")) == 2
    assert home_res.status_code == 200
    assert home_res.text == "streamlit-home"
    assert internal_res.status_code == 404
    assert admin_users_res.status_code == 404
    assert seen_targets == [
        ("GET", "auth-upstream", "/auth/login"),
        ("GET", "app-upstream", "/"),
    ]


def test_gateway_websocket_origin_check():
    assert gateway._is_same_origin_websocket(
        [
            (b"host", b"127.0.0.1:10000"),
            (b"x-forwarded-host", b"nilm-dashboard.onrender.com"),
            (b"origin", b"https://nilm-dashboard.onrender.com"),
        ]
    )
    assert not gateway._is_same_origin_websocket(
        [
            (b"host", b"nilm-dashboard.onrender.com"),
            (b"origin", b"https://evil.example"),
        ]
    )
