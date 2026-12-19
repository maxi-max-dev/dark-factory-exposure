"""The service: its routes, the order a request is checked in, and its handlers.

A request is checked in this order, and the first failure is the answer (spec §4):
the token, what the caller may do, the ids in the path, the body, a repeated key
(spec §12), `stale_time` (spec §3), then the state the request needs.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, unquote

from . import validation as v
from .errors import forbidden, not_found, stale_time, token_taken, unauthenticated
from .state import state_from_reset


def is_public(parts):
    """Whether a path is answered without a token (spec §5)."""
    return parts == ["health"] or (parts and parts[0] == "_test")


class Context:
    """What a handler works with: the request, the caller, and the state."""

    def __init__(self, method, path_params, query, raw_body, headers, caller):
        self.method = method
        self.path_params = path_params
        self.query = query
        self.raw_body = raw_body
        self.headers = headers
        self.caller = caller
        self.state = None
        self.day = None
        self._parsed = None

    def body(self) -> dict:
        """The request body as an object; anything else is a refusal (spec §4)."""
        if self._parsed is None:
            try:
                text = self.raw_body.decode("utf-8")
            except UnicodeDecodeError:
                raise v.validation_failed("the body is not utf-8")
            try:
                self._parsed = json.loads(text) if text.strip() else None
            except json.JSONDecodeError:
                raise v.validation_failed("the body is not json")
        return v.want_object(self._parsed, "body")

    def accept_day(self, day: int) -> int:
        """Take the day from the request and refuse one that is stale (spec §3)."""
        self.day = day
        if day < self.state["day"]:
            raise stale_time(f"the last accepted day is {self.state['day']}")
        return day


class Route:
    """One endpoint: the method, the path, the callers allowed and what it changes."""

    def __init__(self, method, path, roles, mutates, handler):
        self.method = method
        self.segments = [part for part in path.split("/") if part]
        self.roles = roles
        self.mutates = mutates
        self.handler = handler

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
            Route("GET", "/health", None, False, health),
            Route("POST", "/_test/reset", None, True, reset),
            Route("GET", "/deployments/{deployment_id}", ("team", "ops"), False, get_deployment),
            Route("POST", "/tokens", ("ops",), True, post_token),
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

        context = Context(method, params, query, raw_body, headers, caller)
        if route.mutates:
            with self.store.transaction() as state:
                context.state = state
                status, payload = route.handler(context)
                if status in (200, 201) and context.day is not None:
                    state["day"] = max(state["day"], context.day)
                return status, payload
        with self.store.reading() as state:
            context.state = state
            return route.handler(context)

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


# --- handlers -----------------------------------------------------------------------------

def health(context):
    """The service is ready (spec §4)."""
    return 200, {"status": "ok"}


def reset(context):
    """Replace all state with the body given (spec §4)."""
    state = state_from_reset(context.body())
    context.state.clear()
    context.state.update(state)
    return 204, None


def get_deployment(context):
    """The deployment as it is now (spec §8)."""
    deployment_id = context.path_params["deployment_id"]
    deployment = context.state["deployments"].get(deployment_id)
    if deployment is None:
        raise not_found("there is no such deployment")
    if context.caller["role"] == "team" and deployment["team_id"] != context.caller["team_id"]:
        raise not_found("there is no such deployment")
    return 200, {"deployment": view_of(deployment)}


def post_token(context):
    """Give a caller a new token (spec §5)."""
    body = context.body()
    targets = [name for name in ("role", "feed", "scanner", "team_id") if name in body]
    if len(targets) != 1:
        raise v.validation_failed("name exactly one of role, feed, scanner or team_id")
    target = targets[0]
    if target == "role":
        v.only_fields(body, {"role", "token", "day"})
        v.need_fields(body, {"role", "token", "day"})
        role = v.want_role(body["role"])
        token = v.want_token(body["token"])
        caller_id = role
        team_id = None
    elif target in ("feed", "scanner"):
        v.only_fields(body, {target, "token", "day"})
        v.need_fields(body, {target, "day"})
        token = token_of(body, target)
        caller_id = target
        team_id = None
    else:
        v.only_fields(body, {"team_id", "token", "day"})
        v.need_fields(body, {"team_id", "token", "day"})
        team_id = v.want_id(body["team_id"], "team_id")
        token = v.want_token(body["token"])
        caller_id = f"team:{team_id}"
    day = context.accept_day(v.want_day(body["day"]))

    if target == "team_id" and team_id not in context.state["teams"]:
        raise not_found("there is no such team")
    if token in context.state["used_tokens"]:
        raise token_taken("that token has been held before")

    caller = context.state["callers"][caller_id]
    context.state["tokens"].pop(caller["token"], None)
    caller["token"] = token
    context.state["tokens"][token] = caller_id
    context.state["used_tokens"].append(token)
    if team_id is not None:
        context.state["teams"][team_id]["token"] = token
        return 200, {"token": {"team_id": team_id, "day": day}}
    return 200, {"token": {"role": caller_id, "day": day}}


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


def view_of(deployment):
    """A deployment as it is reported (spec §8)."""
    packages = sorted(deployment["packages"], key=lambda entry: entry["package"])
    return {"deployment_id": deployment["deployment_id"], "team_id": deployment["team_id"],
            "criticality": deployment["criticality"], "windows": list(deployment["windows"]),
            "packages": [{"package": entry["package"], "version": entry["version"]}
                         for entry in packages],
            "last_scan_day": deployment["last_scan_day"]}
