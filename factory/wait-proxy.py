#!/usr/bin/env python3
"""Local pass-through proxy for a seat's model provider that waits out quota limits.

Every request is forwarded unchanged to UPSTREAM. When the provider answers 429
(quota or rate limit) or a transient 5xx/529, the proxy holds the request, waits,
and retries until it succeeds, so the seat sees a slow response instead of an error
and never ends its turn early. For streaming requests the proxy answers 200 at once
and sends SSE ping events while it waits, so no client idle timeout fires; the
upstream stream is relayed once it arrives. Non-streaming successes are relayed
byte for byte. Nothing is logged except status codes and wait times.

Usage: wait-proxy.py [--port 18080] [--upstream https://api.minimaxi.com/anthropic]
"""
import argparse
import http.client
import os
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RETRY_STATUSES = {429, 500, 502, 503, 504, 529}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te",
       "trailers", "transfer-encoding", "upgrade", "host", "content-length"}
WAIT_FIRST = int(os.environ.get("WAIT_PROXY_FIRST", "30"))
WAIT_MAX = int(os.environ.get("WAIT_PROXY_MAX", "120"))
PING_EVERY = int(os.environ.get("WAIT_PROXY_PING", "20"))
PING = b'event: ping\ndata: {"type": "ping"}\n\n'


def log(msg):
    sys.stdout.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    sys.stdout.flush()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    upstream = None  # set in main

    def log_message(self, *a):
        pass

    def _connect(self):
        u = self.upstream
        if u.scheme == "https":
            return http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=900)
        return http.client.HTTPConnection(u.hostname, u.port or 80, timeout=900)

    def _forward(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        streaming = b'"stream":true' in body.replace(b" ", b"")
        path = self.upstream.path.rstrip("/") + self.path
        wait, waited, attempt = WAIT_FIRST, 0, 0
        self._opened = False  # our own 200 SSE headers already sent to keep the client alive
        while True:
            attempt += 1
            conn = self._connect()
            try:
                conn.request(self.command, path, body=body, headers=headers)
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException) as e:
                conn.close()
                log(f"{self.command} {self.path} network error {e!r}; retry in {wait}s")
                self._hold(wait, streaming); waited += wait; wait = min(wait * 2, WAIT_MAX)
                continue
            if resp.status in RETRY_STATUSES:
                resp.read(); conn.close()
                log(f"{self.command} {self.path} -> {resp.status}; holding, retry in {wait}s "
                    f"(attempt {attempt}, waited {waited}s)")
                self._hold(wait, streaming); waited += wait; wait = min(wait * 2, WAIT_MAX)
                continue
            if waited:
                log(f"{self.command} {self.path} -> {resp.status} after waiting {waited}s")
            if not self._opened:
                self._relay(resp)
            elif resp.status == 200:
                self._pump(resp)
                self._chunk(b"")
            else:  # headers already sent: pass the upstream error on as an SSE error event
                err = resp.read().decode("utf-8", "replace").replace("\n", " ")
                self._chunk(("event: error\ndata: %s\n\n" % err).encode())
                self._chunk(b"")
            self.close_connection = True
            conn.close()
            return

    def _hold(self, seconds, streaming):
        if not streaming:
            time.sleep(seconds)
            return
        if not self._opened:
            self.send_response(200, "OK")
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            self._opened = True
        left = seconds
        while left > 0:
            step = min(PING_EVERY, left)
            time.sleep(step)
            left -= step
            self._chunk(PING)

    def _chunk(self, data):
        self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
        self.wfile.flush()

    def _pump(self, resp):
        while True:
            chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
            if not chunk:
                break
            self._chunk(chunk)

    def _relay(self, resp):
        self.send_response(resp.status, resp.reason)
        for k, v in resp.getheaders():
            if k.lower() not in HOP:
                self.send_header(k, v)
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        self._pump(resp)
        self._chunk(b"")

    def do_POST(self):
        self._forward()

    def do_GET(self):
        if self.path == "/_proxy/health":
            b = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        self._forward()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--upstream", default="https://api.minimaxi.com/anthropic")
    a = ap.parse_args()
    Handler.upstream = urllib.parse.urlparse(a.upstream)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    srv.daemon_threads = True
    log(f"wait-proxy on 127.0.0.1:{a.port} -> {a.upstream}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
