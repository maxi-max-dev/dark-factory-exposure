"""Acceptance probes for deployments, scans, changes and new tokens.

Checklist lines: 11, 25, 35-36, 55-58, 60-65, 76-86, 129, 131, 132.
"""
from __future__ import annotations

from probe_lib import Client, case, new_key, subset


def release(ctx, version, day=0, package="libz"):
    return ctx.feed.post("/releases", {"package": package, "version": version, "day": day},
                          key=new_key())


def scan(ctx, deployment_id="d1", day=0, packages=None):
    body = {"day": day, "packages": packages if packages is not None else []}
    return ctx.scanner.post(f"/deployments/{deployment_id}/scans", body, key=new_key())


def change(ctx, deployment_id="d1", day=0, **fields):
    body = {"day": day}
    body.update(fields)
    return ctx.ops.post(f"/deployments/{deployment_id}/changes", body, key=new_key())


def advisory(ctx, advisory_id="A1", package="libz", severity=50, day=0, introduced=None,
             fixed=None):
    body = {"advisory_id": advisory_id, "package": package,
            "ranges": [{"introduced": introduced, "fixed": fixed}],
            "severity": severity, "likelihood": 100, "day": day}
    return ctx.feed.post("/advisories", body, key=new_key())


# --------------------------------------------------------------------------- §3 names


@case("35", "a package name matches ^[a-z0-9][a-z0-9-]{0,63}$", wi="wi2")
def package_names(ctx):
    for good in ("libz", "a", "0", "a-b-c", "lib9", "z" * 64, "a" + "b" * 63):
        answer = ctx.feed.post("/releases", {"package": good, "version": "1.0.0", "day": 0},
                                key=new_key())
        ctx.expect(answer, 201)
    for bad in ("Libz", "-libz", "lib_z", "", "lib.z", "lib/z", "lib z", "z" * 65,
                "a" + "b" * 64, "ünicode"):
        answer = ctx.feed.post("/releases", {"package": bad, "version": "1.0.0", "day": 0},
                                key=new_key())
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)


@case("36", "ids match ^[A-Za-z0-9_.:-]{1,64}$", wi="wi2")
def ids(ctx):
    # A team id in the reset body.
    for good in ("A1", "a.b:c-d_1", "z" * 64):
        body = {"teams": [{"team_id": good, "token": "a-token"}],
                "deployments": [{"deployment_id": "d1", "team_id": good, "criticality": 3,
                                 "windows": [0]}],
                "feed_token": "f", "scanner_token": "s", "ops_token": "o"}
        ctx.expect(ctx.ops.post("/_test/reset", body=body), 204)
    for bad in ("", "z" * 65, "a/b", "a b", "a+b", "a+b"):
        body = {"teams": [{"team_id": bad, "token": "a-token"}],
                "deployments": [{"deployment_id": "d1", "team_id": bad, "criticality": 3,
                                 "windows": [0]}],
                "feed_token": "f", "scanner_token": "s", "ops_token": "o"}
        ctx.expect(ctx.ops.post("/_test/reset", body=body), 422)
    # An advisory id. The resets above replaced the fleet, so the feed's token is the
    # one the last reset named, not the standard one.
    feed = Client(ctx.base, "f")
    def advise(advisory_id):
        return feed.post("/advisories", {"advisory_id": advisory_id, "package": "libz",
                                          "ranges": [{"introduced": None, "fixed": None}],
                                          "severity": 50, "likelihood": 100, "day": 0},
                         key=new_key())
    ctx.expect(advise("a b"), 422)
    ctx.expect(advise("z" * 65), 422)
    ctx.expect(advise("A-1.:_x"), 201)


# --------------------------------------------------------------------------- §5 callers


@case("55", "feed may publish releases and advisories and flag an advisory exploited",
      wi="wi3")
