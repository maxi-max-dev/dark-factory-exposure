"""A local exercise of the stage-1 service, with the standard library alone.

    python3 checks/selfcheck.py http://127.0.0.1:8080

It checks the behaviour this stage promises: the error envelope, the check order, the
day rules, the caller model, the reset, the versions and ranges, the releases and
advisories, and the retry machinery. It is a development aid, not part of the image.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"

FLEET = {
    "teams": [{"team_id": "t1", "token": "team-token-t1"},
              {"team_id": "t2", "token": "team-token-t2"}],
    "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3,
                     "windows": [0, 3]},
                    {"deployment_id": "d2", "team_id": "t2", "criticality": 5,
                     "windows": [0, 1, 2, 3, 4, 5, 6]}],
    "feed_token": "feed-token", "scanner_token": "scanner-token", "ops_token": "ops-token",
}

ADVISORY = {"advisory_id": "A1", "package": "libz",
            "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": 75, "likelihood": 120, "day": 3}

FAILURES = []
CHECKS = 0


def new_key() -> str:
    """A fresh idempotency key."""
    return uuid.uuid4().hex


def call(method, path, body=None, token=None, key=None, raw=None):
    """One request: the status and the parsed body."""
    data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if key is not None:
        request.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            raw_answer = answer.read()
            return answer.status, (json.loads(raw_answer) if raw_answer else None)
    except urllib.error.HTTPError as error:
        raw_answer = error.read()
        return error.code, (json.loads(raw_answer) if raw_answer else None)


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


def release(package="libz", version="1.0.0", day=0, key=None, token="feed-token"):
    return call("POST", "/releases", {"package": package, "version": version, "day": day},
                token=token, key=key or new_key())


def advisory(**changes):
    body = {**ADVISORY, **changes}
    return call("POST", "/advisories", body, token="feed-token", key=new_key())


def give_token(team_id="t1", token="a-token", day=0, key=None):
    return call("POST", "/tokens", {"team_id": team_id, "token": token, "day": day},
                token="ops-token", key=key or new_key())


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
                          token="ops-token", key=new_key())
    check("a body that does not name its fields is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "x"}, token="ops-token",
                           key=new_key())
    check("a body without a day is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "x", "day": -1},
                          token="ops-token", key=new_key())
    check("a day below zero is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"role": "feed", "token": "x", "day": 1.5},
                          token="ops-token", key=new_key())
    check("a day that is not an integer is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens",
                          {"role": "feed", "team_id": "t1", "token": "x", "day": 0},
                          token="ops-token", key=new_key())
    check("naming two callers is 422", status == 422, f"{status} {answer}")

    status, answer = call("POST", "/tokens", {"team_id": "nope", "token": "x", "day": 0},
                          token="ops-token", key=new_key())
    check("an unknown team is 404", status == 404, f"{status} {answer}")

    # --- the days ----------------------------------------------------------
    status, answer = call("POST", "/tokens", {"role": "feed", "token": "feed-2", "day": 5},
                          token="ops-token", key=new_key())
    check("ops gives a caller a new token", status == 200, f"{status} {answer}")
    check("the answer does not repeat the token",
          "feed-2" not in json.dumps(answer or {}), answer)
    check("the answer names the day", (answer or {}).get("token", {}).get("day") == 5, answer)

    status, answer = call("GET", "/deployments/d1", token="feed-token")
    check("the old token is unknown after the change", status == 401, f"{status} {answer}")

    status, answer = call("GET", "/deployments/d1", token="feed-2")
    check("the new token acts as that caller", status == 403, f"{status} {answer}")

    status, answer = give_token("t1", "feed-2", 5)
    check("a token that has been held is 409", status == 409, f"{status} {answer}")
    check("the refusal is token_taken", error_code(answer) == "token_taken", answer)

    status, answer = give_token("t1", "feed-3", 3)
    check("a day below the last accepted one is 409", status == 409, f"{status} {answer}")
    check("the refusal is stale_time", error_code(answer) == "stale_time", answer)

    status, answer = give_token("t1", "feed-3", 5)
    check("a day equal to the last accepted one is accepted", status == 200, f"{status} {answer}")

    status, answer = give_token("t1", "feed-4", 9)
    check("a higher day is accepted", status == 200, f"{status} {answer}")

    status, answer = give_token("t1", "feed-5", 8)
    check("a refused request does not lower the day", status == 409, f"{status} {answer}")
    status, answer = give_token("t1", "feed-6", 9)
    check("the day after a refusal is still the last accepted one", status == 200,
          f"{status} {answer}")

    reset()
    status, answer = give_token("t1", "feed-7", 0)
    check("after a reset the day is zero again", status == 200, f"{status} {answer}")

    # --- versions ----------------------------------------------------------
    reset()
    for good in ("0.0.0", "1.2.3", "0.10.0", "10.20.30", "999999999.0.0"):
        status, answer = release("libz", good, 0)
        check(f"the version {good} is a version", status == 201, f"{status} {answer}")
    for bad in ("1.2", "1.2.3.4", "01.2.3", "1.02.3", "1.2.03", "1.2.3-rc1", "1.2.3 ",
                " 1.2.3", "-1.2.3", "1..3", "v1.2.3", "1.2.3\n", "", "1000000000.0.0",
                "1.2.3+build", "abc"):
        status, answer = release("libz", bad, 0)
        check(f"the version {bad!r} is refused", status == 422, f"{status} {answer}")

    # --- ranges ------------------------------------------------------------
    reset()
    status, answer = advisory(ranges=[{"introduced": "1.9.0", "fixed": "1.10.0"}])
    check("a range whose bounds compare numerically is accepted", status == 201, f"{status} {answer}")
    status, answer = advisory(advisory_id="A2", ranges=[{"introduced": "1.10.0", "fixed": "1.9.0"}])
    check("a range whose introduced is newer is refused", status == 422, f"{status} {answer}")
    status, answer = advisory(advisory_id="A3", ranges=[{"introduced": "1.0.0", "fixed": "1.0.0"}])
    check("a range whose bounds are equal is refused", status == 422, f"{status} {answer}")
    status, answer = advisory(advisory_id="A4", ranges=[{"introduced": None, "fixed": None}])
    check("a range with no bounds is accepted", status == 201, f"{status} {answer}")
    status, answer = advisory(advisory_id="A5", ranges=[{"introduced": "1.0.0"}])
    check("a range without a fixed bound is refused", status == 422, f"{status} {answer}")
    status, answer = advisory(advisory_id="A6",
                              ranges=[{"introduced": "1.0.0", "fixed": "2.0.0", "extra": 1}])
    check("a range with a field it does not name is refused", status == 422, f"{status} {answer}")
    status, answer = advisory(advisory_id="A7", ranges=[])
    check("an advisory without a range is refused", status == 422, f"{status} {answer}")
    status, answer = advisory(advisory_id="A8", ranges=[{"introduced": None, "fixed": None}] * 11)
    check("an advisory with eleven ranges is refused", status == 422, f"{status} {answer}")

    # --- releases and advisories -------------------------------------------
    reset()
    status, answer = release("libz", "1.2.0", 4)
    check("a release answers 201 with the release echoed", status == 201, f"{status} {answer}")
    check("the release is echoed", (answer or {}).get("release") ==
          {"package": "libz", "version": "1.2.0", "day": 4}, answer)
    status, answer = release("libz", "1.2.0", 5)
    check("a release that is already out is 409", status == 409, f"{status} {answer}")
    check("the refusal is already_released", error_code(answer) == "already_released", answer)
    status, answer = release("liby", "1.2.0", 5)
    check("the same version of another package is a new release", status == 201,
          f"{status} {answer}")

    reset()
    status, answer = advisory()
    check("an advisory answers 201 with published_day and exploited_day null",
          status == 201, f"{status} {answer}")
    check("the advisory is echoed", (answer or {}).get("advisory") ==
          {"advisory_id": "A1", "package": "libz",
           "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
           "severity": 75, "likelihood": 120, "published_day": 3, "exploited_day": None}, answer)
    status, answer = advisory()
    check("an advisory that is known is 409", status == 409, f"{status} {answer}")
    check("the refusal is already_exists", error_code(answer) == "already_exists", answer)
    status, answer = advisory(advisory_id="A2", package="nosuchpackage")
    check("the package of an advisory need not have a release", status == 201, f"{status} {answer}")

    status, answer = call("POST", "/advisories/A1/exploited", {"day": 9}, token="feed-token",
                           key=new_key())
    check("flagging an advisory answers 200 with exploited_day", status == 200, f"{status} {answer}")
    check("the advisory is echoed", (answer or {}).get("advisory", {}).get("exploited_day") == 9,
          answer)
    status, answer = call("POST", "/advisories/A1/exploited", {"day": 10}, token="feed-token",
                           key=new_key())
    check("flagging an advisory twice is 409", status == 409, f"{status} {answer}")
    check("the refusal is already_exploited", error_code(answer) == "already_exploited", answer)
    status, answer = call("POST", "/advisories/ghost/exploited", {"day": 10}, token="feed-token",
                           key=new_key())
    check("flagging an unknown advisory is 404", status == 404, f"{status} {answer}")

    status, answer = call("GET", "/advisories/A1", token="ops-token")
    check("ops reads an advisory", status == 200, f"{status} {answer}")
    status, answer = call("GET", "/advisories/ghost", token="ops-token")
    check("an unknown advisory is 404", status == 404, f"{status} {answer}")
    status, answer = call("GET", "/advisories/A1", token="team-token-t1")
    check("a team may not read an advisory", status == 403, f"{status} {answer}")

    # --- the retries --------------------------------------------------------
    reset()
    status, answer = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                          token="feed-token")
    check("an endpoint of §12 refuses a request without a key", status == 422, f"{status} {answer}")
    status, answer = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                          token="feed-token", key="")
    check("an empty key is refused", status == 422, f"{status} {answer}")
    status, answer = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                          token="feed-token", key="k" * 201)
    check("a key of 201 characters is refused", status == 422, f"{status} {answer}")
    status, answer = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                          token="feed-token", key="k")
    check("a key of one character is accepted", status == 201, f"{status} {answer}")
    status, answer = call("POST", "/_test/reset", FLEET)
    check("an endpoint outside §12 needs no key", status == 204, f"{status} {answer}")

    reset()
    key = new_key()
    body = {"package": "libz", "version": "1.0.0", "day": 0}
    first = call("POST", "/releases", body, token="feed-token", key=key)
    check("the first answer is 201", first[0] == 201, f"{first}")
    again = call("POST", "/releases", body, token="feed-token", key=key)
    check("the same key and body answers the first answer again", again[0] == 201, f"{again}")
    check("the answers are the same", again[1] == first[1], f"{first[1]} vs {again[1]}")
    other = call("POST", "/releases", {"package": "libz", "version": "2.0.0", "day": 0},
                 token="feed-token", key=key)
    check("the same key with another body is 409", other[0] == 409, f"{other}")
    check("the refusal is idempotency_key_reuse", error_code(other[1]) == "idempotency_key_reuse",
          other[1])
    another = call("POST", "/advisories", {**ADVISORY, "day": 0}, token="feed-token", key=key)
    check("the same key on another path is 409", another[0] == 409, f"{another}")
    fresh = call("POST", "/releases", body, token="feed-token", key=new_key())
    check("a fresh key for the same release is 409", fresh[0] == 409, f"{fresh}")
    check("the refusal is already_released", error_code(fresh[1]) == "already_released", fresh[1])

    reset()
    key = new_key()
    refused = call("POST", "/releases", {"package": "libz"}, token="feed-token", key=key)
    check("a body that is refused is 422", refused[0] == 422, f"{refused}")
    free = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                token="feed-token", key=key)
    check("a refusal before the key leaves the key free", free[0] == 201, f"{free}")

    reset()
    key = new_key()
    first = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 10},
                 token="feed-token", key=key)
    check("a release on day ten is 201", first[0] == 201, f"{first}")
    call("POST", "/releases", {"package": "liby", "version": "1.0.0", "day": 20},
         token="feed-token", key=new_key())
    again = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 10},
                 token="feed-token", key=key)
    check("a repeat is recognised before the day is checked", again[0] == 201, f"{again}")
    check("the repeated answer is the first answer", again[1] == first[1],
          f"{first[1]} vs {again[1]}")

    reset()
    key = new_key()
    first = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                 token="feed-token", key=key)
    refused = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                   token="feed-token", key=new_key())
    check("a release that is already out is refused", refused[0] == 409, f"{refused}")
    again = call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                 token="feed-token", key=new_key())
    check("a fresh key for it is refused the same way", again[0] == 409, f"{again}")

    # --- scans and changes -------------------------------------------------
    reset()
    call("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0},
         token="feed-token", key=new_key())
    status, answer = call("POST", "/deployments/d1/scans",
                          {"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]},
                          token="scanner-token", key=new_key())
    check("a scan answers 200 with the deployment", status == 200, f"{status} {answer}")
    check("the scan is echoed",
          (answer or {}).get("deployment", {}).get("packages") ==
          [{"package": "libz", "version": "1.0.0"}]
          and (answer or {}).get("deployment", {}).get("last_scan_day") == 2, answer)
    status, answer = call("POST", "/deployments/d1/scans",
                          {"day": 3, "packages": [{"package": "libz", "version": "9.9.9"}]},
                          token="scanner-token", key=new_key())
    check("a version that has not been released is 409", status == 409, f"{status} {answer}")
    check("the refusal is unknown_release", error_code(answer) == "unknown_release", answer)
    status, answer = call("POST", "/deployments/d1/scans",
                          {"day": 3, "packages": [{"package": "libz", "version": "1.0.0"},
                                                   {"package": "libz", "version": "1.0.0"}]},
                          token="scanner-token", key=new_key())
    check("a package listed twice is 422", status == 422, f"{status} {answer}")
    status, answer = call("POST", "/deployments/d1/scans", {"day": 3, "packages": []},
                          token="scanner-token", key=new_key())
    check("an empty scan answers 200", status == 200, f"{status} {answer}")
    check("an empty scan means the deployment runs nothing",
          (answer or {}).get("deployment", {}).get("packages") == [], answer)
    status, answer = call("POST", "/deployments/ghost/scans", {"day": 3, "packages": []},
                          token="scanner-token", key=new_key())
    check("a scan of a deployment that does not exist is 404", status == 404, f"{status} {answer}")
    status, answer = call("POST", "/deployments/d1/scans", {"day": 3, "packages": []},
                          token="team-token-t1", key=new_key())
    check("a team may not report a scan", status == 403, f"{status} {answer}")

    reset()
    call("POST", "/deployments/d1/scans",
         {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]},
         token="scanner-token", key=new_key())
    status, answer = call("POST", "/deployments/d1/changes", {"day": 4, "criticality": 5},
                          token="ops-token", key=new_key())
    check("a change answers 200 with the deployment", status == 200, f"{status} {answer}")
    check("the change is echoed",
          (answer or {}).get("deployment", {}).get("criticality") == 5, answer)
    check("a change does not move what the deployment runs",
          (answer or {}).get("deployment", {}).get("packages") == [], answer)
    for body in ({"day": 4}, {"criticality": 5}, {"day": 4, "criticality": 9},
                 {"day": 4, "windows": []}, {"day": 4, "criticality": 2, "extra": 1}):
        status, answer = call("POST", "/deployments/d1/changes", body, token="ops-token",
                              key=new_key())
        check(f"a change of {body} is refused", status == 422, f"{status} {answer}")
    status, answer = call("POST", "/deployments/d1/changes", {"day": 4, "windows": [1, 4]},
                          token="ops-token", key=new_key())
    check("a change of the windows answers 200", status == 200, f"{status} {answer}")
    check("the windows are echoed",
          (answer or {}).get("deployment", {}).get("windows") == [1, 4], answer)
    status, answer = call("POST", "/deployments/d1/changes", {"day": 4, "criticality": 2},
                          token="scanner-token", key=new_key())
    check("a scanner may not change a deployment", status == 403, f"{status} {answer}")

    reset()
    key = new_key()
    body = {"package": "libz", "version": "1.0.0", "day": 0}
    first = call("POST", "/releases", body, token="feed-token", key=key)
    check("the feed's first answer is 201", first[0] == 201, f"{first}")
    call("POST", "/tokens", {"role": "feed", "token": "feed-token-2", "day": 0},
         token="ops-token", key=new_key())
    again = call("POST", "/releases", body, token="feed-token-2", key=key)
    check("the caller's new token still knows the key", again[0] == 201, f"{again}")
    check("the answer is the first answer", again[1] == first[1], f"{first[1]} vs {again[1]}")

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
