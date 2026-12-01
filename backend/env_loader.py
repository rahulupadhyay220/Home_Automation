import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"


def load_local_env() -> None:
    """Load the project .env file for local runs without overriding OS env or pytest."""
    if load_dotenv is None or "PYTEST_CURRENT_TEST" in os.environ:
        return
    if _ENV_PATH.is_file():
        load_dotenv(_ENV_PATH, override=False)
