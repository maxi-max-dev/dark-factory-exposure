"""Acceptance probes for the foundation of Exposure stage 1.

Checklist lines: 10, 14-22 (the delivery ones live in probe_delivery_limits.py),
24-28, 38-54, 123-127, 133.

Every probe here is written from the requirement text alone. Where a line can only be
exercised once a later work item brings its endpoint, the probe says so in its `wi`
tag: the runner skips it until then.
"""
from __future__ import annotations

import json

from probe_lib import FLEET, case, new_key, subset


# --------------------------------------------------------------------------- §4, §5


@case("38", "GET /health answers 200 without a token", wi="wi1")
def health_is_200(ctx):
    answer = ctx.ops.get("/health")
    ctx.expect(answer, 200)
    ctx.check("error" not in (answer.json or {}),
              f"/health answered an error: {answer.text[:200]}")


@case("39", "every error uses the envelope {\"error\": {\"code\", \"message\"}}", wi="wi1")
def error_envelope(ctx):
    answer = ctx.ops.post("/_test/reset", body={"teams": []})
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)


@case("40", "a malformed body, a missing field, a wrong type or a value out of range is 422",
      wi="wi1")
def bad_bodies_are_422(ctx):
    broken = ctx.ops.post_raw("/_test/reset", b"{not json")
    ctx.expect(broken, 422)
    ctx.expect_envelope(broken)

    missing = dict(FLEET)
    missing.pop("ops_token")
    answer = ctx.ops.post("/_test/reset", body=missing)
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)

    wrong_type = dict(FLEET)
    wrong_type["teams"] = 5
    answer = ctx.ops.post("/_test/reset", body=wrong_type)
    ctx.expect(answer, 422)

    wrong_type = json.loads(json.dumps(FLEET))
    wrong_type["deployments"][0]["criticality"] = "3"
    answer = ctx.ops.post("/_test/reset", body=wrong_type)
    ctx.expect(answer, 422)


@case("41", "a field that is not named for the body is 422, also inside an object",
      wi="wi1")
def unknown_fields_are_422(ctx):
    extra = dict(FLEET)
    extra["extra"] = 1
    answer = ctx.ops.post("/_test/reset", body=extra)
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)

    inside = json.loads(json.dumps(FLEET))
    inside["teams"][0]["role"] = "ops"
    answer = ctx.ops.post("/_test/reset", body=inside)
    ctx.expect(answer, 422)

    inside = json.loads(json.dumps(FLEET))
    inside["deployments"][0]["colour"] = "red"
    answer = ctx.ops.post("/_test/reset", body=inside)
    ctx.expect(answer, 422)


@case("44", "POST /_test/reset replaces all state and answers 204", wi="wi1")
def reset_answers_204(ctx):
    answer = ctx.reset()
    ctx.expect(answer, 204)
    ctx.check(answer.text.strip() == "",
              f"a 204 carried a body: {answer.text[:200]}")


@case("45", "an invalid reset body is 422 and changes nothing", wi="wi1")
def invalid_reset_changes_nothing(ctx):
    ctx.reset()
    broken = dict(FLEET)
    broken["deployments"] = [dict(FLEET["deployments"][0], criticality=9)]
    refused = ctx.ops.post("/_test/reset", body=broken)
    ctx.expect(refused, 422)

    # Nothing changed: the fleet of the first reset is still the one in force.
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"deployment_id": "d1", "criticality": 3,
                                                  "windows": [0, 3]}}),
              f"the fleet changed after a refused reset: {answer.text[:300]}")
    answer = ctx.team("t1").get("/deployments/d1")
    ctx.expect(answer, 200)


@case("46", "the reset body carries exactly teams, deployments, feed_token, scanner_token, "
            "ops_token", wi="wi1")
def reset_body_shape(ctx):
    for missing in ("teams", "deployments", "feed_token", "scanner_token", "ops_token"):
        body = {name: part for name, part in FLEET.items() if name != missing}
        answer = ctx.ops.post("/_test/reset", body=body)
        ctx.expect(answer, 422)
    extra = dict(FLEET)
    extra["extra"] = "x"
    answer = ctx.ops.post("/_test/reset", body=extra)
    ctx.expect(answer, 422)


