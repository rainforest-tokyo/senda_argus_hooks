"""Capture Codex model traffic through a local loopback gateway."""

from __future__ import annotations

import http.client
import json
import os
import secrets
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from senda_argus_hooks.core.event import new_event
from senda_argus_hooks.exporters.jsonl import JsonlExporter

UPSTREAM = "chatgpt.com"
UPSTREAM_PATH = "/backend-api/codex"
GATEWAY_HEADER = "X-Senda-Argus-Capture-Key"
GATEWAY_KEY_ENV = "SENDA_ARGUS_CODEX_CAPTURE_KEY"
DEFAULT_GATEWAY_PORT = 8765
HOP_HEADERS = {
    "connection",
    "host",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
ROUTES = {("GET", "/models"), ("POST", "/responses"), ("POST", "/responses/compact")}


def _upstream_tls_context() -> ssl.SSLContext:
    if sys.platform == "darwin":
        defaults = ssl.get_default_verify_paths()
        system_cafile = Path("/etc/ssl/cert.pem")
        # Some macOS Python builds have no configured OpenSSL trust store.
        if (
            not defaults.cafile
            and not defaults.capath
            and defaults.openssl_cafile_env not in os.environ
            and defaults.openssl_capath_env not in os.environ
            and system_cafile.is_file()
        ):
            return ssl.create_default_context(cafile=str(system_cafile))
    return ssl.create_default_context()


def _body_extension(content_type: str, encoding: str) -> str:
    if encoding and encoding.lower() != "identity":
        return "bin"
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type == "application/json" or media_type.endswith("+json"):
        return "json"
    return "sse" if media_type == "text/event-stream" else "bin"


def _forward_headers(headers, exclude: set[str]) -> dict[str, str]:
    connection_fields = {
        name.strip().lower()
        for value in headers.get_all("Connection", [])
        for name in value.split(",")
    }
    blocked = HOP_HEADERS | connection_fields | exclude
    return {name: value for name, value in headers.items() if name.lower() not in blocked}


class CaptureGateway(ThreadingHTTPServer):
    def __init__(self, log_dir: Path, port: int = 0):
        self.log_dir = log_dir
        self.key = secrets.token_urlsafe(32)
        self.tls_context = _upstream_tls_context()
        self.exporter = JsonlExporter({"path": log_dir / "index.jsonl"})
        super().__init__(("127.0.0.1", port), CaptureRequest)


class CaptureRequest(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: CaptureGateway

    def log_message(self, format, *args):
        # Keep request headers and paths out of diagnostic output.
        pass

    def do_GET(self):
        self._forward()

    def do_POST(self):
        self._forward()

    def _forward(self):
        self.close_connection = True
        key = self.headers.get(GATEWAY_HEADER, "").removeprefix("Bearer ").encode()
        if not secrets.compare_digest(key, self.server.key.encode()):
            self.send_error(401)
            return
        url = urlsplit(self.path)
        if url.netloc or url.scheme or (self.command, url.path) not in ROUTES:
            self.send_error(404)
            return

        request_file = response_file = None
        status = None
        error = None
        request_encoding = response_encoding = ""
        started = monotonic()
        attempt_id = uuid4().hex
        connection = http.client.HTTPSConnection(UPSTREAM, timeout=300, context=self.server.tls_context)
        try:
            body = self._read_body()
            if body is None:
                return
            if self.command == "POST":
                content_type = self.headers.get("Content-Type", "")
                request_encoding = self.headers.get("Content-Encoding", "")
                ext = _body_extension(content_type, request_encoding)
                request_file = self.server.log_dir / f"{attempt_id}.request.{ext}"
                with request_file.open("xb") as output:
                    output.write(body)

            headers = _forward_headers(self.headers, {GATEWAY_HEADER.lower(), "accept-encoding"})
            headers["Accept-Encoding"] = "identity"
            query = f"?{url.query}" if url.query else ""
            connection.request(self.command, UPSTREAM_PATH + url.path + query, body or None, headers)
            response = connection.getresponse()
            self.send_response(response.status)
            for name, value in _forward_headers(response.headers, set()).items():
                self.send_header(name, value)
            self.send_header("Connection", "close")
            status = response.status
            self.end_headers()
            if request_file is None:
                while chunk := response.read1(65536):
                    self.wfile.write(chunk)
                return

            content_type = response.getheader("Content-Type", "")
            response_encoding = response.getheader("Content-Encoding", "")
            ext = _body_extension(content_type, response_encoding)
            response_file = self.server.log_dir / f"{attempt_id}.response.{ext}"
            with response_file.open("xb") as output:
                while chunk := response.read1(65536):
                    output.write(chunk)
                    self.wfile.write(chunk)
            if response.length:
                raise http.client.IncompleteRead(b"", response.length)
        except (http.client.HTTPException, OSError) as exc:
            error = type(exc).__name__
            if status is None:
                self.send_error(502, "Model gateway request failed")
        finally:
            connection.close()
            if request_file is not None:
                event = new_event(
                    project="codex",
                    environment="local",
                    event_type="llm.request",
                    trace_id=f"trace_{attempt_id}",
                    source={"component": "codex", "provider": "openai", "operation": url.path},
                    data={
                        "llm": {
                            "request_file": request_file.name,
                            "response_file": response_file.name if response_file else None,
                            "request_encoding": request_encoding or None,
                            "response_encoding": response_encoding or None,
                            "http_status": status,
                        },
                    },
                    status="success" if error is None and status is not None and 200 <= status < 300 else "error",
                    latency_ms=round((monotonic() - started) * 1000),
                    error={"type": error} if error else None,
                )
                self.server.exporter.export([event.to_dict()])

    def _read_body(self) -> bytes | None:
        if self.command == "GET":
            return b""
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not length.isascii() or not length.isdecimal():
            self.send_error(411)
            return None
        size = int(length)
        self.connection.settimeout(300)
        body = self.rfile.read(size)
        if len(body) != size:
            self.send_error(400, "Incomplete request body")
            return None
        return body


def _find_codex() -> str:
    binary = shutil.which("codex")
    if binary is not None:
        return binary
    if sys.platform == "darwin":
        for applications in (Path("/Applications"), Path.home() / "Applications"):
            bundle = applications / "Codex.app/Contents/Resources/codex-cli"
            for entry in ("bin/codex", "CodexCLI.app/Contents/MacOS/codex"):
                binary = shutil.which(str(bundle / entry))
                if binary is not None:
                    return binary
        raise RuntimeError(
            "codex executable not found on PATH or in Codex.app under /Applications or ~/Applications"
        )
    raise RuntimeError("codex executable not found on PATH")


def _prepare_log_dir(log_dir: Path) -> Path:
    log_dir = log_dir.expanduser().absolute()
    log_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = log_dir.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) & 0o077
    ):
        raise ValueError("The capture directory must be owned by the current user and private (0700)")
    return log_dir


