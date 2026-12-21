"""The service: its routes, the order a request is checked in, and its handlers.

A request is checked in this order, and the first failure is the answer (spec §4):
the token, what the caller may do, the ids in the path, the body, a repeated key
(spec §12), `stale_time` (spec §3), then the state the request needs.

The dispatcher holds that order: an endpoint's `parse` checks the ids in the path and
the body, the repeated key is consulted next, and the endpoint's `act` does the work
that follows. So what is remembered of a request (spec §12) follows from where it
fails: the refusals before the key are not remembered, and everything from the key
onwards is.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, unquote

from . import retries
from . import validation as v
from . import versions
from .errors import ApiError, forbidden, not_found, stale_time, token_taken, unauthenticated
from .state import add_at, remove_at, set_at, state_from_reset


def is_public(parts):
    """Whether a path is answered without a token (spec §5)."""
    return parts == ["health"] or (parts and parts[0] == "_test")


class Context:
    """What a handler works with: the request, the caller, and the state."""

    def __init__(self, method, path, path_params, query, raw_body, headers, caller, store):
        self.method = method
        self.store = store
        self.path = f"{method} {path}"
        self.path_params = path_params
        self.query = query
        self.raw_body = raw_body
        self.headers = headers
        self.caller = caller
        self.state = None
        self.day = None
        self.key = None
        self.body_hash = None
        self.registered = False
        self.pieces = None
        self._parsed = None

    def parsed(self):
        """The body as it was sent."""
        if self._parsed is None:
            try:
                text = self.raw_body.decode("utf-8")
            except UnicodeDecodeError:
                raise v.validation_failed("the body is not utf-8")
            try:
                self._parsed = json.loads(text) if text.strip() else None
            except json.JSONDecodeError:
                raise v.validation_failed("the body is not json")
        return self._parsed

    def body(self) -> dict:
        """The request body as an object; anything else is a refusal (spec §4)."""
        return v.want_object(self.parsed(), "body")

    def accept_day(self, day: int) -> int:
        """Take the day from the request and refuse one that is stale (spec §3)."""
        self.day = day
        if day < self.state["day"]:
            raise stale_time(f"the last accepted day is {self.state['day']}")
        return day

    def set(self, path, value):
        """Change the state, and record the piece for the log (spec §2).

        The live state and the fold use the same helpers, so a handler and its record
        cannot disagree about what a path means.
        """
        set_at(self.state, path, value)
        self.pieces.append({"set": list(path), "value": value})

    def add(self, path, value):
        """Add to a list in the state, and record the piece for the log."""
        add_at(self.state, path, value)
        self.pieces.append({"add": list(path), "value": value})

    def remove(self, path):
        """Remove from the state, and record the piece for the log."""
        remove_at(self.state, path)
        self.pieces.append({"remove": list(path)})

    def key_the(self):
        """The repeated-key check (spec §12).

        The first answer under a key is remembered and replayed; the same key with
        another body or another path is a refusal; a key nobody has used is registered
        for the answer this request is about to give.
        """
        key = retries.key_of(self.headers)
        self.key = key
        self.body_hash = retries.fingerprint(self.parsed())
        entry = retries.lookup(self.state, self.caller["caller_id"], key)
        if entry is None:
            self.registered = True
            return None
        if entry["path"] != self.path or entry["body"] != self.body_hash:
            raise retries.reuse()
        return entry["status"], entry["response"]

    def remember(self, status, payload) -> None:
        """What the caller remembers under this request's key, if it has one."""
        if self.registered and self.key is not None:
            self.set(("keys", self.caller["caller_id"], self.key),
                     retries.entry(self.path, self.body_hash, status, payload))


