"""Shared helpers for the reviewer's acceptance probes — Exposure, stage 1.

Every probe in this folder was written from the requirement text alone
(`notes/stage-1/checklist.md` and `challenges/exposure/spec/stage-1.md`), before any
service implementation existed. Nothing here imports or inspects the service: a probe
only sends HTTP requests and reads the answers back.

Nothing to install: the standard library only.

Run the probes with `run_probes.py` in this folder.
"""
from __future__ import annotations

import http.client
import json
import time
import urllib.parse
import uuid

REQUEST_TIMEOUT = 1.0     # spec §2: a request is answered within 1 s
RESET_TIMEOUT = 10.0     # spec §2: POST /_test/reset and POST /_test/import get 10 s

# The fleet every probe starts from. It is written from the reset body in §4, not taken
# from any test file: two teams, two deployments, one of them on every day of the week.
FLEET = {
    "teams": [
        {"team_id": "t1", "token": "team-token-t1"},
        {"team_id": "t2", "token": "team-token-t2"},
    ],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 5,
         "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": "feed-token",
    "scanner_token": "scanner-token",
    "ops_token": "ops-token",
}


def new_key() -> str:
    """A fresh idempotency key (spec §12: 1 to 200 characters)."""
    return uuid.uuid4().hex


class Response:
    """One HTTP answer: the status, the raw text and, when it is JSON, the document."""

    def __init__(self, status: int, headers: dict, text: str):
        self.status = status
        self.headers = headers
        self.text = text

    @property
    def json(self):
        """The body parsed as JSON, or None when the body is not a JSON document."""
        try:
            return json.loads(self.text)
        except (ValueError, TypeError):
            return None

    @property
    def body(self):
        """The body parsed as JSON, or None."""
        return self.json

    def error_code(self):
        """The `code` of the error envelope, or None when the body is not an error."""
        doc = self.json
        if isinstance(doc, dict) and isinstance(doc.get("error"), dict):
            return doc["error"].get("code")
        return None

    def __repr__(self) -> str:
        return f"<Response {self.status} {self.text[:200]!r}>"


class Client:
    """One caller: a base URL and the token it presents, if any."""

    def __init__(self, base: str, token: str | None = None, timeout: float = REQUEST_TIMEOUT):
        parsed = urllib.parse.urlsplit(base)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 80
        self.token = token
        self.timeout = timeout

    def request(self, method: str, path: str, body=None, key: str | None = None,
                raw: bytes | None = None, timeout: float | None = None,
                headers: dict | None = None) -> Response:
        """Send one request. `body` is JSON-encoded, `raw` is sent as-is."""
        sent = {}
        if body is not None:
            sent["Content-Type"] = "application/json"
        if key is not None:
            sent["Idempotency-Key"] = key
        if self.token is not None:
            sent["Authorization"] = f"Bearer {self.token}"
        if headers:
            sent.update(headers)

        payload = raw
        if payload is None and body is not None:
            payload = json.dumps(body).encode("utf-8")

        conn = http.client.HTTPConnection(self.host, self.port,
                                          timeout=timeout or self.timeout)
        try:
            conn.request(method, path, body=payload, headers=sent)
            answer = conn.getresponse()
            text = answer.read().decode("utf-8", "replace")
            return Response(answer.status, dict(answer.getheaders()), text)
        finally:
            conn.close()

    def get(self, path: str, **kw) -> Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, body=None, **kw) -> Response:
        return self.request("POST", path, body=body, **kw)

    def post_raw(self, path: str, raw: bytes, **kw) -> Response:
        return self.request("POST", path, raw=raw, **kw)


class Case:
    """One probe: the checklist line it covers, the work item that brings it alive."""

    def __init__(self, line: str, title: str, fn, wi: str, kind: str):
        self.line = line
        self.title = title
        self.fn = fn
        self.wi = wi
        self.kind = kind          # "MUST" fails the run; "INFERRED" is an observation


CASES: list[Case] = []


def case(line: str, title: str, wi: str = "wi1", kind: str = "MUST"):
    """Register a probe. `line` names the checklist line(s) it covers."""
    def deco(fn):
        CASES.append(Case(line, title, fn, wi, kind))
        return fn
    return deco


