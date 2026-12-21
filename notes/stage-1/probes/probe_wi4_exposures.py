"""Acceptance probes for exposures.

Checklist lines: 1, 2, 9, 12, 13, 87-98, 128.
"""
from __future__ import annotations

from probe_lib import case, fix_by, new_key, subset


def release(ctx, version, day=0, package="libz"):
    return ctx.feed.post("/releases", {"package": package, "version": version, "day": day},
                          key=new_key())


def scan(ctx, deployment_id="d1", day=0, packages=None):
    body = {"day": day, "packages": packages if packages is not None else []}
    return ctx.scanner.post(f"/deployments/{deployment_id}/scans", body, key=new_key())


def advisory(ctx, advisory_id="A1", package="libz", severity=50, day=0,
             introduced="0.0.1", fixed="2.0.0"):
    body = {"advisory_id": advisory_id, "package": package,
            "ranges": [{"introduced": introduced, "fixed": fixed}],
            "severity": severity, "likelihood": 100, "day": day}
    return ctx.feed.post("/advisories", body, key=new_key())


def exposures(ctx, client=None, query=""):
    client = client or ctx.ops
    answer = client.get(f"/exposures{query}")
    ctx.expect(answer, 200)
    return answer.json or {}


def listed(ctx, client=None, query=""):
    doc = exposures(ctx, client, query)
    return doc.get("exposures") or []


@case("87", "an exposure carries deployment_id, advisory_id, package, version, opened_day, "
            "fix_by, exploited and overdue", wi="wi4")
def exposure_shape(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    # The advisory appears on day 3 and the deployment begins running the affected
    # version on day 4, so the exposure opens on day 4: the later of the two.
    ctx.expect(advisory(ctx, severity=50, day=3), 201)
    ctx.expect(scan(ctx, day=4, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    doc = exposures(ctx)
    ctx.check(len(doc.get("exposures") or []) == 1,
              f"there is no exposure: {doc}")
    one = doc["exposures"][0]
    ctx.check(all(name in one for name in ("deployment_id", "advisory_id", "package", "version",
                                          "opened_day", "fix_by", "exploited", "overdue")),
              f"the exposure has the fields {sorted(one)}")
    ctx.check(subset(one, {"deployment_id": "d1", "advisory_id": "A1", "package": "libz",
                            "version": "1.0.0", "opened_day": 4, "fix_by": 94,
                            "exploited": False, "overdue": False}),
              f"the exposure is not what §9 says: {one}")


@case("88", "the version of an exposure is the version the deployment runs", wi="wi4")
def exposure_version(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "1.5.0"), 201)
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.5.0"}]), 200)
    ctx.expect(advisory(ctx, severity=50), 201)
    one = listed(ctx)[0]
    ctx.check(one.get("version") == "1.5.0", f"the version is not the one run: {one}")


@case("89", "fix_by is opened_day plus 7, 30, 90 or 180, by severity", wi="wi4")
def fix_by_table(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    for number, severity in enumerate((95, 90, 89, 70, 69, 40, 39, 0)):
        ctx.expect(advisory(ctx, advisory_id=f"A{number}", severity=severity), 201)
    got = {one["advisory_id"]: one["fix_by"] for one in listed(ctx)}
    for number, severity in enumerate((95, 90, 89, 70, 69, 40, 39, 0)):
        want = fix_by(0, severity)
        ctx.check(got.get(f"A{number}") == want,
                  f"the exposure of severity {severity} has fix_by {got.get(f'A{number}')}, "
                  f"expected {want}")


@case("1", "a deployment is exposed exactly while it runs the package inside a range",
      wi="wi4")
def exposure_follows_the_version(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "1.1.0"), 201)
    ctx.expect(release(ctx, "1.2.0"), 201)
    ctx.expect(release(ctx, "0.9.0"), 201)
    ctx.expect(advisory(ctx, introduced="1.0.0", fixed="1.2.0"), 201)

    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.check(len(listed(ctx)) == 1, "1.0.0 is inside the range, so there is an exposure")
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.1.0"}]), 200)
    ctx.check(len(listed(ctx)) == 1, "1.1.0 is inside the range, so there is an exposure")
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "1.2.0"}]), 200)
    ctx.check(len(listed(ctx)) == 0, "1.2.0 is outside the range, so there is no exposure")
    ctx.expect(scan(ctx, packages=[{"package": "libz", "version": "0.9.0"}]), 200)
    ctx.check(len(listed(ctx)) == 0, "0.9.0 is older than the range, so there is no exposure")


