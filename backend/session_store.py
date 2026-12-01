import base64
from dataclasses import asdict
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import threading

from cryptography.fernet import Fernet, InvalidToken

from backend.auth_validators import AdminProfile, AuthSession

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "nilm_admin_session"
SESSION_COOKIE_MAX_AGE = 400 * 24 * 60 * 60
SESSION_ID_LENGTH = 43
SESSION_ID_PATTERN = re.compile(rf"^[A-Za-z0-9_-]{{{SESSION_ID_LENGTH}}}$")
_SESSION_IDLE_PURGE_DAYS = 30
_DEFAULT_DATABASE_PATH = (
    Path(__file__).resolve().parent / "data" / "admin_sessions.sqlite3"
)
_FALLBACK_DATABASE_PATH = (
    Path(tempfile.gettempdir()) / "nilm_admin_sessions.sqlite3"
)
_INITIALIZED_PATHS: set[Path] = set()
_RESOLVED_DB_PATHS: dict[str, Path] = {}
_INIT_LOCK = threading.Lock()


def new_session_id() -> str:
    return secrets.token_urlsafe(32)


def _session_database_path() -> Path:
    configured_path = os.getenv("NILM_SESSION_DB_PATH", "").strip()
    if configured_path in _RESOLVED_DB_PATHS:
        return _RESOLVED_DB_PATHS[configured_path]
    return Path(configured_path) if configured_path else _DEFAULT_DATABASE_PATH


def _init_sqlite_file(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path), timeout=5.0)
    try:
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_sessions (
                    session_id TEXT PRIMARY KEY,
                    encrypted_session BLOB NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                DELETE FROM admin_sessions
                WHERE updated_at < datetime('now', ?)
                """,
                (f"-{_SESSION_IDLE_PURGE_DAYS} days",),
            )
    finally:
        connection.close()


def _ensure_initialized(database_path: Path) -> Path:
    configured_key = os.getenv("NILM_SESSION_DB_PATH", "").strip()
    resolved = database_path.resolve()
    if resolved in _INITIALIZED_PATHS:
        return database_path
    with _INIT_LOCK:
        if resolved in _INITIALIZED_PATHS:
            return database_path
        candidates = [database_path]
        if database_path != _DEFAULT_DATABASE_PATH:
            candidates.append(_DEFAULT_DATABASE_PATH)
        candidates.append(_FALLBACK_DATABASE_PATH)

        last_exc: Exception | None = None
        for candidate in candidates:
            try:
                _init_sqlite_file(candidate)
                _INITIALIZED_PATHS.add(candidate.resolve())
                if configured_key:
                    _RESOLVED_DB_PATHS[configured_key] = candidate
                if candidate != database_path:
                    logger.warning(
                        "Session DB path %s was unavailable; using %s.",
                        database_path,
                        candidate,
                    )
                return candidate
            except (OSError, sqlite3.Error) as exc:
                last_exc = exc
        raise last_exc  # type: ignore[misc]


def _connect() -> sqlite3.Connection:
    database_path = _ensure_initialized(_session_database_path())
    connection = sqlite3.connect(str(database_path), timeout=5.0)
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def _cipher() -> Fernet:
    key = os.getenv("NILM_SESSION_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError("NILM_SESSION_ENCRYPTION_KEY is not configured.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        if len(key) < 32:
            raise RuntimeError("NILM_SESSION_ENCRYPTION_KEY is invalid.") from exc
        logger.warning(
            "NILM_SESSION_ENCRYPTION_KEY is not raw Fernet base64; deriving Fernet key via SHA-256."
        )
        derived = base64.urlsafe_b64encode(hashlib.sha256(key.encode("utf-8")).digest())
        return Fernet(derived)


def save_session(session_id: str, session: AuthSession) -> None:
    if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(
        session_id
    ):
        raise ValueError("Invalid persistent session identifier.")
    encrypted = _cipher().encrypt(
        json.dumps(asdict(session), separators=(",", ":")).encode("utf-8")
    )
    connection = _connect()
    try:
        with connection:
            connection.execute(
                """
                INSERT INTO admin_sessions (session_id, encrypted_session)
                VALUES (?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    encrypted_session = excluded.encrypted_session,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (session_id, encrypted),
            )
            connection.execute(
                """
                DELETE FROM admin_sessions
                WHERE updated_at < datetime('now', ?)
                """,
                (f"-{_SESSION_IDLE_PURGE_DAYS} days",),
            )
    finally:
        connection.close()


def load_session(session_id: str) -> AuthSession | None:
    if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(
        session_id
    ):
        return None
    connection = _connect()
    try:
        row = connection.execute(
            "SELECT encrypted_session FROM admin_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    finally:
        connection.close()

    if row is None:
        return None
    cipher = _cipher()
    try:
        payload = json.loads(cipher.decrypt(bytes(row[0])))
        return AuthSession(
            access_token=payload["access_token"],
            refresh_token=payload["refresh_token"],
            admin=AdminProfile(**payload["admin"]),
        )
    except (InvalidToken, ValueError, KeyError, TypeError) as exc:
        logger.warning(
            "Removing unreadable persistent session (%s); user must re-authenticate.",
            type(exc).__name__,
        )
        try:
            delete_session(session_id)
        except sqlite3.Error:
            logger.warning("Could not delete corrupted session row.", exc_info=True)
        return None


def delete_session(session_id: str) -> None:
    if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(
        session_id
    ):
        return
    connection = _connect()
    try:
        with connection:
            connection.execute(
                "DELETE FROM admin_sessions WHERE session_id = ?",
                (session_id,),
            )
    finally:
        connection.close()
