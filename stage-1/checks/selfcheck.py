"""A local exercise of the stage-1 foundation, with the standard library alone.

    python3 checks/selfcheck.py http://127.0.0.1:8080

It checks the behaviour this stage promises: the error envelope, the check order, the
day rules, the caller model, the reset and the limits. It is a development aid, not
part of the image.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"

FLEET = {
    "teams": [{"team_id": "t1", "token": "team-token-t1"},
              {"team_id": "t2", "token": "team-token-t2"}],
    "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
                    {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [0]}],
    "feed_token": "feed-token", "scanner_token": "scanner-token", "ops_token": "ops-token",
}

FAILURES = []
CHECKS = 0


def call(method, path, body=None, token=None, key=None, headers=None):
    """One request: the status and the parsed body."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if key:
        request.add_header("Idempotency-Key", key)
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            raw = answer.read()
            return answer.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read()
        return error.code, (json.loads(raw) if raw else None)


def check(name, condition, detail=""):
    """Record one check."""
    global CHECKS
    CHECKS += 1
    if condition:
        print(f"ok   {name}")
    else:
        print(f"FAIL {name}: {detail}")
        FAILURES.append(name)


def reset(body=None, token=None):
    return call("POST", "/_test/reset", FLEET if body is None else body, token=token)


def error_code(answer):
    """The code in an error envelope, or None when the answer is not one."""
    if isinstance(answer, dict) and isinstance(answer.get("error"), dict):
        return answer["error"].get("code")
    return None