def feed_may(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(advisory(ctx), 201)
    ctx.expect(ctx.feed.post("/advisories/A1/exploited", {"day": 1}, key=new_key()), 200)
    # And nothing else.
    for answer in (ctx.feed.get("/deployments/d1"),
                   ctx.feed.post("/deployments/d1/scans", {"day": 1, "packages": []},
                                 key=new_key()),
                   ctx.feed.post("/deployments/d1/changes", {"day": 1, "criticality": 2},
                                 key=new_key()),
                   ctx.feed.post("/tokens", {"team_id": "t1", "token": "x", "day": 1},
                                 key=new_key())):
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")


@case("55", "feed may not ask for plans and may not read the summary", wi="wi5")
def feed_may_not_plan_or_summarise(ctx):
    for answer in (ctx.feed.get("/summary"),
                   ctx.feed.get("/exposures"),
                   ctx.feed.post("/plans", {"day": 1, "slots": 1}, key=new_key())):
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")


@case("56", "scanner may report scans", wi="wi3")
def scanner_may(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    # And nothing else.
    for answer in (ctx.scanner.get("/deployments/d1"),
                   ctx.scanner.get("/advisories/A1"),
                   ctx.scanner.post("/releases", {"package": "libz", "version": "2.0.0",
                                                  "day": 1}, key=new_key()),
                   ctx.scanner.post("/advisories/A1/exploited", {"day": 1}, key=new_key()),
                   ctx.scanner.post("/deployments/d1/changes", {"day": 1, "criticality": 2},
                                    key=new_key()),
                   ctx.scanner.post("/tokens", {"team_id": "t1", "token": "x", "day": 1},
                                    key=new_key())):
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")


@case("56", "scanner may not ask for plans and may not read the summary", wi="wi5")
def scanner_may_not_plan_or_summarise(ctx):
    for answer in (ctx.scanner.get("/summary"),
                   ctx.scanner.get("/exposures"),
                   ctx.scanner.post("/plans", {"day": 1, "slots": 1}, key=new_key())):
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")


@case("57", "team may read its own deployments and their exposures", wi="wi4")
def team_may(ctx):
    ctx.expect(ctx.team("t1").get("/deployments/d1"), 200)
    ctx.expect(ctx.team("t1").get("/exposures"), 200)
    # And nothing else.
    for answer in (ctx.team("t1").post("/deployments/d1/scans", {"day": 1, "packages": []},
                                      key=new_key()),
                   ctx.team("t1").post("/deployments/d1/changes", {"day": 1, "criticality": 2},
                                      key=new_key()),
                   ctx.team("t1").post("/releases", {"package": "libz", "version": "1.0.0",
                                                     "day": 1}, key=new_key()),
                   ctx.team("t1").get("/advisories/A1")):
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")


@case("57", "team may not read the summary and may not ask for plans", wi="wi5")
def team_may_not_summarise_or_plan(ctx):
    for answer in (ctx.team("t1").get("/summary"),
                   ctx.team("t1").post("/plans", {"day": 1, "slots": 1}, key=new_key())):
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")


@case("58", "ops may ask for plans, change deployments, give tokens and read everything",
      wi="wi5")
def ops_may(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(advisory(ctx), 201)
    ctx.expect(ctx.ops.get("/deployments/d1"), 200)
    ctx.expect(ctx.ops.get("/deployments/d2"), 200)
    ctx.expect(ctx.ops.get("/exposures"), 200)
    ctx.expect(ctx.ops.get("/summary"), 200)
    ctx.expect(ctx.ops.get("/advisories/A1"), 200)
    ctx.expect(ctx.ops.post("/plans", {"day": 1, "slots": 1}, key=new_key()), 201)
    ctx.expect(change(ctx, day=1, criticality=4), 200)
    ctx.expect(ctx.ops.post("/tokens", {"team_id": "t1", "token": "fresh-token", "day": 1},
                             key=new_key()), 200)


@case("59", "another team's deployment is 404 not_found to a team, not 403", wi="wi1")
def other_team_is_not_found(ctx):
    answer = ctx.team("t1").get("/deployments/d2")
    ctx.expect(answer, 404)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 404, "not_found")
    # Its own deployment is fine.
    ctx.expect(ctx.team("t1").get("/deployments/d1"), 200)


@case("59", "another team's deployment is 404 to a team that asks to change it", wi="wi3")
def other_team_is_not_found_when_changing(ctx):
    """A team that posts is refused before the id in the path is read (§4's order).

    A team may only read its own deployments, so a team that reports a scan or asks
    for a change has no permission to do that at all: the refusal is 403 whatever the
    id says. Line 59's 404 is about the read, and the wi1 probe covers it.
    """
    answer = ctx.team("t1").post("/deployments/d2/scans", {"day": 0, "packages": []},
                                 key=new_key())
    ctx.expect(answer, 403)
    ctx.expect(answer, 403, "forbidden")
    answer = ctx.team("t1").post("/deployments/d2/changes", {"day": 0, "criticality": 2},
                                 key=new_key())
    ctx.expect(answer, 403)
    ctx.expect(answer, 403, "forbidden")
    # The scanner may report a scan of any deployment, so there the id is what counts.
    answer = ctx.scanner.post("/deployments/ghost/scans", {"day": 0, "packages": []},
                               key=new_key())
    ctx.expect(answer, 404)
    ctx.expect(answer, 404, "not_found")


# --------------------------------------------------------------------------- §5 tokens


@case("60", "POST /tokens is for ops and answers 200 {\"token\": {\"team_id\", \"day\"}}",
      wi="wi1")
def new_token(ctx):
    # Only ops may do this. This comes first: giving t1 a new token makes the team's
    # old token unknown, and an unknown token is a 401, not a 403.
    for client in (ctx.team("t1"), ctx.feed, ctx.scanner):
        answer = client.post("/tokens", {"team_id": "t1", "token": "x", "day": 12},
                             key=new_key())
        ctx.expect(answer, 403)
        ctx.expect(answer, 403, "forbidden")
    answer = ctx.ops.post("/tokens", {"team_id": "t1", "token": "team-token-t1-2", "day": 12},
                           key=new_key())
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"token": {"team_id": "t1", "day": 12}}),
              f"the answer is not the one of §5: {answer.text[:300]}")