@case("12", "an exposure opens on the day it starts to hold and closes when it stops",
      wi="wi4")
def exposure_opens_and_closes(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "2.0.0"), 201)
    # The deployment already runs the affected version; the advisory opens the exposure.
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, day=3), 201)
    one = listed(ctx)[0]
    ctx.check(one.get("opened_day") == 3,
              f"the exposure did not open on the day of the publication: {one}")

    # A scan that changes what the deployment runs closes the exposure.
    ctx.expect(scan(ctx, day=5, packages=[{"package": "libz", "version": "2.0.0"}]), 200)
    ctx.check(len(listed(ctx)) == 0, "the exposure did not close: "
                                     f"{listed(ctx)}")

    # A scan that opens it again opens a new exposure.
    ctx.expect(scan(ctx, day=7, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    one = listed(ctx)[0]
    ctx.check(one.get("opened_day") == 7,
              f"the exposure did not open again on the day of the scan: {one}")


@case("13", "an exposure that closes and holds again is a new exposure", wi="wi4")
def exposure_reopens(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "2.0.0"), 201)
    ctx.expect(advisory(ctx, severity=50), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    first = listed(ctx)[0]
    ctx.check(subset(first, {"opened_day": 0, "fix_by": 90}), f"the first exposure: {first}")
    ctx.expect(scan(ctx, day=5, packages=[{"package": "libz", "version": "2.0.0"}]), 200)
    ctx.check(len(listed(ctx)) == 0, "the exposure did not close")
    ctx.expect(scan(ctx, day=7, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    second = listed(ctx)[0]
    ctx.check(subset(second, {"opened_day": 7, "fix_by": 97}),
              f"the second exposure is not a new one: {second}")


@case("9", "the fix-by day is set when the exposure opens and never changes", wi="wi4")
def fix_by_never_moves(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, severity=95), 201)
    one = listed(ctx)[0]
    ctx.check(subset(one, {"opened_day": 0, "fix_by": 7}), f"the exposure: {one}")
    # Days pass and the criticality changes: the fix-by day stays.
    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 3, "criticality": 1},
                             key=new_key()), 200)
    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 5, "criticality": 5},
                             key=new_key()), 200)
    one = listed(ctx)[0]
    ctx.check(subset(one, {"opened_day": 0, "fix_by": 7}),
              f"the fix-by day moved: {one}")


@case("90", "an exposure is exploited once the advisory has an exploited_day", wi="wi4")
def exposure_exploited(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, severity=50, day=0), 201)
    ctx.check(listed(ctx)[0].get("exploited") is False, "the exposure is exploited too early")
    ctx.expect(ctx.feed.post("/advisories/A1/exploited", {"day": 2}, key=new_key()), 200)
    ctx.check(listed(ctx)[0].get("exploited") is True,
              f"the exposure is not exploited: {listed(ctx)[0]}")


@case("91", "an exposure is overdue when the highest accepted day is greater than fix_by",
      wi="wi4")
def exposure_overdue(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, severity=95, day=0), 201)
    ctx.check(listed(ctx)[0].get("overdue") is False, "the exposure is overdue too early")
    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 7, "criticality": 3},
                             key=new_key()), 200)
    ctx.check(listed(ctx)[0].get("overdue") is False,
              f"the exposure is overdue on the fix-by day itself: {listed(ctx)[0]}")
    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 8, "criticality": 3},
                             key=new_key()), 200)
    ctx.check(listed(ctx)[0].get("overdue") is True,
              f"the exposure is not overdue: {listed(ctx)[0]}")


@case("2", "what a deployment runs is what its latest scan reported; nothing else changes it",
      wi="wi4")