@case("47", "ids and tokens are unique non-empty strings", wi="wi1")
def ids_and_tokens_are_unique(ctx):
    twice = json.loads(json.dumps(FLEET))
    twice["teams"].append({"team_id": "t1", "token": "another-token"})
    answer = ctx.ops.post("/_test/reset", body=twice)
    ctx.expect(answer, 422)

    twice = json.loads(json.dumps(FLEET))
    twice["teams"].append({"team_id": "t3", "token": "team-token-t1"})
    answer = ctx.ops.post("/_test/reset", body=twice)
    ctx.expect(answer, 422)

    twice = json.loads(json.dumps(FLEET))
    twice["deployments"].append(dict(twice["deployments"][0]))
    answer = ctx.ops.post("/_test/reset", body=twice)
    ctx.expect(answer, 422)

    empty = json.loads(json.dumps(FLEET))
    empty["teams"][0]["token"] = ""
    answer = ctx.ops.post("/_test/reset", body=empty)
    ctx.expect(answer, 422)

    empty = json.loads(json.dumps(FLEET))
    empty["teams"][0]["team_id"] = ""
    answer = ctx.ops.post("/_test/reset", body=empty)
    ctx.expect(answer, 422)


@case("47", "a deployment id may repeat a team id (reading: ids are unique per kind)",
      wi="wi1", kind="INFERRED")
def deployment_id_may_repeat_team_id(ctx):
    body = json.loads(json.dumps(FLEET))
    body["deployments"][0]["deployment_id"] = "t1"
    answer = ctx.ops.post("/_test/reset", body=body)
    ctx.note(f"reset with a deployment id equal to a team id answered {answer.status} "
             f"{answer.text[:160]}")


@case("48", "criticality is an integer from 1 to 5", wi="wi1")
def criticality_range(ctx):
    for good in (1, 3, 5):
        body = json.loads(json.dumps(FLEET))
        body["deployments"][0]["criticality"] = good
        ctx.expect(ctx.ops.post("/_test/reset", body=body), 204)
    for bad in (0, 6, -1, 100, "3", 3.5, True, None):
        body = json.loads(json.dumps(FLEET))
        body["deployments"][0]["criticality"] = bad
        answer = ctx.ops.post("/_test/reset", body=body)
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)


@case("49", "windows is a non-empty list of distinct integers from 0 to 6", wi="wi1")
def windows_shape(ctx):
    for good in ([0], [0, 3], [0, 1, 2, 3, 4, 5, 6]):
        body = json.loads(json.dumps(FLEET))
        body["deployments"][0]["windows"] = good
        ctx.expect(ctx.ops.post("/_test/reset", body=body), 204)
    for bad in ([], [0, 0], [7], [-1], [0, 7], ["0"], [1.0], 3, "0", [True]):
        body = json.loads(json.dumps(FLEET))
        body["deployments"][0]["windows"] = bad
        answer = ctx.ops.post("/_test/reset", body=body)
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)


@case("50", "every deployment's team_id is a listed team", wi="wi1")
def deployment_team_must_exist(ctx):
    body = json.loads(json.dumps(FLEET))
    body["deployments"][0]["team_id"] = "t9"
    answer = ctx.ops.post("/_test/reset", body=body)
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)


@case("51", "after a reset the highest accepted day is 0 and nothing else is left", wi="wi5")
def reset_clears_everything(ctx):
    # Leave something behind first: a release, an advisory, a scan, a plan.
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 3},
                              key=new_key()), 201)
    ctx.expect(ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                             "ranges": [{"introduced": "0.9.0", "fixed": "2.0.0"}],
                                             "severity": 50, "likelihood": 100, "day": 3},
                              key=new_key()), 201)
    ctx.expect(ctx.scanner.post("/deployments/d1/scans",
                                {"day": 3, "packages": [{"package": "libz", "version": "1.0.0"}]},
                                key=new_key()), 200)
    ctx.expect(ctx.ops.post("/plans", {"day": 4, "slots": 1}, key=new_key()), 201)

    ctx.expect(ctx.reset(), 204)

    # The highest accepted day is 0 again: a request on day 0 is accepted.
    answer = ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                            key=new_key())
    ctx.expect(answer, 201)
    # No release is left, so the same package and version can be released again.
    answer = ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                            key=new_key())
    ctx.expect(answer, 201)
    # No advisory is left, so the same advisory id can be published again.
    answer = ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                           "ranges": [{"introduced": "0.9.0", "fixed": "2.0.0"}],
                                           "severity": 50, "likelihood": 100, "day": 0},
                            key=new_key())
    ctx.expect(answer, 201)
    # No plan is left, so the same day can be planned again.
    answer = ctx.ops.post("/plans", {"day": 4, "slots": 1}, key=new_key())
    ctx.expect(answer, 201)
    # No scan is left: the deployment runs nothing and was never scanned.
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"packages": [], "last_scan_day": None}}),
              f"a scan survived the reset: {answer.text[:300]}")


