import asyncio
import atexit
from contextlib import suppress
import logging
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import httpx
import uvicorn
import websockets

from backend.env_loader import load_local_env

load_local_env()

logger = logging.getLogger(__name__)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_HOP_BY_HOP_HEADERS = frozenset(
    {
        b"connection",
        b"keep-alive",
        b"proxy-authenticate",
        b"proxy-authorization",
        b"te",
        b"trailers",
        b"transfer-encoding",
        b"upgrade",
    }
)
_BLOCKED_PUBLIC_PREFIXES = ("/internal", "/admin-users")
_GATEWAY_SECURITY_HEADERS: list[tuple[bytes, bytes]] = [
    (b"x-frame-options", b"DENY"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]


def _is_blocked_public_path(path: str) -> bool:
    return any(
        path == prefix or path.startswith(f"{prefix}/")
        for prefix in _BLOCKED_PUBLIC_PREFIXES
    )


def _is_auth_path(path: str) -> bool:
    return path == "/auth" or path.startswith("/auth/")


def _target_for_path(path: str, auth_origin: str, app_origin: str) -> str:
    return auth_origin if _is_auth_path(path) else app_origin


def _build_forwarded_headers(
    raw_headers: list[tuple[bytes, bytes]],
    *,
    scheme: str,
    client_host: str,
) -> list[tuple[bytes, bytes]]:
    forwarded: list[tuple[bytes, bytes]] = []
    has_x_forwarded_proto = False
    has_x_forwarded_host = False
    host_value = b""

    for name, value in raw_headers:
        lower = name.lower()
        if lower in _HOP_BY_HOP_HEADERS:
            continue
        if lower == b"host":
            host_value = value
        elif lower == b"x-forwarded-proto":
            has_x_forwarded_proto = True
        elif lower == b"x-forwarded-host":
            has_x_forwarded_host = True
        forwarded.append((name, value))

    if not has_x_forwarded_proto and scheme:
        forwarded.append((b"x-forwarded-proto", scheme.encode("latin-1")))
    if not has_x_forwarded_host and host_value:
        forwarded.append((b"x-forwarded-host", host_value))
    if client_host:
        forwarded.append((b"x-forwarded-for", client_host.encode("latin-1")))
    forwarded.append((b"x-nilm-gateway", b"1"))
    return forwarded


async def _read_http_body(receive: Any) -> bytes:
    chunks: list[bytes] = []
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            break
        body = message.get("body", b"")
        if body:
            chunks.append(body)
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


def _merge_security_headers(
    raw_response_headers: list[tuple[bytes, bytes]],
    *,
    is_https: bool,
) -> list[tuple[bytes, bytes]]:
    existing_names = {name.lower() for name, _ in raw_response_headers}
    headers = list(raw_response_headers)
    for sec_name, sec_value in _GATEWAY_SECURITY_HEADERS:
        if sec_name not in existing_names:
            headers.append((sec_name, sec_value))
    if is_https and b"strict-transport-security" not in existing_names:
        headers.append((b"strict-transport-security", b"max-age=31536000"))
    return headers


def _is_https_request(scope: dict[str, Any]) -> bool:
    if scope.get("scheme", "http").lower() == "https":
        return True
    for name, value in scope.get("headers", ()):
        if name.lower() == b"x-forwarded-proto":
            return value.decode("latin-1").split(",")[0].strip().lower() == "https"
    return False


async def _send_status(send: Any, status_code: int, message: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"text/plain; charset=utf-8"),
                (b"content-length", str(len(message)).encode("ascii")),
                *_GATEWAY_SECURITY_HEADERS,
            ],
        }
    )
    await send({"type": "http.response.body", "body": message})


def _is_same_origin_websocket(raw_headers: list[tuple[bytes, bytes]]) -> bool:
    host_header = ""
    forwarded_host = ""
    origin_header = ""
    for name, value in raw_headers:
        lower = name.lower()
        if lower == b"x-forwarded-host":
            forwarded_host = value.decode("latin-1").split(",")[0].strip()
        elif lower == b"host":
            host_header = value.decode("latin-1").strip()
        elif lower == b"origin":
            origin_header = value.decode("latin-1").strip()
    if not origin_header:
        return True
    origin_host = (urlsplit(origin_header).hostname or "").lower()
    if not origin_host:
        return False
    allowed_hosts = {
        (urlsplit(f"//{candidate}").hostname or "").lower()
        for candidate in (forwarded_host, host_header)
        if candidate
    }
    return origin_host in allowed_hosts