class Route:
    """One endpoint: the method, the path, the callers allowed, and what it does.

    `parse` checks the ids in the path and the body; `act` does the work that follows
    the repeated-key check. `keyed` says whether the endpoint is one of the seven of
    spec §12, which require an `Idempotency-Key`.
    """

    def __init__(self, method, path, roles, keyed, mutates, parse, act):
        self.method = method
        self.segments = [part for part in path.split("/") if part]
        self.roles = roles
        self.keyed = keyed
        self.mutates = mutates
        self.parse = parse
        self.act = act

    def match(self, method, parts):
        """The path parameters of this route for `parts`, or None when it does not fit."""
        if method != self.method or len(parts) != len(self.segments):
            return None
        params = {}
        for pattern, part in zip(self.segments, parts):
            if pattern.startswith("{") and pattern.endswith("}"):
                params[pattern[1:-1]] = part
            elif pattern != part:
                return None
        return params


class App:
    """The Exposure service."""

    def __init__(self, store):
        self.store = store
        self.routes = [
            Route("GET", "/health", None, False, False, parse_health, act_health),
            Route("POST", "/_test/reset", None, False, True, parse_reset, act_reset),
            Route("GET", "/deployments/{deployment_id}", ("team", "ops"), False, False,
                  parse_deployment, act_deployment),
            Route("POST", "/tokens", ("ops",), True, True, parse_token, act_token),
            Route("POST", "/deployments/{deployment_id}/scans", ("scanner",), True, True,
                  parse_scan, act_scan),
            Route("POST", "/deployments/{deployment_id}/changes", ("ops",), True, True,
                  parse_change, act_change),
            Route("POST", "/releases", ("feed",), True, True, parse_release, act_release),
            Route("POST", "/advisories", ("feed",), True, True, parse_advisory, act_advisory),
            Route("POST", "/advisories/{advisory_id}/exploited", ("feed",), True, True,
                  parse_exploited, act_exploited),
            Route("GET", "/advisories/{advisory_id}", ("ops",), False, False,
                  parse_advisory_read, act_advisory_read),
        ]

    def handle(self, method, target, headers, raw_body):
        """Answer one request: the status and the body, or an ApiError to refuse it."""
        path, _, query_text = target.partition("?")
        query = parse_qs(query_text, keep_blank_values=True)
        parts = [unquote(part) for part in path.split("/") if part]

        # The token comes before everything else (spec §4): a request without one is
        # refused whatever it asks for. Only `/health` and the `/_test/` endpoints are
        # answered without a token.
        caller = None
        if not is_public(parts):
            caller = self.caller_of(headers)

        route = None
        params = {}
        for candidate in self.routes:
            found = candidate.match(method, parts)
            if found is not None:
                route, params = candidate, found
                break
        if route is None:
            raise not_found("there is no such endpoint")
        if route.roles is not None and caller["role"] not in route.roles:
            raise forbidden(f"a {caller['role']} may not do that")

        context = Context(method, path, params, query, raw_body, headers, caller, self.store)
        if not route.mutates:
            with self.store.reading() as state:
                context.state = state
                return route.act(context, route.parse(context))

        with self.store.transaction() as (state, pieces):
            context.state = state
            context.pieces = pieces
            status, payload = self.answer(route, context)
            context.remember(status, payload)
            if status in (200, 201) and context.day is not None and context.day > state["day"]:
                context.set(("day",), context.day)
            return status, payload

    def answer(self, route, context):
        """The answer of a request that changes the state, in the order of §4.

        The ids in the path and the body are checked first, then the repeated key, then
        the day, then the state the request needs. A refusal is an answer like any
        other, so that the state it changed (the key it registered) is kept.
        """
        try:
            parsed = route.parse(context)
            if route.keyed:
                replay = context.key_the()
                if replay is not None:
                    return replay
            return route.act(context, parsed)
        except ApiError as error:
            return error.status, {"error": {"code": error.code, "message": error.message}}

    def caller_of(self, headers):
        """The caller behind the bearer token (spec §5)."""
        header = headers.get("Authorization") or ""
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise unauthenticated("a bearer token is required")
        token = token.strip()
        with self.store.lock:
            caller_id = self.store.state["tokens"].get(token)
            if caller_id is None:
                raise unauthenticated("that token is not known")
            caller = self.store.state["callers"][caller_id]
            return {"caller_id": caller_id, "role": caller["role"], "team_id": caller["team_id"]}