def only_the_scan_changes_what_runs(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(release(ctx, "2.0.0"), 201)
    ctx.expect(scan(ctx, day=0, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, severity=50, day=0), 201)
    # A plan names an upgrade but changes nothing the deployment runs.
    ctx.expect(ctx.ops.post("/plans", {"day": 0, "slots": 1}, key=new_key()), 201)
    answer = ctx.ops.get("/deployments/d1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"deployment": {"packages": [{"package": "libz",
                                                                "version": "1.0.0"}]}}),
              f"the plan changed what the deployment runs: {answer.text[:300]}")
    # An advisory does not change it either.
    ctx.expect(advisory(ctx, advisory_id="A2", severity=90, day=0), 201)
    answer = ctx.ops.get("/deployments/d1")
    ctx.check(subset(answer.json, {"deployment": {"packages": [{"package": "libz",
                                                                "version": "1.0.0"}]}}),
              f"the advisory changed what the deployment runs: {answer.text[:300]}")
    # Only a scan does.
    ctx.expect(scan(ctx, day=1, packages=[{"package": "libz", "version": "2.0.0"}]), 200)
    answer = ctx.ops.get("/deployments/d1")
    ctx.check(subset(answer.json, {"deployment": {"packages": [{"package": "libz",
                                                                "version": "2.0.0"}]}}),
              f"the scan did not change what the deployment runs: {answer.text[:300]}")


@case("92", "GET /exposures answers {\"exposures\": [...], \"has_more\": bool}", wi="wi4")
def exposures_envelope(ctx):
    doc = exposures(ctx)
    ctx.check(isinstance(doc.get("exposures"), list), f"exposures is not a list: {doc}")
    ctx.check(isinstance(doc.get("has_more"), bool), f"has_more is not a bool: {doc}")