def _desktop_provider_config(port: int, token_file: Path) -> str:
    return f'''[model_providers.senda-argus-desktop]
name = "Senda-Argus Desktop"
base_url = "http://127.0.0.1:{port}"
wire_api = "responses"
requires_openai_auth = true
supports_websockets = false

[model_providers.senda-argus-desktop.gateway_oauth]
delivery = {{ kind = "header", name = "{GATEWAY_HEADER}", scheme = "Bearer" }}

[model_providers.senda-argus-desktop.gateway_oauth.credential_export]
command = "/bin/cat"
args = [{json.dumps(str(token_file), ensure_ascii=False)}]'''


def serve(log_dir: Path, port: int = DEFAULT_GATEWAY_PORT) -> int:
    if not 0 <= port <= 65535:
        raise ValueError("--port must be between 0 and 65535")
    log_dir = _prepare_log_dir(log_dir)
    with CaptureGateway(log_dir, port) as gateway:
        token_file = log_dir / f".gateway-{gateway.server_port}.token"
        # Publish the private credential atomically for the Desktop helper.
        fd, name = tempfile.mkstemp(dir=log_dir)
        temporary_path = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="ascii") as temp:
                temp.write(gateway.key + "\n")
            temporary_path.replace(token_file)
        finally:
            temporary_path.unlink(missing_ok=True)
        try:
            print(
                f"Codex gateway listening on http://127.0.0.1:{gateway.server_port}",
                file=sys.stderr, flush=True,
            )
            print(f"Capturing API bodies in {log_dir}", file=sys.stderr, flush=True)
            print(_desktop_provider_config(gateway.server_port, token_file), flush=True)
            gateway.serve_forever()
        except KeyboardInterrupt:
            return 0
        finally:
            token_file.unlink(missing_ok=True)
    return 0


def launch(log_dir: Path) -> int:
    binary = _find_codex()
    log_dir = _prepare_log_dir(log_dir)
    with CaptureGateway(log_dir) as gateway:
        provider = (
            'model_providers.senda-argus={name="Senda-Argus", '
            f'base_url="http://127.0.0.1:{gateway.server_port}", '
            'wire_api="responses", requires_openai_auth=true, supports_websockets=false, '
            f'env_http_headers={{{json.dumps(GATEWAY_HEADER)}={json.dumps(GATEWAY_KEY_ENV)}}}}}'
        )
        env = {**os.environ, GATEWAY_KEY_ENV: gateway.key}
        for name in ("NO_PROXY", "no_proxy"):
            exclusions = os.environ.get(name, os.environ.get(name.swapcase(), ""))
            env[name] = ",".join(filter(None, (exclusions, "127.0.0.1")))
        thread = threading.Thread(target=gateway.serve_forever, daemon=True)
        thread.start()
        try:
            return subprocess.run(
                [binary, "--no-daemon", "-c", 'model_provider="senda-argus"', "-c", provider],
                env=env,
                check=False,
            ).returncode
        finally:
            gateway.shutdown()
            thread.join()
