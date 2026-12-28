"""The HTTP server of the local web app. Only this computer can use it.

Another website open in the same browser could try to send requests here. So each request must
name this server as its host, and a POST must come from its own page.
"""

from __future__ import annotations

import json
import os
import re
import socketserver
import sys
import threading
import time
import traceback
import webbrowser
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import parse_qsl, urlsplit

from cglib.web import api

DEFAULT_PORT = 8765
MAX_BODY = 100_000_000  # bytes, for one picture
MAX_JSON = 20_000_000
_TIMEOUT = 30  # seconds without any byte from the browser
_BODY_TIME = 60  # seconds for a whole picture, which comes from this same computer

_HOST = "127.0.0.1"
_JSON = "application/json"
_BINARY = "application/octet-stream"
# Fixed here, because the types that Python reads from the Windows registry can be wrong.
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
}
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
        "img-src 'self' blob:; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class Reply(NamedTuple):
    content: bytes
    type: str


class Refused(Exception):
    """A request that is not handled, with the sentence for the user."""

    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


def _json(value: object) -> Reply:
    return Reply(json.dumps(value, allow_nan=False).encode(), _JSON)


def _png(content: bytes) -> Reply:
    return Reply(content, "image/png")


def _parse(text: str | bytes) -> Any:
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as problem:
        raise ValueError("this is not a valid JSON file") from problem


_Query = dict[str, str]

_GET: dict[str, Callable[[_Query], Reply]] = {
    "/api/board": lambda q: _json(api.board_file(q.get("columns"), q.get("rows"), q.get("square"))),
    "/api/examples": lambda q: _json(api.example_list()),
    "/api/example": lambda q: _png(api.example_picture(q.get("name", ""))),
}
# These receive a picture as the body of the request.
_POST_PICTURE: dict[str, Callable[[_Query, bytes], Reply]] = {
    "/api/detect": lambda q, body: _json(api.detect(body, q.get("columns"), q.get("rows"))),
    "/api/preview": lambda q, body: _png(api.preview(body)),
    "/api/undistort": lambda q, body: _png(
        api.undistort(body, _parse(q.get("camera", "")), q.get("keep_all") == "1")
    ),
}
# These receive JSON.
_POST_JSON: dict[str, Callable[[Any], Reply]] = {
    "/api/calibrate": lambda data: _json(api.calibrate(data)),
    "/api/camera": lambda data: _json(api.describe(data)),
    "/api/surface": lambda data: _json(api.surface(data)),
    "/api/measure": lambda data: _json(api.measure(data)),
}