# --- health --------------------------------------------------------------------------------

def parse_health(context):
    """The service is ready (spec §4)."""
    return None


def act_health(context, parsed):
    return 200, {"status": "ok"}


# --- the reset ----------------------------------------------------------------------------

def parse_reset(context):
    """The state a reset body describes (spec §4)."""
    return state_from_reset(context.body())


def act_reset(context, state):
    """The state is replaced, and the log starts again (spec §2)."""
    context.state.clear()
    context.state.update(state)
    context.store.start_new_log(context.state)
    return 204, None


# --- deployments --------------------------------------------------------------------------

def parse_deployment(context):
    """The deployment a path names, if the caller may read it (spec §8)."""
    deployment_id = context.path_params["deployment_id"]
    deployment = context.state["deployments"].get(deployment_id)
    if deployment is None:
        raise not_found("there is no such deployment")
    if context.caller["role"] == "team" and deployment["team_id"] != context.caller["team_id"]:
        raise not_found("there is no such deployment")
    return {"deployment_id": deployment_id}


def act_deployment(context, parsed):
    return 200, {"deployment": view_of_deployment(context.state["deployments"][parsed["deployment_id"]])}


# --- tokens -------------------------------------------------------------------------------

def parse_token(context):
    """The caller a body gives a new token to (spec §5)."""
    body = context.body()
    targets = [name for name in ("role", "feed", "scanner", "team_id") if name in body]
    if len(targets) != 1:
        raise v.validation_failed("name exactly one of role, feed, scanner or team_id")
    target = targets[0]
    if target == "role":
        v.only_fields(body, {"role", "token", "day"})
        v.need_fields(body, {"role", "token", "day"})
        return {"caller_id": v.want_role(body["role"]), "team_id": None,
                "token": v.want_token(body["token"]), "day": v.want_day(body["day"])}
    if target in ("feed", "scanner"):
        v.only_fields(body, {target, "token", "day"})
        v.need_fields(body, {target, "day"})
        return {"caller_id": target, "team_id": None, "token": token_of(body, target),
                "day": v.want_day(body["day"])}
    v.only_fields(body, {"team_id", "token", "day"})
    v.need_fields(body, {"team_id", "token", "day"})
    team_id = v.want_id(body["team_id"], "team_id")
    return {"caller_id": f"team:{team_id}", "team_id": team_id,
            "token": v.want_token(body["token"]), "day": v.want_day(body["day"])}


def act_token(context, parsed):
    """The old token stops working and the new one acts as that caller (spec §5)."""
    context.accept_day(parsed["day"])
    if parsed["team_id"] is not None and parsed["team_id"] not in context.state["teams"]:
        raise not_found("there is no such team")
    if parsed["token"] in context.state["used_tokens"]:
        raise token_taken("that token has been held before")
    caller = context.state["callers"][parsed["caller_id"]]
    context.remove(("tokens", caller["token"]))
    context.set(("callers", parsed["caller_id"], "token"), parsed["token"])
    context.set(("tokens", parsed["token"]), parsed["caller_id"])
    context.add(("used_tokens",), parsed["token"])
    if parsed["team_id"] is not None:
        context.set(("teams", parsed["team_id"], "token"), parsed["token"])
        return 200, {"token": {"team_id": parsed["team_id"], "day": parsed["day"]}}
    return 200, {"token": {"role": parsed["caller_id"], "day": parsed["day"]}}


def token_of(body, target):
    """The token a body carries: the `token` field, or the target field when it holds it.

    The spec names `role`, `feed`, `scanner` and `team_id` as the ways a body says who
    the token is for; the token itself is named `token`, except when the target field
    holds it (`{"feed": "the-token"}`).
    """
    named = body.get(target)
    if "token" not in body:
        return v.want_token(named)
    token = v.want_token(body["token"])
    if isinstance(named, str) and named and named != token:
        raise v.validation_failed("the body names two tokens")
    return token


