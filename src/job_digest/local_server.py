"""The request guards shared by the local pages.

Both pages serve private data, so they listen on loopback only and refuse any
request without this run's token: another web page open in the same browser can
reach the port.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Mapping
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

MAX_BODY_BYTES = 5 * 1024 * 1024
JSON_TYPE = "application/json; charset=utf-8"
HTML_TYPE = "text/html; charset=utf-8"

Response = tuple[int, str, bytes]


def json_response(status: int, data: object) -> Response:
    return status, JSON_TYPE, json.dumps(data).encode()


def error_response(status: int, message: str) -> Response:
    return json_response(status, {"error": message})


def authorize(
    method: str,
    path: str,
    headers: Mapping[str, str] | Message,
    *,
    port: int,
    token: str,
    token_header: str,
) -> Response | None:
    """The refusal to send, or ``None`` when the request may go on."""
    if headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
        return error_response(403, "refused")
    url = urlsplit(path)
    # A browser opening the page can only pass the token in the link.
    given = (
        parse_qs(url.query).get("token", [""])[0]
        if method == "GET" and url.path == "/"
        else headers.get(token_header, "")
    )
    if not secrets.compare_digest(given.encode(), token.encode()):
        return error_response(403, "refused")
    return None


class LocalApp(Protocol):
    port: int

    def handle(
        self, method: str, path: str, headers: Mapping[str, str] | Message, body: bytes
    ) -> Response: ...


def make_server(app: LocalApp) -> ThreadingHTTPServer:
    """Bind the loopback port; raises ``OSError`` when it is taken."""

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def do_GET(self) -> None:
            self._serve()

        def do_POST(self) -> None:
            self._serve()

        def log_message(self, format: str, *args: object) -> None:
            """Silent: the default line prints the URL, which holds the token."""

        def _serve(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0:
                status, content_type, payload = error_response(400, "bad request")
            else:
                # One byte over the limit is enough for the app to refuse it.
                body = self.rfile.read(min(length, MAX_BODY_BYTES + 1))
                status, content_type, payload = app.handle(
                    self.command, self.path, self.headers, body
                )
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; "
                "script-src 'unsafe-inline'; connect-src 'self'",
            )
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", app.port), Handler)
    server.daemon_threads = True
    return server