def _static_files() -> dict[str, Path]:
    """The only files that can be served, by URL. No URL is ever turned into a path."""
    folder = Path(__file__).parent / "static"
    files = {f"/{path.name}": path for path in folder.iterdir() if path.suffix in _TYPES}
    return {"/": folder / "index.html", **files}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option lets two programs use the same port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int = DEFAULT_PORT) -> None:
        super().__init__((_HOST, port), _Handler)
        self.port = int(self.server_address[1])
        self.url = f"http://{_HOST}:{self.port}/"
        names = [_HOST, "localhost"]
        self.hosts = {f"{name}:{self.port}" for name in names}
        if self.port == 80:  # browsers leave out the usual port
            self.hosts.update(names)
        self.files = _static_files()
        # Large pictures need a lot of memory, so only two are handled at the same time.
        self.work = threading.BoundedSemaphore(2)

    def server_bind(self) -> None:
        # HTTPServer also looks up the name of this computer, which can take many seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = _HOST, int(self.server_address[1])

    def handle_error(self, request: Any, client_address: Any) -> None:
        # The browser closes a connection when the user leaves the page. That is not a problem.
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    server: Server
    server_version = "CGLib"
    sys_version = ""
    timeout = _TIMEOUT

    def do_GET(self) -> None:
        self._answer(self._get)

    def do_POST(self) -> None:
        self._answer(self._post)

    def _answer(self, handle: Callable[[], Reply]) -> None:
        status = HTTPStatus.OK
        try:
            self._check_source()
            reply = handle()
        except Refused as refused:
            status, reply = refused.status, _error(refused)
        except ValueError as error:
            status, reply = HTTPStatus.BAD_REQUEST, _error(error)
        except (ConnectionError, TimeoutError):
            raise
        except MemoryError:
            status = HTTPStatus.INSUFFICIENT_STORAGE
            reply = _error("there is not enough memory for this picture")
        except Exception:
            traceback.print_exc()
            status = HTTPStatus.INTERNAL_SERVER_ERROR
            reply = _error("CGLib had an unexpected problem. The details are in the terminal")
        self.send_response(status)
        for name, value in _HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type", reply.type)
        self.send_header("Content-Length", str(len(reply.content)))
        self.end_headers()
        self.wfile.write(reply.content)

    def _check_source(self) -> None:
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        allowed = host in self.server.hosts
        if self.command == "POST" and origin is not None:
            allowed = allowed and origin.lower() in {f"http://{name}" for name in self.server.hosts}
        if not allowed:
            self._discard_body()
            raise Refused(HTTPStatus.FORBIDDEN, "only the CGLib page can use this address")

    def _get(self) -> Reply:
        url = urlsplit(self.path)
        if url.path in self.server.files:
            path = self.server.files[url.path]
            return Reply(path.read_bytes(), _TYPES[path.suffix])
        if url.path in _GET:
            with self.server.work:
                return _GET[url.path](dict(parse_qsl(url.query)))
        raise Refused(HTTPStatus.NOT_FOUND, "this page does not exist")

    def _post(self) -> Reply:
        url = urlsplit(self.path)
        if url.path in _POST_PICTURE:
            with self.server.work:
                body = self._body(_BINARY, MAX_BODY)
                return _POST_PICTURE[url.path](dict(parse_qsl(url.query)), body)
        if url.path in _POST_JSON:
            with self.server.work:
                return _POST_JSON[url.path](_parse(self._body(_JSON, MAX_JSON)))
        self._discard_body()
        raise Refused(HTTPStatus.NOT_FOUND, "this page does not exist")

    def _body(self, content_type: str, limit: int) -> bytes:
        length = self._length()
        if length is None:
            raise Refused(HTTPStatus.LENGTH_REQUIRED, "the size of the request is missing")
        if self.headers.get_content_type() != content_type:
            self._discard_body()
            raise Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, f"send this as {content_type}")
        if length > limit:
            self._discard_body()
            raise Refused(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"this file is too large, the limit is {limit // 1_000_000} MB",
            )
        return self._read(length)

    def _read(self, length: int) -> bytes:
        """The body. A program that sends it very slowly must not block the others."""
        end = time.monotonic() + _BODY_TIME
        body = bytearray()
        while len(body) < length:
            if time.monotonic() > end:
                self.close_connection = True
                raise Refused(HTTPStatus.REQUEST_TIMEOUT, "the file took too long to arrive")
            chunk = self.rfile.read1(min(length - len(body), 1 << 20))
            if not chunk:
                raise ConnectionError
            body += chunk
        return bytes(body)

    def _length(self) -> int | None:
        text = self.headers.get("Content-Length", "")
        return int(text) if re.fullmatch(r"[0-9]{1,15}", text) else None

    def _discard_body(self) -> None:
        """Read what the browser still sends, or it reports a lost connection, not our answer."""
        left = min(self._length() or 0, 4 * MAX_BODY)
        while left > 0:
            chunk = self.rfile.read(min(left, 1 << 20))
            if not chunk:
                break
            left -= len(chunk)

    def log_message(self, format: str, *args: Any) -> None:
        """Quiet: the terminal only shows problems."""


def _error(message: object) -> Reply:
    """A sentence in JSON: a capital letter first and a full stop at the end."""
    text = str(message)
    return _json({"error": f"{text[:1].upper()}{text[1:].rstrip('.')}."})


def serve(port: int = DEFAULT_PORT, open_browser: bool = True) -> None:
    """Run the web app until Ctrl+C."""
    try:
        server = Server(port)
    except OverflowError as problem:
        raise ValueError("the port must be between 0 and 65535") from problem
    except OSError as problem:
        raise OSError(f"cannot use port {port}, choose another one with --port") from problem
    with server:
        print(f"CGLib is open at {server.url}\nPress Ctrl+C to stop.", flush=True)
        if open_browser:
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