def main():
    # --- health ------------------------------------------------------------
    status, answer = call("GET", "/health")
    check("health answers 200", status == 200, f"{status} {answer}")
    status, answer = call("GET", "/health", token="no-such-token")
    check("health answers 200 with a token supplied", status == 200, f"{status} {answer}")

    # --- reset -------------------------------------------------------------
    status, answer = reset()
    check("reset answers 204", status == 204, f"{status} {answer}")
    status, answer = reset(token="ops-token")
    check("reset answers 204 with a token supplied", status == 204, f"{status} {answer}")

    broken = dict(FLEET)
    broken["deployments"] = [dict(FLEET["deployments"][0], criticality=9)]
    status, answer = reset(broken)
    check("reset refuses a criticality out of range", status == 422, f"{status} {answer}")
    check("the refusal is a validation_failed", error_code(answer) == "validation_failed", answer)

    broken = dict(FLEET, extra="field")
    status, answer = reset(broken)
    check("reset refuses a field it does not name", status == 422, f"{status} {answer}")

    broken = dict(FLEET, deployments=[dict(FLEET["deployments"][0], team_id="nope")])
    status, answer = reset(broken)
    check("reset refuses a deployment without a listed team", status == 422, f"{status} {answer}")

    broken = dict(FLEET, teams=[{"team_id": "t1", "token": "team-token-t1"},
                                {"team_id": "t2", "token": "team-token-t1"}])
    status, answer = reset(broken)
    check("reset refuses tokens that are not unique", status == 422, f"{status} {answer}")

    status, answer = call("GET", "/deployments/d1", token="team-token-t1")
    check("the refused reset changed nothing", status == 200, f"{status} {answer}")

    # --- the token and what a caller may do --------------------------------
    status, answer = call("GET", "/deployments/d1")
    check("a missing token is 401", status == 401, f"{status} {answer}")
    check("a missing token is unauthenticated", error_code(answer) == "unauthenticated", answer)

    status, answer = call("GET", "/deployments/d1", token="no-such-token")
    check("an unknown token is 401", status == 401, f"{status} {answer}")

    status, answer = call("GET", "/deployments/d1", token="feed-token")
    check("a token that may not do that is 403", status == 403, f"{status} {answer}")
    check("the refusal is forbidden", error_code(answer) == "forbidden", answer)

    status, answer = call("GET", "/deployments/d1", token="team-token-t2")
    check("another team's deployment is 404", status == 404, f"{status} {answer}")
    check("the refusal is not_found", error_code(answer) == "not_found", answer)

    status, answer = call("GET", "/deployments/nope", token="ops-token")
    check("an unknown deployment is 404", status == 404, f"{status} {answer}")

    status, answer = call("GET", "/deployments/d1", token="team-token-t1")
    check("the owning team reads its deployment", status == 200, f"{status} {answer}")
    deployment = (answer or {}).get("deployment", {})
    check("the deployment names its team and criticality",
          deployment.get("team_id") == "t1" and deployment.get("criticality") == 3, deployment)
    check("a deployment that has never been scanned runs nothing",
          deployment.get("packages") == [], deployment)
    check("last_scan_day is null before the first scan",
          deployment.get("last_scan_day") is None, deployment)

    status, answer = call("GET", "/no/such/endpoint", token="ops-token")
    check("an unknown endpoint is 404", status == 404, f"{status} {answer}")

    status, answer = call("GET", "/no/such/endpoint")
    check("the token is checked before the endpoint is looked up", status == 401,
          f"{status} {answer}")

    # --- the order a request is checked in ---------------------------------
    status, answer = call("POST", "/tokens", {"role": "feed", "token": "x", "day": 0},
                          token="team-token-t1")
    check("what the caller may do comes before the body", status == 403, f"{status} {answer}")

    status, answer = call("POST", "/tokens",
                          {"role": "feed", "token": "x", "day": 0, "nonsense": True},
                          token="ops-token")
    check("a body that does not name its fields is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "x"}, token="ops-token")
    check("a body without a day is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "x", "day": -1},
                          token="ops-token")
    check("a day below zero is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "x", "day": 1.5},
                          token="ops-token")
    check("a day that is not an integer is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens",
                          {"role": "feed", "token": "x", "day": 0, "extra": 1}, token="ops-token")
    check("a field the body does not name is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens",
                          {"role": "feed", "team_id": "t1", "token": "x", "day": 0},
                          token="ops-token")
    check("naming two callers is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"team_id": "nope", "token": "x", "day": 0},
                          token="ops-token")
    check("an unknown team is 404", status == 404, f"{status} {answer}")

    # --- the days ----------------------------------------------------------
    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-2", "day": 5},
                          token="ops-token")
    check("ops gives a caller a new token", status == 200, f"{status} {answer}")
    check("the answer does not repeat the token",
          "feed-2" not in json.dumps(answer or {}), answer)
    check("the answer names the day", (answer or {}).get("token", {}).get("day") == 5, answer)

    status, answer = call("GET", "/deployments/d1", token="feed-token")
    check("the old token is unknown after the change", status == 401, f"{status} {answer}")

    status, answer = call("GET", "/deployments/d1", token="feed-2")
    check("the new token acts as that caller", status == 403, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-2", "day": 5},
                          token="ops-token")
    check("a token that has been held is 409", status == 409, f"{status} {answer}")
    check("the refusal is token_taken", error_code(answer) == "token_taken", answer)

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-3", "day": 3},
                          token="ops-token")
    check("a day below the last accepted one is 409", status == 409, f"{status} {answer}")
    check("the refusal is stale_time", error_code(answer) == "stale_time", answer)

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-3", "day": 5},
                          token="ops-token")
    check("a day equal to the last accepted one is accepted", status == 200, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-4", "day": 9},
                          token="ops-token")
    check("a higher day is accepted", status == 200, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-5", "day": 8},
                          token="ops-token")
    check("a refused request does not lower the day", status == 409, f"{status} {answer}")
    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-6", "day": 9},
                          token="ops-token")
    check("the day after a refusal is still the last accepted one", status == 200,
          f"{status} {answer}")

    reset()
    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-7", "day": 0},
                          token="ops-token")
    check("after a reset the day is zero again", status == 200, f"{status} {answer}")

    # --- the limits --------------------------------------------------------
    baseline = []
    for _ in range(10):
        started = time.monotonic()
        call("GET", "/deployments/d1", token="ops-token")
        baseline.append(time.monotonic() - started)
    quiet = sum(baseline) / len(baseline)

    results = []
    lock = threading.Lock()

    def one_request():
        started = time.monotonic()
        code, _ = call("GET", "/deployments/d1", token="ops-token")
        with lock:
            results.append((code, time.monotonic() - started))

    threads = [threading.Thread(target=one_request) for _ in range(50)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    check("50 requests in flight are all answered",
          len(results) == 50 and all(code == 200 for code, _ in results), results[:5])
    within = sorted(within for _, within in results)
    median = within[len(within) // 2]
    check("50 requests in flight are answered within a second",
          median < 1.0,
          f"median {median:.3f}s, slowest {within[-1]:.3f}s, one at a time {quiet:.3f}s")

    started = time.monotonic()
    status, answer = call("GET", "/health")
    check("a request is answered well within a second",
          status == 200 and time.monotonic() - started < 1.0, f"{status} {answer}")

    print()
    print(f"{CHECKS - len(FAILURES)} of {CHECKS} checks passed")
    if FAILURES:
        print("failed: " + ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