@case("93", "the open exposures are in deployment_id order, then advisory_id", wi="wi4")
def exposures_are_ordered(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    for identifier, deployment in (("A2", "d1"), ("A1", "d1"), ("B1", "d2")):
        ctx.expect(scan(ctx, deployment_id=deployment,
                        packages=[{"package": "libz", "version": "1.0.0"}]), 200)
        ctx.expect(advisory(ctx, advisory_id=identifier), 201)
    order = [(one["deployment_id"], one["advisory_id"]) for one in listed(ctx)]
    ctx.check(order == [("d1", "A1"), ("d1", "A2"), ("d2", "B1")],
              f"the exposures are not in order: {order}")


@case("37", "names and ids that give an order compare as strings, character by character",
      wi="wi4")
def ids_compare_as_strings(ctx):
    # 'Z' (90) comes before 'a' (97) in the character order, so dZ comes before da, and
    # a case-insensitive order would put da first.
    body = {
        "teams": [{"team_id": "t1", "token": "team-token-t1"}],
        "deployments": [{"deployment_id": "dZ", "team_id": "t1", "criticality": 3,
                         "windows": [0]},
                        {"deployment_id": "da", "team_id": "t1", "criticality": 3,
                         "windows": [0]}],
        "feed_token": "feed-token", "scanner_token": "scanner-token",
        "ops_token": "ops-token",
    }
    ctx.expect(ctx.ops.post("/_test/reset", body=body), 204)
    ctx.expect(release(ctx, "1.0.0"), 201)
    for deployment in ("dZ", "da"):
        ctx.expect(scan(ctx, deployment, packages=[{"package": "libz",
                                                    "version": "1.0.0"}]), 200)
    for identifier in ("A1", "a1"):
        ctx.expect(advisory(ctx, identifier), 201)
    order = [(one["deployment_id"], one["advisory_id"]) for one in listed(ctx)]
    ctx.check(order == [("dZ", "A1"), ("dZ", "a1"), ("da", "A1"), ("da", "a1")],
              f"the ids do not compare as strings: {order}")


@case("94", "a team sees only its own exposures, ops sees all", wi="wi4")
def team_sees_its_own(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    ctx.expect(scan(ctx, deployment_id="d1",
                    packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(scan(ctx, deployment_id="d2",
                    packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, advisory_id="A1"), 201)
    mine = [(one["deployment_id"], one["advisory_id"])
            for one in listed(ctx, ctx.team("t1"))]
    ctx.check(mine == [("d1", "A1")], f"the team sees {mine}")
    theirs = [(one["deployment_id"], one["advisory_id"])
              for one in listed(ctx, ctx.team("t2"))]
    ctx.check(theirs == [("d2", "A1")], f"the team sees {theirs}")
    every = [(one["deployment_id"], one["advisory_id"]) for one in listed(ctx)]
    ctx.check(every == [("d1", "A1"), ("d2", "A1")], f"ops sees {every}")


@case("95", "GET /exposures takes deployment_id, limit and after", wi="wi4")
def exposures_query(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    for identifier, deployment in (("A1", "d1"), ("A2", "d1"), ("B1", "d2")):
        ctx.expect(scan(ctx, deployment_id=deployment,
                        packages=[{"package": "libz", "version": "1.0.0"}]), 200)
        ctx.expect(advisory(ctx, advisory_id=identifier), 201)
    only = listed(ctx, query="?deployment_id=d1")
    ctx.check([one["advisory_id"] for one in only] == ["A1", "A2"],
              f"deployment_id did not filter: {only}")
    one = listed(ctx, query="?limit=1")
    ctx.check(len(one) == 1, f"limit=1 returned {len(one)} exposures")
    after = listed(ctx, query="?after=d1/A1")
    ctx.check([one["advisory_id"] for one in after] == ["A2", "B1"],
              f"after did not continue the list: {after}")


@case("96", "after continues the list with the exposures that sort after it", wi="wi4")
def after_continues(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    for identifier, deployment in (("A1", "d1"), ("A2", "d1"), ("B1", "d2")):
        ctx.expect(scan(ctx, deployment_id=deployment,
                        packages=[{"package": "libz", "version": "1.0.0"}]), 200)
        ctx.expect(advisory(ctx, advisory_id=identifier), 201)
    rest = listed(ctx, query="?after=d1/A2")
    ctx.check([(one["deployment_id"], one["advisory_id"]) for one in rest] == [("d2", "B1")],
              f"after=d1/A2 did not continue the list: {rest}")
    rest = listed(ctx, query="?after=d2/B1")
    ctx.check(rest == [], f"after the last exposure the list is not empty: {rest}")


@case("128", "has_more is true exactly when exposures sort after the ones returned",
      wi="wi4")
def has_more_is_exact(ctx):
    ctx.expect(release(ctx, "1.0.0"), 201)
    for identifier, deployment in (("A1", "d1"), ("A2", "d1"), ("B1", "d2")):
        ctx.expect(scan(ctx, deployment_id=deployment,
                        packages=[{"package": "libz", "version": "1.0.0"}]), 200)
        ctx.expect(advisory(ctx, advisory_id=identifier), 201)
    doc = exposures(ctx, query="?limit=1")
    ctx.check(doc["has_more"] is True, f"has_more is not true with two left: {doc}")
    doc = exposures(ctx, query="?limit=2")
    ctx.check(doc["has_more"] is True, f"has_more is not true with one left: {doc}")
    doc = exposures(ctx, query="?limit=3")
    ctx.check(doc["has_more"] is False, f"has_more is not false with none left: {doc}")
    doc = exposures(ctx, query="?after=d1/A2&limit=1")
    ctx.check(doc["has_more"] is False, f"has_more is not false at the end: {doc}")


@case("97", "an unknown deployment_id, or another team's, is 404 not_found", wi="wi4")
def exposures_unknown_deployment(ctx):
    answer = ctx.ops.get("/exposures?deployment_id=ghost")
    ctx.expect(answer, 404)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 404, "not_found")
    answer = ctx.team("t1").get("/exposures?deployment_id=d2")
    ctx.expect(answer, 404)
    ctx.expect(answer, 404, "not_found")


@case("98", "a limit outside its range or an after that is not two ids is 422", wi="wi4")
def exposures_bad_parameters(ctx):
    for query in ("?limit=0", "?limit=501", "?limit=-1", "?limit=abc",
                  "?after=d1", "?after=d1/A1/x", "?after=/", "?after=d1/"):
        answer = ctx.ops.get(f"/exposures{query}")
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)
    for query in ("?limit=1", "?limit=500", "?after=d1/A1", "?deployment_id=d1"):
        answer = ctx.ops.get(f"/exposures{query}")
        ctx.expect(answer, 200)