def create_gateway_app(
    *,
    auth_origin: str = "http://127.0.0.1:8000",
    app_origin: str = "http://127.0.0.1:8501",
    http_client: httpx.AsyncClient | None = None,
):
    """Create the single-port ASGI gateway routing /auth/* to FastAPI and / to Streamlit."""
    auth_base = auth_origin.rstrip("/")
    app_base = app_origin.rstrip("/")
    owns_client = http_client is None
    shared_client = http_client or httpx.AsyncClient(
        follow_redirects=False,
        timeout=httpx.Timeout(60.0, connect=10.0),
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        trust_env=False,
    )

    async def app(scope: dict[str, Any], receive: Any, send: Any) -> None:
        scope_type = scope["type"]

        if scope_type == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    if owns_client:
                        await shared_client.aclose()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
            return

        path = scope.get("path", "/")

        if scope_type == "http":
            if _is_blocked_public_path(path):
                await _send_status(send, 404, b"Not Found")
                return

            target_base = _target_for_path(path, auth_base, app_base)
            query_string = scope.get("query_string", b"").decode("latin-1")
            target_url = f"{target_base}{path}"
            if query_string:
                target_url = f"{target_url}?{query_string}"

            body = await _read_http_body(receive)
            client_info = scope.get("client")
            client_host = client_info[0] if client_info else ""
            headers = _build_forwarded_headers(
                list(scope.get("headers", ())),
                scheme=scope.get("scheme", "http"),
                client_host=client_host,
            )

            try:
                async with shared_client.stream(
                    scope["method"],
                    target_url,
                    headers=headers,
                    content=body,
                ) as upstream:
                    filtered_headers = [
                        (name, value)
                        for name, value in upstream.headers.raw
                        if name.lower() not in _HOP_BY_HOP_HEADERS
                    ]
                    response_headers = _merge_security_headers(
                        filtered_headers,
                        is_https=_is_https_request(scope),
                    )
                    await send(
                        {
                            "type": "http.response.start",
                            "status": upstream.status_code,
                            "headers": response_headers,
                        }
                    )
                    if upstream.is_stream_consumed:
                        await send(
                            {
                                "type": "http.response.body",
                                "body": upstream.content,
                                "more_body": False,
                            }
                        )
                    else:
                        async for chunk in upstream.aiter_raw():
                            if chunk:
                                await send(
                                    {
                                        "type": "http.response.body",
                                        "body": chunk,
                                        "more_body": True,
                                    }
                                )
                        await send(
                            {"type": "http.response.body", "body": b"", "more_body": False}
                        )
            except httpx.HTTPError:
                logger.exception("Upstream HTTP request failed for %s", path)
                await _send_status(send, 502, b"Upstream service unavailable.")
            return

        if scope_type == "websocket":
            raw_ws_headers = list(scope.get("headers", ()))
            if (
                _is_blocked_public_path(path)
                or _is_auth_path(path)
                or not _is_same_origin_websocket(raw_ws_headers)
            ):
                await send({"type": "websocket.close", "code": 1008})
                return

            parsed = urlsplit(app_base)
            ws_scheme = "wss" if parsed.scheme == "https" else "ws"
            query_string = scope.get("query_string", b"").decode("latin-1")
            target_ws = f"{ws_scheme}://{parsed.netloc}{path}"
            if query_string:
                target_ws = f"{target_ws}?{query_string}"

            subprotocols = [str(proto) for proto in scope.get("subprotocols", ())]
            extra_headers = []
            for name, value in raw_ws_headers:
                lower = name.lower()
                if lower in {
                    b"cookie",
                    b"user-agent",
                    b"x-forwarded-for",
                    b"x-forwarded-host",
                    b"x-forwarded-proto",
                }:
                    extra_headers.append(
                        (name.decode("latin-1"), value.decode("latin-1"))
                    )

            try:
                async with websockets.connect(
                    target_ws,
                    origin=f"http://{parsed.netloc}",
                    additional_headers=extra_headers,
                    subprotocols=subprotocols or None,
                    open_timeout=15.0,
                    max_size=None,
                ) as upstream_ws:
                    accept_message: dict[str, Any] = {"type": "websocket.accept"}
                    if upstream_ws.subprotocol:
                        accept_message["subprotocol"] = upstream_ws.subprotocol
                    await send(accept_message)

                    async def client_to_upstream() -> None:
                        while True:
                            message = await receive()
                            msg_type = message["type"]
                            if msg_type == "websocket.disconnect":
                                await upstream_ws.close(
                                    code=message.get("code", 1000)
                                )
                                return
                            if msg_type == "websocket.receive":
                                if message.get("text") is not None:
                                    await upstream_ws.send(message["text"])
                                elif message.get("bytes") is not None:
                                    await upstream_ws.send(message["bytes"])

                    async def upstream_to_client() -> None:
                        try:
                            async for payload in upstream_ws:
                                if isinstance(payload, bytes):
                                    await send(
                                        {
                                            "type": "websocket.send",
                                            "bytes": payload,
                                        }
                                    )
                                else:
                                    await send(
                                        {
                                            "type": "websocket.send",
                                            "text": payload,
                                        }
                                    )
                        except websockets.ConnectionClosed as exc:
                            await send(
                                {
                                    "type": "websocket.close",
                                    "code": exc.code or 1000,
                                }
                            )
                            return
                        await send({"type": "websocket.close", "code": 1000})

                    done, pending = await asyncio.wait(
                        [
                            asyncio.create_task(client_to_upstream()),
                            asyncio.create_task(upstream_to_client()),
                        ],
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                        with suppress(asyncio.CancelledError):
                            await task
                    for task in done:
                        with suppress(websockets.ConnectionClosed):
                            task.result()
            except Exception:
                logger.exception("Upstream WebSocket proxy failed for %s", path)
                with suppress(Exception):
                    await send({"type": "websocket.close", "code": 1011})
            return

    return app


def _prepare_child_env() -> dict[str, str]:
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "").strip()
    project_root_str = str(_PROJECT_ROOT)
    if existing_pythonpath:
        parts = existing_pythonpath.split(os.pathsep)
        if project_root_str not in parts:
            env["PYTHONPATH"] = f"{project_root_str}{os.pathsep}{existing_pythonpath}"
    else:
        env["PYTHONPATH"] = project_root_str

    if len(env.get("NILM_SESSION_API_KEY", "").strip()) < 32:
        logger.warning(
            "NILM_SESSION_API_KEY is missing or too short; generating an ephemeral key for this instance."
        )
        env["NILM_SESSION_API_KEY"] = secrets.token_urlsafe(32)

    if not env.get("NILM_SESSION_ENCRYPTION_KEY", "").strip():
        logger.warning(
            "NILM_SESSION_ENCRYPTION_KEY is missing; generating an ephemeral Fernet key."
        )
        env["NILM_SESSION_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")

    return env


