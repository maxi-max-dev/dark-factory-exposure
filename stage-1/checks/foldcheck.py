"""The check that settles WI-2b: fold the log and compare it with the live state.

    python3 checks/foldcheck.py

It drives the service in process — the same code the container runs — and then folds the
log it wrote and compares the two, key by key. A change a handler made that the log did
not record shows up here rather than at a restart, where it would be much harder to
attribute.

It covers the three cases where a path-based record goes wrong: a reset and then more
changes, a removal of something that is not there, and a path that names something that
was never in the state.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exposure.app import App  # noqa: E402
from exposure.errors import ApiError  # noqa: E402
from exposure.state import Store, fold  # noqa: E402

FLEET = {
    "teams": [{"team_id": "t1", "token": "team-token-t1"}],
    "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3,
                     "windows": [0, 3]}],
    "feed_token": "feed-token", "scanner_token": "scanner-token", "ops_token": "ops-token",
}

FAILURES = []
CHECKS = 0


def check(name, condition, detail=""):
    """Record one check."""
    global CHECKS
    CHECKS += 1
    if condition:
        print(f"ok   {name}")
    else:
        print(f"FAIL {name}: {detail}")
        FAILURES.append(name)


def call(app, method, path, body=None, token=None, key=None):
    """One request, as the server would make it."""
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    try:
        return app.handle(method, path, headers, raw)
    except ApiError as error:
        return error.status, {"error": {"code": error.code, "message": error.message}}


def service(folder):
    """A service over a log in `folder`."""
    store = Store(os.path.join(folder, "state.log"))
    store.load()
    return store, App(store)


def main():
    with tempfile.TemporaryDirectory() as folder:
        store, app = service(folder)

        # --- a change of every kind the service makes ------------------------------
        check("the reset answers 204",
              call(app, "POST", "/_test/reset", FLEET)[0] == 204)
        check("a release is made",
              call(app, "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 1},
                   token="feed-token", key="k1")[0] == 201)
        check("an advisory is published",
              call(app, "POST", "/advisories",
                   {"advisory_id": "A1", "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
                    "severity": 50, "likelihood": 100, "day": 1},
                   token="feed-token", key="k2")[0] == 201)
        check("the advisory is flagged",
              call(app, "POST", "/advisories/A1/exploited", {"day": 2},
                   token="feed-token", key="k3")[0] == 200)
        check("a team gets a new token",
              call(app, "POST", "/tokens", {"team_id": "t1", "token": "team-token-t1-b", "day": 3},
                   token="ops-token", key="k4")[0] == 200)
        check("a refusal is remembered",
              call(app, "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 4},
                   token="feed-token", key="k5")[0] == 409)
        check("a repeat answers with the first answer",
              call(app, "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 1},
                   token="feed-token", key="k1")[0] == 201)

        # --- the comparison: the fold against the live state -------------------------
        folded = fold(store.read_records())
        check("the fold of the log is the live state",
              folded == store.state,
              f"the fold differs: {json.dumps(folded, sort_keys=True)[:400]} vs "
              f"{json.dumps(store.state, sort_keys=True)[:400]}")
        check("the log holds the releases",
              folded["releases"] == {"libz": {"1.0.0": 1}}, folded.get("releases"))
        check("the log holds the advisories",
              folded["advisories"]["A1"]["exploited_day"] == 2,
              folded.get("advisories"))
        check("the log holds the keyed answers",
              set(folded["keys"]) == {"feed", "ops"} and len(folded["keys"]["feed"]) == 4
              and len(folded["keys"]["ops"]) == 1,
              folded.get("keys"))
        check("the log holds the tokens",
              folded["tokens"].get("team-token-t1-b") == "team:t1"
              and "team-token-t1" not in folded["tokens"], folded.get("tokens"))

        # --- a reset and then more changes -------------------------------------------
        check("a second reset answers 204",
              call(app, "POST", "/_test/reset", FLEET)[0] == 204)
        check("a change after the reset is made",
              call(app, "POST", "/releases", {"package": "libz", "version": "2.0.0", "day": 5},
                   token="feed-token", key="k6")[0] == 201)
        folded = fold(store.read_records())
        check("the fold keeps the change made after the reset",
              folded["releases"] == {"libz": {"2.0.0": 5}}, folded.get("releases"))
        check("the fold drops what the reset replaced",
              "A1" not in folded["advisories"] and "team-token-t1-b" not in folded["tokens"],
              folded.get("advisories"))
        check("the fold of the log is the live state after a reset",
              folded == store.state,
              f"the fold differs: {json.dumps(folded, sort_keys=True)[:300]} vs "
              f"{json.dumps(store.state, sort_keys=True)[:300]}")

    # --- the two cases that are properties of the fold ---------------------------------
    with tempfile.TemporaryDirectory() as folder:
        store, app = service(folder)
        call(app, "POST", "/_test/reset", FLEET)
        before = fold(store.read_records())

        store.append([{"remove": ["tokens", "a-token-nobody-holds"]}])
        after = fold(store.read_records())
        check("removing something that is not there is defined, and changes nothing",
              after == before, f"{after.get('tokens')} vs {before.get('tokens')}")

        store.append([{"set": ["never", "seen"], "value": 1}])
        after = fold(store.read_records())
        check("a path that names something never in the state is defined",
              after.get("never", {}).get("seen") == 1, after.get("never"))
        check("the rest of the state is untouched by it",
              after["deployments"] == before["deployments"], after.get("deployments"))

    print()
    print(f"{CHECKS - len(FAILURES)} of {CHECKS} checks passed")
    if FAILURES:
        print("failed: " + ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
