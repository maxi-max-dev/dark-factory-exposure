"""The HTTP server (spec §2).

Threaded, so that requests in flight are answered at the same time, and built on the
standard library alone, so that the image needs nothing installed and starts at once.
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .app import App
from .errors import ApiError
from .state import Store

MAX_BODY = 32 * 1024 * 1024
LISTEN_BACKLOG = 256


class Server(ThreadingHTTPServer):
    """The server: one thread per request, and a backlog deep enough for them.

    The backlog has to be set before the socket is created: the server starts
    listening in its constructor, and a backlog set afterwards is ignored, which
    leaves the accept queue at its default depth of five. Fifty requests arriving at
    once then overflow it, and the connections wait for the kernel to retry them.
    """

    request_queue_size = LISTEN_BACKLOG
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    """One request: the app answers it, or the error envelope carries the refusal."""

    protocol_version = "HTTP/1.1"
    server_version = "exposure"
    sys_version = ""
    timeout = 30
    disable_nagle_algorithm = True

    def do_GET(self):
        self.answer("GET")

    def do_POST(self):
        self.answer("POST")

    def do_PUT(self):
        self.answer("PUT")

    def do_PATCH(self):
        self.answer("PATCH")

    def do_DELETE(self):
        self.answer("DELETE")

    def do_HEAD(self):
        self.answer("HEAD")

    def do_OPTIONS(self):
        self.answer("OPTIONS")

    def answer(self, method):
        try:
            raw = self.read_body()
            status, payload = self.server.app.handle(method, self.path, self.headers, raw)
        except ApiError as error:
            status = error.status
            payload = {"error": {"code": error.code, "message": error.message}}
        except Exception as error:  # pylint: disable=broad-except
            self.log_error("the service failed: %r", error)
            status = 500
            payload = {"error": {"code": "internal_error", "message": "the service failed"}}
        self.respond(status, payload, head_only=(method == "HEAD"))

    def read_body(self):
        """The body of the request, whatever way it was sent."""
        length = self.headers.get("Content-Length")
        if length is not None:
            try:
                size = int(length)
            except ValueError:
                return b""
            if size <= 0:
                return b""
            return self.rfile.read(size)
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            return self.read_chunked()
        return b""

    def read_chunked(self):
        body = bytearray()
        while len(body) < MAX_BODY:
            line = self.rfile.readline(65536).strip()
            if not line:
                break
            try:
                size = int(line.split(b";")[0], 16)
            except ValueError:
                break
            if size == 0:
                self.rfile.readline(65536)
                break
            body += self.rfile.read(size)
            self.rfile.readline(65536)
        return bytes(body)

    def respond(self, status, payload, head_only=False):
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body and not head_only:
            self.wfile.write(body)

    def log_message(self, format, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), format % args))

    def send_error(self, code, message=None, explain=None):
        """A request the server could not read: answer it in the error envelope (spec §4)."""
        if code == 501:
            code, message = 404, "there is no such endpoint"
        else:
            message = message or "the request could not be read"
        self.respond(code, {"error": {"code": "validation_failed", "message": message}},
                     head_only=(getattr(self, "command", "") == "HEAD"))


def serve(port: int, log_path: str) -> None:
    """Fold the log into the state, then answer on `port` until the service is stopped.

    The fold happens before the socket is bound, so the first answer the service gives
    is from the state the log holds and never from a half-folded one.
    """
    store = Store(log_path)
    store.load()
    httpd = Server(("0.0.0.0", port), Handler)
    httpd.app = App(store)
    sys.stderr.write(f"exposure is answering on port {port}\n")
    sys.stderr.flush()
    httpd.serve_forever()