@case("42", "an unknown id in a path is 404 not_found", wi="wi1")
def unknown_id_in_path(ctx):
    answer = ctx.ops.get("/deployments/ghost")
    ctx.expect(answer, 404)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 404, "not_found")


@case("42", "an unknown id in the path of a request that changes state is 404", wi="wi3")
def unknown_id_in_a_mutating_path(ctx):
    answer = ctx.scanner.post("/deployments/ghost/scans",
                               {"day": 0, "packages": []}, key=new_key())
    ctx.expect(answer, 404)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 404, "not_found")


@case("52", "every endpoint except /health and /_test/ needs a bearer token", wi="wi1")
def endpoints_need_a_token(ctx):
    for path in ("/deployments/d1", "/tokens"):
        anonymous = ctx.ops.request("GET", path, headers={"Authorization": ""})
        ctx.expect(anonymous, 401)
        stranger = ctx.ops.request("GET", path, headers={"Authorization": "Bearer nope"})
        ctx.expect(stranger, 401)
    # The token itself is enough.
    ctx.expect(ctx.ops.get("/deployments/d1"), 200)


@case("53", "a missing or unknown token is 401 unauthenticated", wi="wi1")
def missing_or_unknown_token(ctx):
    no_header = ctx.ops.request("GET", "/deployments/d1",
                                headers={"Authorization": ""})
    ctx.expect(no_header, 401)
    ctx.expect_envelope(no_header)
    ctx.expect(no_header, 401, "unauthenticated")

    unknown = ctx.ops.request("GET", "/deployments/d1",
                              headers={"Authorization": "Bearer no-such-token"})
    ctx.expect(unknown, 401)
    ctx.expect(unknown, 401, "unauthenticated")

    # A header that is not a bearer token is no token either.
    other = ctx.ops.request("GET", "/deployments/d1",
                            headers={"Authorization": "Basic feed-token"})
    ctx.expect(other, 401)
    ctx.expect(other, 401, "unauthenticated")

    # A state-changing endpoint answers the same way without a token.
    answer = ctx.ops.request("POST", "/tokens",
                              body={"team_id": "t1", "token": "x", "day": 0},
                              headers={"Authorization": ""})
    ctx.expect(answer, 401)
    ctx.expect(answer, 401, "unauthenticated")


@case("54", "a known token that may not make the call is 403 forbidden", wi="wi1")
def known_token_wrong_role(ctx):
    # A team may not give tokens.
    answer = ctx.team("t1").post("/tokens", {"team_id": "t1", "token": "x", "day": 0},
                                 key=new_key())
    ctx.expect(answer, 403)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 403, "forbidden")

    # The feed and the scanner may not read a deployment.
    for client in (ctx.feed, ctx.scanner):
        answer = client.get("/deployments/d1")
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")


@case("126", "/health and the /_test/ endpoints answer without a token, and a token does "
             "not make them fail", wi="wi1")
def health_and_test_endpoints_ignore_tokens(ctx):
    stranger = ctx.ops.request("GET", "/health", headers={"Authorization": "Bearer nope"})
    ctx.expect(stranger, 200)
    no_header = ctx.ops.request("GET", "/health", headers={"Authorization": ""})
    ctx.expect(no_header, 200)

    stranger = ctx.ops.request("POST", "/_test/reset", body=FLEET,
                                headers={"Authorization": "Bearer nope"})
    ctx.expect(stranger, 204)
    no_header = ctx.ops.request("POST", "/_test/reset", body=FLEET,
                                 headers={"Authorization": ""})
    ctx.expect(no_header, 204)