@case("61", "the body names exactly one of role, feed, scanner or team_id", wi="wi1")
def token_body_names_one_target(ctx):
    # The example of §5: a team gets a new token.
    answer = ctx.ops.post("/tokens", {"team_id": "t1", "token": "team-token-a", "day": 0},
                           key=new_key())
    ctx.expect(answer, 200)
    # A role gets a new token. The value of role names the caller and is one of the two
    # service callers.
    answer = ctx.ops.post("/tokens", {"role": "feed", "token": "feed-token-b", "day": 0},
                           key=new_key())
    ctx.expect(answer, 200)
    answer = ctx.ops.post("/tokens", {"role": "scanner", "token": "scanner-token-b", "day": 0},
                           key=new_key())
    ctx.expect(answer, 200)
    for value in ("team", "ops", "FEED", ""):
        answer = ctx.ops.post("/tokens", {"role": value, "token": "x", "day": 0},
                               key=new_key())
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)
    # Two targets at once is not allowed.
    answer = ctx.ops.post("/tokens", {"team_id": "t1", "role": "feed", "token": "x", "day": 0},
                           key=new_key())
    ctx.expect(answer, 422)
    answer = ctx.ops.post("/tokens", {"role": "feed", "scanner": True, "token": "x", "day": 0},
                           key=new_key())
    ctx.expect(answer, 422)
    # No target at all is not allowed.
    answer = ctx.ops.post("/tokens", {"token": "x", "day": 0}, key=new_key())
    ctx.expect(answer, 422)
    # A field that is not named for the body is not allowed.
    answer = ctx.ops.post("/tokens", {"team_id": "t1", "token": "x", "day": 0, "extra": 1},
                           key=new_key())
    ctx.expect(answer, 422)


@case("61", "the feed and scanner fields are read as a target (value read by the service)",
      wi="wi1", kind="INFERRED")
