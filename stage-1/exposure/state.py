"""The state of the service, and the store that keeps it across a restart (spec §2).

Every accepted change is written to disk before the answer goes out, so that a restart
of the container -- even one that gives the process no chance to shut down -- leaves
every answer the service has sent true.
"""
from __future__ import annotations

import contextlib
import json
import os
import threading

from . import validation as v


def empty_state() -> dict:
    """The state of a service that has never been reset."""
    return {"day": 0, "teams": {}, "deployments": {}, "callers": {},
            "tokens": {}, "used_tokens": [], "releases": {}, "advisories": {}, "keys": {}}


def write_atomic(path: str, data: bytes) -> None:
    """Write `data` to `path` so that a crash leaves either the old file or the new one."""
    folder = os.path.dirname(path) or "."
    temporary = f"{path}.tmp"
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        os.write(handle, data)
        os.fsync(handle)
    finally:
        os.close(handle)
    os.replace(temporary, path)
    folder_handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(folder_handle)
    finally:
        os.close(folder_handle)


def state_from_reset(body: dict) -> dict:
    """The state a reset body describes (spec §4).

    Every field is checked before anything is built, so an invalid body changes nothing.
    """
    v.only_fields(body, {"teams", "deployments", "feed_token", "scanner_token", "ops_token"})
    v.need_fields(body, {"teams", "deployments", "feed_token", "scanner_token", "ops_token"})

    role_tokens = {"feed": v.want_token(body["feed_token"], "feed_token"),
                   "scanner": v.want_token(body["scanner_token"], "scanner_token"),
                   "ops": v.want_token(body["ops_token"], "ops_token")}
    held = {}
    for role, token in role_tokens.items():
        if token in held:
            raise v.validation_failed("tokens must be unique")
        held[token] = role

    teams = {}
    for entry in v.want_list(body["teams"], "teams"):
        entry = v.want_object(entry, "team")
        v.only_fields(entry, {"team_id", "token"}, "team")
        v.need_fields(entry, {"team_id", "token"}, "team")
        team_id = v.want_id(entry["team_id"], "team_id")
        token = v.want_token(entry["token"], "token")
        if team_id in teams:
            raise v.validation_failed("team ids must be unique")
        if token in held:
            raise v.validation_failed("tokens must be unique")
        teams[team_id] = {"team_id": team_id, "token": token}
        held[token] = f"team {team_id}"

    deployments = {}
    for entry in v.want_list(body["deployments"], "deployments"):
        entry = v.want_object(entry, "deployment")
        v.only_fields(entry, {"deployment_id", "team_id", "criticality", "windows"}, "deployment")
        v.need_fields(entry, {"deployment_id", "team_id", "criticality", "windows"}, "deployment")
        deployment_id = v.want_id(entry["deployment_id"], "deployment_id")
        team_id = v.want_id(entry["team_id"], "team_id")
        criticality = v.want_criticality(entry["criticality"])
        windows = v.want_windows(entry["windows"])
        if deployment_id in deployments:
            raise v.validation_failed("deployment ids must be unique")
        if team_id not in teams:
            raise v.validation_failed("every deployment must name a listed team")
        deployments[deployment_id] = {"deployment_id": deployment_id, "team_id": team_id,
                                      "criticality": criticality, "windows": windows,
                                      "packages": [], "last_scan_day": None}

    callers = {}
    tokens = {}
    for role, token in role_tokens.items():
        callers[role] = {"role": role, "team_id": None, "token": token}
        tokens[token] = role
    for team_id, team in teams.items():
        callers[f"team:{team_id}"] = {"role": "team", "team_id": team_id, "token": team["token"]}
        tokens[team["token"]] = f"team:{team_id}"

    return {"day": 0, "teams": teams, "deployments": deployments, "callers": callers,
            "tokens": tokens, "used_tokens": sorted(held), "releases": {}, "advisories": {},
            "keys": {}}


class Store:
    """The state, in memory and on disk."""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.state = empty_state()
        self._committed = json.dumps(self.state).encode("utf-8")

    def load(self) -> None:
        """Take up the state a previous run of the service left behind."""
        try:
            with open(self.path, "rb") as handle:
                data = handle.read()
        except FileNotFoundError:
            return
        self.state = json.loads(data)
        self._committed = data

    @contextlib.contextmanager
    def transaction(self):
        """Yield the state for a change.

        The change is written to disk before this returns, so the answer that follows it
        is true after a restart. A change that fails leaves the state as it was.
        """
        with self.lock:
            try:
                yield self.state
            except BaseException:
                self.state = json.loads(self._committed)
                raise
            data = json.dumps(self.state, separators=(",", ":")).encode("utf-8")
            write_atomic(self.path, data)
            self._committed = data

    @contextlib.contextmanager
    def reading(self):
        """Yield the state for a read: it never changes."""
        with self.lock:
            yield self.state
