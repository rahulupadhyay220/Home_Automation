# Basic sanity tests for the Home Automation project

import pytest
from NILM_Project.backend.auth_service import (
    load_supabase_config,
    ALLOWED_ADMIN_ROLES,
)

@pytest.fixture(autouse=True)
def set_dummy_env(monkeypatch):
    # Provide dummy Supabase config so the function can succeed
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    # No service role key needed for these tests
    yield

def test_load_supabase_config_returns_object():
    cfg = load_supabase_config()
    assert cfg.url.startswith("https://")
    assert cfg.anon_key != ""

def test_allowed_roles_contains_super_admin():
    assert "super_admin" in ALLOWED_ADMIN_ROLES