def token_body_feed_and_scanner_fields(ctx):
    answer = ctx.ops.post("/tokens", {"feed": True, "token": "feed-token-c", "day": 0},
                           key=new_key())
    ctx.note(f"a body with 'feed': true answered {answer.status} {answer.text[:160]}")
    answer = ctx.ops.post("/tokens", {"scanner": True, "token": "scanner-token-c", "day": 0},
                           key=new_key())
    ctx.note(f"a body with 'scanner': true answered {answer.status} {answer.text[:160]}")


@case("62", "an unknown team is 404 not_found", wi="wi1")
def unknown_team(ctx):
    answer = ctx.ops.post("/tokens", {"team_id": "ghost", "token": "x", "day": 0},
                           key=new_key())
    ctx.expect(answer, 404)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 404, "not_found")


@case("63", "a token that any caller holds or has held is 409 token_taken", wi="wi1")
def token_taken(ctx):
    answer = ctx.ops.post("/tokens", {"team_id": "t1", "token": "feed-token", "day": 0},
                           key=new_key())
    ctx.expect(answer, 409)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 409, "token_taken")
    # A token the caller used before is taken too.
    ctx.expect(ctx.ops.post("/tokens", {"team_id": "t1", "token": "rotated-token", "day": 0},
                             key=new_key()), 200)
    answer = ctx.ops.post("/tokens", {"team_id": "t2", "token": "rotated-token", "day": 0},
                           key=new_key())
    ctx.expect(answer, 409)
    ctx.expect(answer, 409, "token_taken")


@case("64", "the old token stops working and the new one acts as that caller", wi="wi1")
def token_rotates(ctx):
    ctx.expect(ctx.ops.post("/tokens", {"team_id": "t1", "token": "team-token-t1-2",
                                        "day": 0}, key=new_key()), 200)
    # The old token is unknown now.
    answer = ctx.team("t1").get("/deployments/d1")
    ctx.expect(answer, 401)
    ctx.expect(answer, 401, "unauthenticated")
    # The new one acts as that caller.
    fresh = ctx.ops.request("GET", "/deployments/d1",
                             headers={"Authorization": "Bearer team-token-t1-2"})
    ctx.expect(fresh, 200)
    ctx.check(subset(fresh.json, {"deployment": {"deployment_id": "d1", "team_id": "t1"}}),
              f"the deployment was not echoed: {fresh.text[:300]}")


@case("64", "the feed's old token stops working and the new one acts as the feed",
      wi="wi3")
def the_feed_token_rotates(ctx):
    ctx.expect(ctx.ops.post("/tokens", {"role": "feed", "token": "feed-token-new", "day": 0},
                             key=new_key()), 200)
    answer = ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                            key=new_key())
    ctx.expect(answer, 401)
    ctx.expect(answer, 401, "unauthenticated")
    fresh = ctx.ops.request("POST", "/releases",
                             body={"package": "libz", "version": "1.0.0", "day": 0},
                             headers={"Authorization": "Bearer feed-token-new"}, key=new_key())
    ctx.expect(fresh, 201)


@case("65", "the answer does not repeat the token", wi="wi1")
def token_is_not_repeated(ctx):
    answer = ctx.ops.post("/tokens", {"team_id": "t1", "token": "a-secret-token", "day": 3},
                           key=new_key())
    ctx.expect(answer, 200)
    ctx.check("a-secret-token" not in answer.text,
              f"the answer repeats the token: {answer.text[:300]}")
    ctx.check("a-secret-token" not in str(answer.json),
              f"the answer repeats the token: {answer.text[:300]}")


# --------------------------------------------------------------------------- §8 scans


@case("11", "deployments exist before they can be referenced", wi="wi3")
def deployment_must_exist(ctx):
    answer = ctx.scanner.post("/deployments/ghost/scans", {"day": 0, "packages": []},
                               key=new_key())
    ctx.expect(answer, 404)
    ctx.expect(answer, 404, "not_found")
    answer = ctx.ops.post("/deployments/ghost/changes", {"day": 0, "criticality": 2},
                           key=new_key())
    ctx.expect(answer, 404)
    answer = ctx.ops.get("/deployments/ghost")
    ctx.expect(answer, 404)


