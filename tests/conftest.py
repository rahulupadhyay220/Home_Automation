from pathlib import Path
import sys

import pytest

PROJECT_ROOT = str(Path(__file__).resolve().parents[1])
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


@pytest.fixture(autouse=True)
def _reset_rate_limiters():
    from backend import admin_api, auth_service

    admin_api._login_attempts.clear()
    auth_service._reset_attempts.clear()
    yield
    admin_api._login_attempts.clear()
    auth_service._reset_attempts.clear()