# --- scans and changes --------------------------------------------------------------------

def parse_scan(context):
    """What the scanner reports the deployment runs (spec §8)."""
    deployment_id = context.path_params["deployment_id"]
    if deployment_id not in context.state["deployments"]:
        raise not_found("there is no such deployment")
    body = context.body()
    v.only_fields(body, {"day", "packages"})
    v.need_fields(body, {"day", "packages"})
    running = []
    seen = set()
    for entry in v.want_list(body["packages"], "packages"):
        entry = v.want_object(entry, "package")
        v.only_fields(entry, {"package", "version"}, "package")
        v.need_fields(entry, {"package", "version"}, "package")
        package = v.want_package(entry["package"], "package")
        version = versions.want_version(entry["version"], "version")
        if package in seen:
            raise v.validation_failed("a package is listed twice")
        seen.add(package)
        running.append({"package": package, "version": version})
    return {"deployment_id": deployment_id, "day": v.want_day(body["day"]), "packages": running}


def act_scan(context, scan):
    """The deployment runs what the scanner reported, and nothing else (spec §8)."""
    context.accept_day(scan["day"])
    released = context.state["releases"]
    for entry in scan["packages"]:
        if entry["version"] not in released.get(entry["package"], {}):
            raise ApiError(409, "unknown_release", "that version has not been released")
    context.set(("deployments", scan["deployment_id"], "packages"), scan["packages"])
    context.set(("deployments", scan["deployment_id"], "last_scan_day"), scan["day"])
    return 200, {"deployment": view_of_deployment(context.state["deployments"][scan["deployment_id"]])}


def parse_change(context):
    """The change a body asks for (spec §8)."""
    deployment_id = context.path_params["deployment_id"]
    if deployment_id not in context.state["deployments"]:
        raise not_found("there is no such deployment")
    body = context.body()
    v.only_fields(body, {"day", "criticality", "windows"})
    v.need_fields(body, {"day"})
    if "criticality" not in body and "windows" not in body:
        raise v.validation_failed("a change carries at least one of criticality and windows")
    change = {"deployment_id": deployment_id, "day": v.want_day(body["day"])}
    if "criticality" in body:
        change["criticality"] = v.want_criticality(body["criticality"])
    if "windows" in body:
        change["windows"] = v.want_windows(body["windows"])
    return change


def act_change(context, change):
    """The deployment has the new values from the change's day on (spec §8).

    The day a change carries is the day it is accepted on, and the day never goes
    backwards, so the new values are in force from that day on — which is the day the
    service is on. A change does not move what the deployment runs.
    """
    context.accept_day(change["day"])
    deployment_id = change["deployment_id"]
    if "criticality" in change:
        context.set(("deployments", deployment_id, "criticality"), change["criticality"])
    if "windows" in change:
        context.set(("deployments", deployment_id, "windows"), change["windows"])
    return 200, {"deployment": view_of_deployment(
        context.state["deployments"][deployment_id])}


# --- releases -----------------------------------------------------------------------------

def parse_release(context):
    """The release a body asks for (spec §6)."""
    body = context.body()
    v.only_fields(body, {"package", "version", "day"})
    v.need_fields(body, {"package", "version", "day"})
    return {"package": v.want_package(body["package"]),
            "version": versions.want_version(body["version"]),
            "day": v.want_day(body["day"])}


def act_release(context, release):
    """The release is made, unless that version is already out (spec §6)."""
    context.accept_day(release["day"])
    released = context.state["releases"].get(release["package"], {})
    if release["version"] in released:
        raise ApiError(409, "already_released", "that version is already released")
    context.set(("releases", release["package"], release["version"]), release["day"])
    return 201, {"release": {"package": release["package"], "version": release["version"],
                             "day": release["day"]}}