@case("76", "POST /deployments/{id}/scans answers 200 with the deployment", wi="wi3")
def scan_answers_200(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    answer = scan(ctx, packages=[{"package": "libz", "version": "1.0.0"}])
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"deployment_id": "d1", "team_id": "t1",
                                                  "criticality": 3, "windows": [0, 3],
                                                  "packages": [{"package": "libz",
                                                                "version": "1.0.0"}],
                                                  "last_scan_day": 0}}),
              f"the deployment was not echoed: {answer.text[:300]}")


@case("77", "the scan list replaces everything the deployment runs", wi="wi3")
def scan_replaces(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "2.0.0", package="liby"), 201)
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.0.0"},
                                   {"package": "liby", "version": "2.0.0"}]), 200)
    ctx.expect(scan(ctx, packages=[{"package": "liby", "version": "2.0.0"}]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"packages": [{"package": "liby",
                                                               "version": "2.0.0"}]}}),
              f"the scan did not replace the list: {answer.text[:300]}")
    # An empty list means the deployment runs nothing.
    ctx.expect(scan(ctx, packages=[]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"packages": []}}),
              f"an empty scan did not clear the list: {answer.text[:300]}")


@case("78", "a package listed twice is 422 validation_failed", wi="wi3")
def package_twice_in_a_scan(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "1.1.0"), 201)
    answer = scan(ctx, packages=[{"package": "libz", "version": "1.0.0"},
                                 {"package": "libz", "version": "1.1.0"}])
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 422, "validation_failed")
    # The same package twice with the same version is refused too.
    answer = scan(ctx, packages=[{"package": "libz", "version": "1.0.0"},
                                 {"package": "libz", "version": "1.0.0"}])
    ctx.expect(answer, 422)


@case("79", "a package and version that have not been released is 409 unknown_release",
      wi="wi3")
def unknown_release(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    answer = scan(ctx, packages=[{"package": "libz", "version": "9.9.9"}])
    ctx.expect(answer, 409)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 409, "unknown_release")
    # A released version of another package is not a release of this one.
    answer = scan(ctx, packages=[{"package": "liby", "version": "1.0.0"}])
    ctx.expect(answer, 409)
    # A released package and version is fine.
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.0.0"}]), 200)


@case("80", "GET /deployments/{id} is for the owning team and for ops", wi="wi3")
def read_deployment(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    for client in (ctx.team("t1"), ctx.ops):
        answer = client.get("/deployments/d1")
        ctx.expect(answer, 200)
        ctx.check(subset(answer.json, {"deployment": {"deployment_id": "d1", "team_id": "t1",
                                                      "criticality": 3, "windows": [0, 3],
                                                      "packages": [{"package": "libz",
                                                                    "version": "1.0.0"}],
                                                      "last_scan_day": 0}}),
                  f"the deployment was not the one of §8: {answer.text[:300]}")


@case("81", "packages are in package order", wi="wi3")
def packages_are_ordered(ctx):
    for package in ("pkg-b", "pkg-a", "pkg2", "pkg-a2"):
        ctx.expect(release(ctx, "1.0.0", package=package), 201)
    ctx.expect(scan(ctx, packages=[{"package": "pkg-b", "version": "1.0.0"},
                                   {"package": "pkg2", "version": "1.0.0"},
                                   {"package": "pkg-a", "version": "1.0.0"},
                                   {"package": "pkg-a2", "version": "1.0.0"}]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    got = [one["package"] for one in answer.json["deployment"]["packages"]]
    ctx.check(got == sorted(got), f"the packages are not in package order: {got}")
    ctx.check(got == ["pkg-a", "pkg-a2", "pkg-b", "pkg2"],
              f"the packages are not in package order: {got}")


@case("82", "last_scan_day is null before the first scan", wi="wi3")
def last_scan_day(ctx):
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(answer.json["deployment"]["last_scan_day"] is None,
              f"last_scan_day is not null before the first scan: {answer.text[:300]}")
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, day=4, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"last_scan_day": 4}}),
              f"last_scan_day is not the day of the scan: {answer.text[:300]}")