def _wait_for_http_ready(url: str, timeout_seconds: float = 45.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            response = httpx.get(url, timeout=1.0, trust_env=False)
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for readiness check at {url}.")


def _watch_children(
    procs: tuple[subprocess.Popen, ...],
    stop_event: threading.Event,
    exit_state: dict[str, int],
) -> None:
    while not stop_event.is_set():
        for proc in procs:
            code = proc.poll()
            if code is not None:
                logger.error("Child process PID %s exited unexpectedly with %s.", proc.pid, code)
                exit_state["code"] = 1
                stop_event.set()
                with suppress(Exception):
                    os.kill(os.getpid(), signal.SIGTERM)
                return
        stop_event.wait(2.0)


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    env = _prepare_child_env()
    os.environ.update(env)

    public_host = env.get("HOST", "0.0.0.0")
    public_port = int(env.get("PORT", "8501"))
    auth_port = int(env.get("NILM_INTERNAL_AUTH_PORT", "18000"))
    app_port = int(env.get("NILM_INTERNAL_APP_PORT", "18501"))
    if public_port in {auth_port, app_port}:
        auth_port = 18000 if public_port != 18000 else 18002
        app_port = 18501 if public_port != 18501 else 18502

    env["NILM_ADMIN_API_URL"] = f"http://127.0.0.1:{auth_port}"

    auth_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.admin_api:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(auth_port),
    ]
    streamlit_cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(_PROJECT_ROOT / "frontend" / "app.py"),
        "--server.address",
        "127.0.0.1",
        "--server.port",
        str(app_port),
        "--server.headless",
        "true",
    ]

    auth_proc = subprocess.Popen(auth_cmd, cwd=str(_PROJECT_ROOT), env=env)
    app_proc = subprocess.Popen(streamlit_cmd, cwd=str(_PROJECT_ROOT), env=env)
    stop_event = threading.Event()
    exit_state = {"code": 0}

    def _shutdown(*_args: Any) -> None:
        stop_event.set()
        for proc in (app_proc, auth_proc):
            if proc.poll() is None:
                proc.terminate()
        for proc in (app_proc, auth_proc):
            if proc.poll() is None:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    atexit.register(_shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    try:
        _wait_for_http_ready(f"http://127.0.0.1:{auth_port}/internal/health", timeout_seconds=30.0)
        _wait_for_http_ready(f"http://127.0.0.1:{app_port}/_stcore/health", timeout_seconds=45.0)
        watcher = threading.Thread(
            target=_watch_children,
            args=((auth_proc, app_proc), stop_event, exit_state),
            daemon=True,
        )
        watcher.start()

        gateway_app = create_gateway_app(
            auth_origin=f"http://127.0.0.1:{auth_port}",
            app_origin=f"http://127.0.0.1:{app_port}",
        )
        uvicorn.run(
            gateway_app,
            host=public_host,
            port=public_port,
            log_level="info",
            ws="websockets",
        )
    finally:
        _shutdown()
    return exit_state["code"]


if __name__ == "__main__":
    raise SystemExit(main())