# --------------------------------------------------------------------------- §3 days
#
# WI-1 has one endpoint that changes state and carries a day: POST /tokens. It is
# enough to exercise the day rules, so the probes below use it and run at WI-1.


def give_token(ctx, team_id, token, day, client=None):
    """POST /tokens as ops: a new token for a team."""
    client = client or ctx.ops
    return client.post("/tokens", {"team_id": team_id, "token": token, "day": day},
                        key=new_key())


@case("10", "days are integers and the arithmetic is exact", wi="wi1")
def days_are_integers(ctx):
    for bad in (-1, 1.5, "1", True, None):
        answer = ctx.ops.post("/tokens", {"team_id": "t1", "token": "a-token", "day": bad},
                               key=new_key())
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)
    # A large day is an exact integer, not a float that lost its precision.
    answer = give_token(ctx, "t1", "a-token", 9007199254740991)
    ctx.expect(answer, 200)
    # One less is stale, so the day was kept exactly.
    answer = give_token(ctx, "t2", "b-token", 9007199254740990)
    ctx.expect(answer, 409)
    ctx.expect(answer, 409, "stale_time")


@case("24", "every request that changes state carries day", wi="wi1")
def state_changes_need_a_day(ctx):
    answer = ctx.ops.post("/tokens", {"team_id": "t1", "token": "a-token"}, key=new_key())
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)


@case("25", "the day comes from the request, never from the clock", wi="wi1")
def day_comes_from_the_request(ctx):
    answer = give_token(ctx, "t1", "a-token", 100)
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"token": {"day": 100}}),
              f"the day was not echoed: {answer.text[:200]}")
    # The service now holds the day 100, so a day below it is stale. The wall clock is
    # far above that, so the day cannot have come from it.
    answer = give_token(ctx, "t2", "b-token", 99)
    ctx.expect(answer, 409)
    ctx.expect(answer, 409, "stale_time")


@case("26", "a day below the highest accepted day is 409 stale_time and changes nothing",
      wi="wi1")
def stale_day_is_refused(ctx):
    ctx.expect(give_token(ctx, "t1", "a-token", 10), 200)
    answer = give_token(ctx, "t1", "b-token", 9)
    ctx.expect(answer, 409)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 409, "stale_time")
    # Nothing changed: the team's token is the one it was given on day 10.
    answer = ctx.ops.request("GET", "/deployments/d1",
                              headers={"Authorization": "Bearer a-token"})
    ctx.expect(answer, 200)
    answer = ctx.ops.request("GET", "/deployments/d1",
                              headers={"Authorization": "Bearer b-token"})
    ctx.expect(answer, 401)


@case("27", "the highest accepted day rises only with a 200 or a 201", wi="wi1")
def only_success_raises_the_day(ctx):
    ctx.expect(give_token(ctx, "t1", "a-token", 10), 200)
    # A request on a higher day that is refused must not move the day. The token is one
    # the feed already holds, so the request is refused by the state it needs.
    refused = give_token(ctx, "t1", "feed-token", 50)
    ctx.expect(refused, 409)
    ctx.expect(refused, 409, "token_taken")
    # A request refused by its body never reaches the day at all.
    refused = ctx.ops.post("/tokens", {"team_id": "t1", "token": "b-token"}, key=new_key())
    ctx.expect(refused, 422)
    # Day 20 is still fresh, so day 50 was never accepted.
    answer = give_token(ctx, "t2", "c-token", 20)
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"token": {"day": 20}}), f"the day moved: {answer.text[:200]}")


@case("123", "a day equal to the highest accepted day is accepted", wi="wi1")
def equal_day_is_accepted(ctx):
    ctx.expect(give_token(ctx, "t1", "a-token", 10), 200)
    answer = give_token(ctx, "t2", "b-token", 10)
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"token": {"day": 10}}), f"the day moved: {answer.text[:200]}")