@case("25", "the day of a scan and of a change is the one in the request", wi="wi3")
def days_come_from_the_request(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, day=4, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.check(subset(answer.json, {"deployment": {"last_scan_day": 4}}),
              f"the scan day was not kept: {answer.text[:300]}")
    ctx.expect(change(ctx, day=6, criticality=4), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.check(subset(answer.json, {"deployment": {"criticality": 4}}),
              f"the change was not kept: {answer.text[:300]}")


# --------------------------------------------------------------------------- §8 changes


@case("83", "POST /deployments/{id}/changes answers 200 with the deployment", wi="wi3")
def change_answers_200(ctx):
    answer = change(ctx, day=20, criticality=5, windows=[1, 4])
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"deployment_id": "d1", "team_id": "t1",
                                                  "criticality": 5, "windows": [1, 4]}}),
              f"the deployment was not echoed: {answer.text[:300]}")


@case("84", "a change carries day and at least one of criticality and windows", wi="wi3")
def change_shape(ctx):
    answer = ctx.ops.post("/deployments/d1/changes", {"day": 1}, key=new_key())
    ctx.expect(answer, 422)
    answer = ctx.ops.post("/deployments/d1/changes", {"criticality": 2}, key=new_key())
    ctx.expect(answer, 422)
    answer = ctx.ops.post("/deployments/d1/changes", {"day": 1, "windows": [2]}, key=new_key())
    ctx.expect(answer, 200)
    answer = ctx.ops.post("/deployments/d1/changes", {"day": 1, "criticality": 2}, key=new_key())
    ctx.expect(answer, 200)
    answer = ctx.ops.post("/deployments/d1/changes", {"day": 1, "criticality": 2, "extra": 1},
                           key=new_key())
    ctx.expect(answer, 422)
    # The values are the ones of §4.
    answer = ctx.ops.post("/deployments/d1/changes", {"day": 1, "criticality": 9}, key=new_key())
    ctx.expect(answer, 422)
    answer = ctx.ops.post("/deployments/d1/changes", {"day": 1, "windows": []}, key=new_key())
    ctx.expect(answer, 422)
    answer = ctx.ops.post("/deployments/d1/changes", {"day": 1, "windows": [0, 0]}, key=new_key())
    ctx.expect(answer, 422)


@case("85", "from the change's day on the deployment has the new values", wi="wi4")
def change_takes_effect(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "2.0.0"), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, severity=50, introduced="0.0.1", fixed="2.0.0"), 201)
    # d1 is on the days 0 and 3, and its criticality is 3.
    before = ctx.ops.get("/summary")
    ctx.expect(before, 200)
    ctx.check(subset(before.json, {"day": 0, "open_exposures": 1, "risk": 150}),
              f"the fleet is not what the probe expects: {before.text[:300]}")

    ctx.expect(change(ctx, day=1, criticality=5, windows=[1]), 200)

    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"criticality": 5, "windows": [1]}}),
              f"the record did not change: {answer.text[:300]}")

    # The weight on the day of the change uses the new criticality.
    after = ctx.ops.get("/summary")
    ctx.expect(after, 200)
    ctx.check(subset(after.json, {"day": 1, "risk": 250}),
              f"the weight did not use the new criticality: {after.text[:300]}")

    # A plan asked after the change uses the new windows. d1 used to patch on the days
    # 0 and 3 and now patches on the day 1: day 7 (7 mod 7 == 0) is no longer a patch
    # day, day 8 (8 mod 7 == 1) is one.
    answer = ctx.ops.post("/plans", {"day": 7, "slots": 1}, key=new_key())
    ctx.expect(answer, 201)
    upgrades = (answer.json or {}).get("plan", {}).get("upgrades", [])
    listed = [(one.get("deployment_id"), one.get("package")) for one in upgrades]
    ctx.check(("d1", "libz") not in listed,
              f"the plan used the old windows: {answer.text[:300]}")

    answer = ctx.ops.post("/plans", {"day": 8, "slots": 1}, key=new_key())
    ctx.expect(answer, 201)
    upgrades = (answer.json or {}).get("plan", {}).get("upgrades", [])
    listed = [(one.get("deployment_id"), one.get("package")) for one in upgrades]
    ctx.check(("d1", "libz") in listed,
              f"the plan did not use the new windows: {answer.text[:300]}")


