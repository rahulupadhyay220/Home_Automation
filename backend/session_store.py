from dataclasses import asdict
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3

from cryptography.fernet import Fernet, InvalidToken

if __package__:
    from .auth_service import AdminProfile, AuthSession
else:
    from auth_service import AdminProfile, AuthSession

SESSION_COOKIE_NAME = "nilm_admin_session"
SESSION_COOKIE_MAX_AGE = 400 * 24 * 60 * 60
SESSION_ID_LENGTH = 43
SESSION_ID_PATTERN = re.compile(rf"^[A-Za-z0-9_-]{{{SESSION_ID_LENGTH}}}$")
_DEFAULT_DATABASE_PATH = (
    Path(__file__).resolve().parent / "data" / "admin_sessions.sqlite3"
)


def new_session_id() -> str:
    return secrets.token_urlsafe(32)


def _session_database_path() -> Path:
    configured_path = os.getenv("NILM_SESSION_DB_PATH", "").strip()
    return Path(configured_path) if configured_path else _DEFAULT_DATABASE_PATH


def _connect() -> sqlite3.Connection:
    database_path = _session_database_path()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path), timeout=5.0)
    try:
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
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
    except sqlite3.Error:
        connection.close()
        raise
    return connection


def _cipher() -> Fernet:
    key = os.getenv("NILM_SESSION_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError("NILM_SESSION_ENCRYPTION_KEY is not configured.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise RuntimeError("NILM_SESSION_ENCRYPTION_KEY is invalid.") from exc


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
    try:
        payload = json.loads(_cipher().decrypt(bytes(row[0])))
        return AuthSession(
            access_token=payload["access_token"],
            refresh_token=payload["refresh_token"],
            admin=AdminProfile(**payload["admin"]),
        )
    except (InvalidToken, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(
            "Stored admin session is invalid; check the encryption key and database."
        ) from exc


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