# --- advisories ---------------------------------------------------------------------------

def parse_advisory(context):
    """The advisory a body publishes (spec §7)."""
    body = context.body()
    v.only_fields(body, {"advisory_id", "package", "ranges", "severity", "likelihood", "day"})
    v.need_fields(body, {"advisory_id", "package", "ranges", "severity", "likelihood", "day"})
    ranges = v.want_list(body["ranges"], "ranges")
    if len(ranges) < 1 or len(ranges) > 10:
        raise v.validation_failed("ranges must hold 1 to 10 ranges")
    return {"advisory_id": v.want_id(body["advisory_id"], "advisory_id"),
            "package": v.want_package(body["package"]),
            "ranges": [versions.want_range(entry, "range") for entry in ranges],
            "severity": v.want_int(body["severity"], "severity", 0, 100),
            "likelihood": v.want_int(body["likelihood"], "likelihood", 0, 1000),
            "day": v.want_day(body["day"])}


def act_advisory(context, advisory):
    """The advisory is published, unless that id is known (spec §7)."""
    context.accept_day(advisory["day"])
    if advisory["advisory_id"] in context.state["advisories"]:
        raise ApiError(409, "already_exists", "that advisory id is known")
    record = {"advisory_id": advisory["advisory_id"], "package": advisory["package"],
              "ranges": advisory["ranges"], "severity": advisory["severity"],
              "likelihood": advisory["likelihood"], "published_day": advisory["day"],
              "exploited_day": None}
    context.set(("advisories", advisory["advisory_id"]), record)
    return 201, {"advisory": view_of_advisory(record)}


def parse_exploited(context):
    """The advisory a path names, and the day a body carries (spec §7)."""
    advisory_id = context.path_params["advisory_id"]
    if advisory_id not in context.state["advisories"]:
        raise not_found("there is no such advisory")
    body = context.body()
    v.only_fields(body, {"day"})
    v.need_fields(body, {"day"})
    return {"advisory_id": advisory_id, "day": v.want_day(body["day"])}


def act_exploited(context, parsed):
    """The advisory is flagged, unless it is flagged already (spec §7)."""
    context.accept_day(parsed["day"])
    advisory = context.state["advisories"][parsed["advisory_id"]]
    if advisory["exploited_day"] is not None:
        raise ApiError(409, "already_exploited", "that advisory is already flagged")
    context.set(("advisories", parsed["advisory_id"], "exploited_day"), parsed["day"])
    return 200, {"advisory": view_of_advisory(advisory)}


def parse_advisory_read(context):
    """The advisory a path names (spec §7)."""
    advisory_id = context.path_params["advisory_id"]
    if advisory_id not in context.state["advisories"]:
        raise not_found("there is no such advisory")
    return {"advisory_id": advisory_id}


def act_advisory_read(context, parsed):
    return 200, {"advisory": view_of_advisory(context.state["advisories"][parsed["advisory_id"]])}


# --- views --------------------------------------------------------------------------------

def view_of_deployment(deployment):
    """A deployment as it is reported (spec §8)."""
    packages = sorted(deployment["packages"], key=lambda entry: entry["package"])
    return {"deployment_id": deployment["deployment_id"], "team_id": deployment["team_id"],
            "criticality": deployment["criticality"], "windows": list(deployment["windows"]),
            "packages": [{"package": entry["package"], "version": entry["version"]}
                         for entry in packages],
            "last_scan_day": deployment["last_scan_day"]}


def view_of_advisory(advisory):
    """An advisory as it is reported (spec §7)."""
    return {"advisory_id": advisory["advisory_id"], "package": advisory["package"],
            "ranges": [{"introduced": entry["introduced"], "fixed": entry["fixed"]}
                       for entry in advisory["ranges"]],
            "severity": advisory["severity"], "likelihood": advisory["likelihood"],
            "published_day": advisory["published_day"],
            "exploited_day": advisory["exploited_day"]}