class Context:
    """What a probe is handed: clients for the four callers and a reset."""

    def __init__(self, base: str):
        self.base = base
        self.ops = Client(base, FLEET["ops_token"])
        self.feed = Client(base, FLEET["feed_token"])
        self.scanner = Client(base, FLEET["scanner_token"])
        self.teams = {t["team_id"]: Client(base, t["token"]) for t in FLEET["teams"]}
        self.notes: list[str] = []

    def team(self, team_id: str) -> Client:
        return self.teams[team_id]

    def reset(self, body=None, timeout: float = RESET_TIMEOUT) -> Response:
        """Replace all state with `body` (the standard fleet by default)."""
        return self.ops.request("POST", "/_test/reset", body=body if body is not None else FLEET,
                                timeout=timeout)

    def check(self, ok, detail: str):
        """Assert. The first failure ends the probe with `detail` as the reason."""
        if not ok:
            raise AssertionError(detail)

    def note(self, text: str):
        """An observation that is not a pass or a fail."""
        self.notes.append(text)

    def expect(self, resp: Response, status: int, code: str | None = None):
        """Assert the status, and the error code when one is named."""
        if resp.status != status:
            raise AssertionError(
                f"expected HTTP {status}, got {resp.status}: {resp.text[:300]}")
        if code is not None and resp.error_code() != code:
            raise AssertionError(
                f"expected error code {code!r}, got {resp.error_code()!r}: {resp.text[:300]}")

    def expect_envelope(self, resp: Response):
        """Assert the error envelope of §4: {"error": {"code", "message"}}.

        The service may carry more than the document names, so the check is that the
        envelope is there and that `code` and `message` are strings.
        """
        doc = resp.json
        self.check(isinstance(doc, dict), f"the body is not a JSON object: {resp.text[:200]}")
        self.check("error" in doc,
                   f"the body has the keys {sorted(doc)}, not an 'error': {resp.text[:200]}")
        err = doc["error"]
        self.check(isinstance(err, dict), f"'error' is not an object: {resp.text[:200]}")
        for name in ("code", "message"):
            self.check(name in err,
                       f"'error' has the keys {sorted(err)}, not a {name!r}: {resp.text[:200]}")
        self.check(isinstance(err["code"], str) and err["code"] != "",
                   f"'code' is not a non-empty string: {resp.text[:200]}")
        self.check(isinstance(err["message"], str),
                   f"'message' is not a string: {resp.text[:200]}")


def subset(got, want) -> bool:
    """True when `got` carries every field `want` names, with the same value.

    A response may carry more than the spec names; that is not a failure.
    """
    if isinstance(want, dict):
        if not isinstance(got, dict):
            return False
        return all(name in got and subset(got[name], part) for name, part in want.items())
    if isinstance(want, list):
        if not isinstance(got, list) or len(got) != len(want):
            return False
        return all(subset(one, part) for one, part in zip(got, want))
    return got == want


def version(text: str):
    """The comparison key of a version, or None when the text is not a version.

    Spec §3: MAJOR.MINOR.PATCH, three non-negative integers of at most 9 digits each,
    no leading zero, separated by dots, and nothing else.
    """
    parts = text.split(".")
    if len(parts) != 3:
        return None
    numbers = []
    for part in parts:
        if not part.isdigit() or not part.isascii():
            return None
        if len(part) > 9:
            return None
        if len(part) > 1 and part[0] == "0":
            return None
        numbers.append(int(part))
    return tuple(numbers)


def inside_range(v, introduced, fixed) -> bool:
    """Spec §3: v is inside a range when introduced is null or v >= introduced, and
    fixed is null or v < fixed."""
    key = version(v)
    if key is None:
        raise ValueError(f"not a version: {v!r}")
    if introduced is not None:
        low = version(introduced)
        if low is None:
            raise ValueError(f"not a version: {introduced!r}")
        if key < low:
            return False
    if fixed is not None:
        high = version(fixed)
        if high is None:
            raise ValueError(f"not a version: {fixed!r}")
        if key >= high:
            return False
    return True


def fix_by(opened_day: int, severity: int) -> int:
    """Spec §9: the fix-by day of an exposure."""
    if severity >= 90:
        return opened_day + 7
    if severity >= 70:
        return opened_day + 30
    if severity >= 40:
        return opened_day + 90
    return opened_day + 180


def weight(criticality: int, severity: int, exploited_day, day: int, fix: int) -> int:
    """Spec §11: the weight of an open exposure on day `day`."""
    value = criticality * severity
    if exploited_day is not None and exploited_day <= day:
        value *= 10
    if day > fix:
        value *= 5
    return value
