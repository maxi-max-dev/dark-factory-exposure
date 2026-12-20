"""The state of the service, and the log that makes it durable (spec §2).

The log is the durable record: every accepted change appends a record, and the record is
flushed and fsynced before the answer goes out. The state is its fold: on start, the log
is folded back into the state, so that every answer the service has sent stays true after
a restart of the container — including one that gives the process no chance to shut down.

A record carries the *piece* of the state that changed, not the operation that changed it.
A fold of pieces is exact whatever the endpoints do afterwards; a fold of operations would
replay today's logic over yesterday's records, so the fold's meaning would depend on when
it was run, and a handler whose semantics changed would silently change the meaning of
every record it ever wrote.

An append needs neither the rename nor the directory fsync that a whole-state rewrite
needs, so a change costs its own size and one fsync — what it costs, not what the state
costs.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import threading

from . import validation as v


def empty_state() -> dict:
    """The state of a service that has never been reset."""
    return {"day": 0, "teams": {}, "deployments": {}, "callers": {},
            "tokens": {}, "used_tokens": [], "releases": {}, "advisories": {}, "keys": {}}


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


# --- the pieces of the state ----------------------------------------------------------------

def set_at(state: dict, path, value) -> None:
    """Set `value` at `path`, creating the parts that are missing."""
    node = state
    for key in path[:-1]:
        child = node.get(key)
        if not isinstance(child, dict):
            child = {}
            node[key] = child
        node = child
    node[path[-1]] = value


def add_at(state: dict, path, value) -> None:
    """Add `value` to the list at `path`, making the list if it is missing."""
    node = state
    for key in path[:-1]:
        child = node.get(key)
        if not isinstance(child, dict):
            child = {}
            node[key] = child
        node = child
    last = path[-1]
    items = node.get(last)
    if not isinstance(items, list):
        items = []
        node[last] = items
    items.append(value)


def remove_at(state: dict, path) -> None:
    """Remove what is at `path`; nothing there is nothing to do."""
    node = state
    for key in path[:-1]:
        node = node.get(key)
        if not isinstance(node, dict):
            return
    node.pop(path[-1], None)


def apply_record(state: dict, record: dict) -> None:
    """Apply one record to the state."""
    if "reset" in record:
        state.clear()
        state.update(copy.deepcopy(record["reset"]))
    elif "set" in record:
        set_at(state, record["set"], record["value"])
    elif "add" in record:
        add_at(state, record["add"], record["value"])
    elif "remove" in record:
        remove_at(state, record["remove"])


def fold(records) -> dict:
    """The state the records hold."""
    state = empty_state()
    for record in records:
        apply_record(state, record)
    return state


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


class Store:
    """The state in memory, and the log that makes it durable."""

    def __init__(self, log_path: str):
        self.log_path = log_path
        self.lock = threading.RLock()
        self.state = empty_state()

    def load(self) -> None:
        """Fold the log back into the state."""
        self.state = fold(self.read_records())

    def read_records(self) -> list:
        """The records of the log, oldest first.

        A record that was never finished — the process was killed in the middle of
        writing it — is dropped, and the log is cut back to the last whole record, so
        that the next append lands on a whole log.
        """
        try:
            with open(self.log_path, "rb") as handle:
                data = handle.read()
        except FileNotFoundError:
            return []
        records = []
        start = 0
        end = 0
        while True:
            newline = data.find(b"\n", start)
            if newline < 0:
                break
            line = data[start:newline]
            start = newline + 1
            end = start
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                break
        if end != len(data):
            self.truncate(end)
        return records

    def truncate(self, size: int) -> None:
        """Drop the tail of the log that was never finished."""
        handle = os.open(self.log_path, os.O_WRONLY)
        try:
            os.ftruncate(handle, size)
            os.fsync(handle)
        finally:
            os.close(handle)

    def append(self, records) -> None:
        """Append records to the log and flush them to disk."""
        if not records:
            return
        data = b"".join(json.dumps(record, separators=(",", ":")).encode("utf-8") + b"\n"
                        for record in records)
        handle = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            os.write(handle, data)
            os.fsync(handle)
        finally:
            os.close(handle)

    def start_new_log(self, state: dict) -> None:
        """Start a new log: the state as it stands is its first record."""
        data = json.dumps({"reset": state}, separators=(",", ":")).encode("utf-8") + b"\n"
        write_atomic(self.log_path, data)

    @contextlib.contextmanager
    def transaction(self):
        """A change: the records are written to the log before the answer goes out.

        The state and the log hold the same thing: the records of the change are appended
        to the log, and the log folded back is the state. A change that fails leaves the
        state as the log has it.
        """
        with self.lock:
            pieces = []
            try:
                yield self.state, pieces
            except BaseException:
                self.state = fold(self.read_records())
                raise
            self.append(pieces)

    @contextlib.contextmanager
    def reading(self):
        """Yield the state for a read: it never changes."""
        with self.lock:
            yield self.state