@case("124", "a refused request does not raise the highest accepted day", wi="wi1")
def refusals_do_not_raise_the_day(ctx):
    ctx.expect(give_token(ctx, "t1", "a-token", 10), 200)
    refused = ctx.ops.post("/tokens", {"team_id": "t1", "token": "b-token"}, key=new_key())
    ctx.check(refused.status == 422, f"the request answered {refused.status}")
    refused = give_token(ctx, "t1", "feed-token", 40)
    ctx.check(refused.status == 409, f"the request answered {refused.status}")
    refused = give_token(ctx, "t1", "c-token", 9)
    ctx.check(refused.status == 409, f"the request answered {refused.status}")
    # The day 11 is still fresh, so no refusal raised the day.
    answer = give_token(ctx, "t2", "d-token", 11)
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"token": {"day": 11}}), f"the day moved: {answer.text[:200]}")


@case("125", "endpoints outside the seven need no Idempotency-Key", wi="wi2")
def no_key_needed_outside_the_seven(ctx):
    ctx.expect(ctx.ops.get("/health"), 200)
    ctx.expect(ctx.ops.get("/deployments/d1"), 200)
    ctx.expect(ctx.ops.post("/_test/reset", body=FLEET), 204)


@case("125", "the read endpoints that come later need no Idempotency-Key either", wi="wi6")
def no_key_needed_on_the_read_endpoints(ctx):
    ctx.expect(ctx.ops.get("/exposures"), 200)
    ctx.expect(ctx.ops.get("/summary"), 200)
    ctx.expect(ctx.ops.get("/advisories/A1"), 404)
    ctx.expect(ctx.ops.get("/_test/export"), 200)


@case("127", "the error codes are exactly the ones the spec names", wi="wi6")
def error_codes_are_exact(ctx):
    wanted = {
        "unauthenticated": 401,
        "forbidden": 403,
        "not_found": 404,
        "validation_failed": 422,
        "stale_time": 409,
        "token_taken": 409,
        "already_released": 409,
        "already_exists": 409,
        "already_exploited": 409,
        "unknown_release": 409,
        "already_planned": 409,
        "idempotency_key_reuse": 409,
    }
    seen = {}

    def remember(answer):
        code = answer.error_code()
        if code is not None:
            seen[code] = answer.status

    remember(ctx.ops.request("GET", "/deployments/d1", headers={"Authorization": "Bearer nope"}))
    remember(ctx.feed.get("/summary"))
    remember(ctx.ops.get("/deployments/ghost"))
    remember(ctx.ops.post("/_test/reset", body={"teams": []}))
    remember(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 1},
                            key=new_key()))
    remember(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 1},
                            key=new_key()))
    remember(ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                           "ranges": [{"introduced": None, "fixed": None}],
                                           "severity": 50, "likelihood": 100, "day": 1},
                            key=new_key()))
    remember(ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                           "ranges": [{"introduced": None, "fixed": None}],
                                           "severity": 50, "likelihood": 100, "day": 1},
                            key=new_key()))
    remember(ctx.feed.post("/advisories/A1/exploited", {"day": 2}, key=new_key()))
    remember(ctx.feed.post("/advisories/A1/exploited", {"day": 2}, key=new_key()))
    remember(ctx.scanner.post("/deployments/d1/scans",
                              {"day": 2, "packages": [{"package": "libz", "version": "9.9.9"}]},
                              key=new_key()))
    remember(ctx.ops.post("/plans", {"day": 3, "slots": 1}, key=new_key()))
    remember(ctx.ops.post("/plans", {"day": 3, "slots": 1}, key=new_key()))
    remember(ctx.ops.post("/tokens", {"team_id": "t1", "token": "new-team-token", "day": 3},
                           key=new_key()))
    remember(ctx.ops.post("/tokens", {"team_id": "t1", "token": "new-team-token", "day": 3},
                           key=new_key()))
    remember(ctx.feed.post("/releases", {"package": "libz", "version": "2.0.0", "day": 4},
                            key="a-key"))
    remember(ctx.feed.post("/releases", {"package": "libz", "version": "3.0.0", "day": 4},
                            key="a-key"))

    for code, status in wanted.items():
        ctx.check(code in seen, f"the code {code!r} was never seen; seen: {sorted(seen)}")
        ctx.check(seen[code] == status,
                  f"the code {code!r} came with HTTP {seen[code]}, expected {status}")


@case("43", "the checks happen in the order: token, permission, path ids, body, key, "
            "stale_time, state", wi="wi1")