@case("86", "a change does not move the fix-by day of an open exposure", wi="wi4")
def change_does_not_move_fix_by(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, severity=50, introduced="0.0.1", fixed="2.0.0"), 201)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"exposures": [{"deployment_id": "d1", "advisory_id": "A1",
                                                  "package": "libz", "version": "1.0.0",
                                                  "opened_day": 0, "fix_by": 90,
                                                  "exploited": False, "overdue": False}]}),
              f"the exposure is not what the probe expects: {answer.text[:300]}")
    ctx.expect(change(ctx, day=1, criticality=5), 200)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"exposures": [{"fix_by": 90}]}),
              f"the fix-by day moved: {answer.text[:300]}")


@case("131", "a scan changes no criticality and no windows, a change changes no packages",
      wi="wi3")
def scan_and_change_are_separate(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(change(ctx, day=1, criticality=2, windows=[5]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"criticality": 2, "windows": [5],
                                                  "packages": [{"package": "libz",
                                                                "version": "1.0.0"}]}}),
              f"the change moved what the deployment runs: {answer.text[:300]}")
    ctx.expect(scan(ctx, day=2, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"criticality": 2, "windows": [5]}}),
              f"the scan moved the criticality or the windows: {answer.text[:300]}")


@case("132", "the order of the packages in a scan does not matter", wi="wi3")
def scan_order_does_not_matter(ctx):
    ctx.expect(release(ctx, "1.0.0", package="libz"), 201)
    ctx.expect(release(ctx, "1.0.0", package="liby"), 201)
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.0.0"},
                                   {"package": "liby", "version": "1.0.0"}]), 200)
    one = ctx.ops.get("/deployments/d1").json
    ctx.expect(scan(ctx, packages=[{"package": "liby", "version": "1.0.0"},
                                   {"package": "libz", "version": "1.0.0"}]), 200)
    two = ctx.ops.get("/deployments/d1").json
    ctx.check(one["deployment"]["packages"] == two["deployment"]["packages"],
              f"the order of the scan changed the answer: {one} vs {two}")


@case("112", "a key belongs to the caller, not to its token", wi="wi3")
def keys_belong_to_the_caller(ctx):
    key = new_key()
    body = {"package": "libz", "version": "1.0.0", "day": 0}
    first = ctx.feed.post("/releases", body, key=key)
    ctx.expect(first, 201)
    # The feed gets a new token.
    ctx.expect(ctx.ops.post("/tokens", {"role": "feed", "token": "feed-token-2", "day": 0},
                             key=new_key()), 200)
    # The new token of the same caller still knows the key: the answer is the first one.
    again = ctx.ops.request("POST", "/releases", body=body,
                             headers={"Authorization": "Bearer feed-token-2"}, key=key)
    ctx.expect(again, 201)
    ctx.check(again.text == first.text,
              f"the answer is not the first one: {first.text[:200]} vs {again.text[:200]}")
    # Another caller does not share the key. The scanner may report a scan, so its use
    # of the feed's key is a new request and not a reuse; ops may not publish, so a
    # release posted as ops would be refused before the key was ever consulted.
    other = ctx.scanner.post("/deployments/d1/scans",
                              {"day": 0, "packages": [{"package": "libz",
                                                       "version": "1.0.0"}]},
                              key=key)
    ctx.expect(other, 200)
    # And the same key in the feed's own hands is still the feed's.
    feed_again = ctx.ops.request("POST", "/releases", body=body,
                                 headers={"Authorization": "Bearer feed-token-2"}, key=key)
    ctx.expect(feed_again, 201)
    ctx.check(feed_again.text == first.text,
              f"the answer is not the first one: {first.text[:200]} vs "
              f"{feed_again.text[:200]}")