def checks_happen_in_order_at_wi1(ctx):
    # 1. the token comes first
    answer = ctx.ops.request("GET", "/deployments/d1", headers={"Authorization": ""})
    ctx.expect(answer, 401)
    ctx.expect(answer, 401, "unauthenticated")
    answer = ctx.ops.request("POST", "/tokens",
                              body={"team_id": "t1", "token": "x", "day": 0},
                              headers={"Authorization": "Bearer nope"})
    ctx.expect(answer, 401)
    ctx.expect(answer, 401, "unauthenticated")

    # 2. what the caller may do comes before the ids in the path
    answer = ctx.feed.get("/deployments/ghost")
    ctx.expect(answer, 403)
    ctx.expect(answer, 403, "forbidden")

    # 3. the ids in the path come before the body
    answer = ctx.ops.get("/deployments/ghost")
    ctx.expect(answer, 404)
    ctx.expect(answer, 404, "not_found")

    # 4. the body comes before the day and before the state
    answer = ctx.ops.post_raw("/tokens", b"{not json", key=new_key())
    ctx.expect(answer, 422)
    ctx.expect(answer, 422, "validation_failed")

    # 5. the day comes before the state
    ctx.expect(give_token(ctx, "t1", "a-token", 5), 200)
    answer = ctx.ops.post("/tokens", {"team_id": "ghost", "token": "x", "day": 4},
                           key=new_key())
    ctx.expect(answer, 409)
    ctx.expect(answer, 409, "stale_time")

    # 6. the state the request needs comes last
    answer = ctx.ops.post("/tokens", {"team_id": "ghost", "token": "x", "day": 5},
                           key=new_key())
    ctx.expect(answer, 404)
    ctx.expect(answer, 404, "not_found")


@case("43", "the checks happen in the order: token, permission, path ids, body, key, "
            "stale_time, state", wi="wi3")
def checks_happen_in_order(ctx):
    bad = b"{not json"
    # 1. the token is checked first
    answer = ctx.ops.request("POST", "/deployments/ghost/scans", raw=bad,
                             headers={"Authorization": "Bearer nope"})
    ctx.expect(answer, 401)
    ctx.expect(answer, 401, "unauthenticated")

    # 2. what the caller may do is checked before the path ids
    answer = ctx.team("t1").post("/deployments/ghost/scans", raw=bad, key=new_key())
    ctx.expect(answer, 403)
    ctx.expect(answer, 403, "forbidden")

    # 3. the ids in the path, before the body
    answer = ctx.scanner.post("/deployments/ghost/scans", raw=bad, key=new_key())
    ctx.expect(answer, 404)
    ctx.expect(answer, 404, "not_found")

    # 4. the body, before the day
    answer = ctx.scanner.post("/deployments/d1/scans", raw=bad, key=new_key())
    ctx.expect(answer, 422)
    ctx.expect(answer, 422, "validation_failed")

    # 5. the day is checked after the body, before the state
    ctx.expect(ctx.scanner.post("/deployments/d1/scans",
                                {"day": 5, "packages": []}, key=new_key()), 200)
    answer = ctx.scanner.post("/deployments/d1/scans",
                               {"day": 4, "packages": []}, key=new_key())
    ctx.expect(answer, 409)
    ctx.expect(answer, 409, "stale_time")

    # 6. the state the request needs is checked last
    answer = ctx.scanner.post("/deployments/d1/scans",
                               {"day": 5, "packages": [{"package": "libz", "version": "1.0.0"}]},
                               key=new_key())
    ctx.expect(answer, 409)
    ctx.expect(answer, 409, "unknown_release")


@case("133", "a deployment that has never been scanned runs nothing and is exposed to nothing",
      wi="wi4")
def unscanned_deployment_is_exposed_to_nothing(ctx):
    ctx.expect(ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                              "ranges": [{"introduced": "0.0.1",
                                                          "fixed": "9.9.9"}],
                                              "severity": 50, "likelihood": 100, "day": 0},
                             key=new_key()), 201)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    ctx.check((answer.json or {}).get("exposures") == [],
              f"an unscanned deployment has an exposure: {answer.text[:300]}")
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"packages": [], "last_scan_day": None}}),
              f"an unscanned deployment runs something: {answer.text[:300]}")
