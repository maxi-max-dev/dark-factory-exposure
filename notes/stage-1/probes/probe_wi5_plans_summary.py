"""Acceptance probes for plans, the summary and the risk.

Checklist lines: 3-8, 85, 87, 89, 99-110, 135-136.
"""
from __future__ import annotations

from probe_lib import case, fix_by, inside_range, new_key, subset, version


def release(ctx, name, day=0):
    return ctx.feed.post("/releases", {"package": name, "version": "1.0.0", "day": day},
                          key=new_key())


def release_version(ctx, name, version_text, day=0):
    return ctx.feed.post("/releases", {"package": name, "version": version_text, "day": day},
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


def upgrades_of(answer):
    return (answer.json or {}).get("plan", {}).get("upgrades", []) or []


def open_exposures(ctx):
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    return (answer.json or {}).get("exposures") or []


def two_deployments(ctx):
    """A fleet where both deployments can be patched: libz and liby are released at
    1.0.0 and 2.0.0, and one advisory covers each of them."""
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "2.0.0"), 201)
    ctx.expect(release_version(ctx, "liby", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "liby", "2.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(scan(ctx, "d2", packages=[{"package": "liby", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz"), 201)
    ctx.expect(advisory(ctx, "A2", "liby"), 201)


# --------------------------------------------------------------------------- §10 plans


@case("28", "a day is in a deployment's windows when day mod 7 is one of them", wi="wi5")
def windows_are_a_mod_seven(ctx):
    two_deployments(ctx)
    # d1 patches on the days 0 and 3 of every week; d2 patches every day.
    for day, patched in ((0, True), (1, False), (3, True), (4, False), (7, True),
                         (8, False), (10, True), (11, False), (14, True)):
        answer = ctx.ops.post("/plans", {"day": day, "slots": 5}, key=new_key())
        ctx.expect(answer, 201)
        picked = {one["deployment_id"] for one in upgrades_of(answer)}
        ctx.check(("d1" in picked) == patched,
                  f"on day {day} (mod 7 == {day % 7}) d1 was "
                  f"{'patched' if 'd1' in picked else 'not patched'}, expected the opposite")
        ctx.check("d2" in picked, f"on day {day} d2, which patches every day, was not patched")


@case("99, 129", "POST /plans answers 201 with day, slots and the upgrades", wi="wi5")
def plan_shape(ctx):
    two_deployments(ctx)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 12}, key=new_key())
    ctx.expect(answer, 201)
    doc = answer.json or {}
    ctx.check(isinstance(doc.get("plan"), dict), f"there is no plan in {answer.text[:200]}")
    ctx.check(subset(doc, {"plan": {"day": 0, "slots": 12}}), f"the plan: {answer.text[:300]}")
    for one in doc["plan"].get("upgrades", []):
        ctx.check(all(name in one for name in ("deployment_id", "package", "version")),
                  f"an upgrade does not carry deployment_id, package and version: {one}")


@case("100", "slots is an integer from 0 to 1000", wi="wi5")
def slots_range(ctx):
    two_deployments(ctx)
    for bad in (-1, 1001, "5", 5.5, None):
        answer = ctx.ops.post("/plans", {"day": 0, "slots": bad}, key=new_key())
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 0}, key=new_key())
    ctx.expect(answer, 201)
    ctx.check(upgrades_of(answer) == [], f"slots 0 made upgrades: {answer.text[:300]}")
    answer = ctx.ops.post("/plans", {"day": 1, "slots": 1000}, key=new_key())
    ctx.expect(answer, 201)


@case("102", "there is one plan per day", wi="wi5")
def one_plan_per_day(ctx):
    two_deployments(ctx)
    ctx.expect(ctx.ops.post("/plans", {"day": 0, "slots": 1}, key=new_key()), 201)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 1}, key=new_key())
    ctx.expect(answer, 409)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 409, "already_planned")
    # Another day is fine.
    ctx.expect(ctx.ops.post("/plans", {"day": 1, "slots": 1}, key=new_key()), 201)


@case("3", "a plan upgrades only deployments whose windows include the plan's day", wi="wi5")
def plan_follows_the_windows(ctx):
    two_deployments(ctx)
    # d1 patches on the days 0 and 3, d2 every day.
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    picked = {one["deployment_id"] for one in upgrades_of(answer)}
    ctx.check(picked == {"d1", "d2"}, f"the plan did not patch both on day 0: {picked}")
    answer = ctx.ops.post("/plans", {"day": 1, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    picked = {one["deployment_id"] for one in upgrades_of(answer)}
    ctx.check(picked == {"d2"}, f"the plan patched a deployment on a day it does not: {picked}")
    answer = ctx.ops.post("/plans", {"day": 3, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    picked = {one["deployment_id"] for one in upgrades_of(answer)}
    ctx.check(picked == {"d1", "d2"}, f"the plan did not patch d1 on its patch day: {picked}")


@case("4", "a plan upgrades only packages the deployment runs", wi="wi5")
def plan_follows_the_packages(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "2.0.0"), 201)
    ctx.expect(release_version(ctx, "liby", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "liby", "2.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz"), 201)
    ctx.expect(advisory(ctx, "A2", "liby"), 201)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    for one in upgrades_of(answer):
        ctx.check(one["deployment_id"] == "d1" and one["package"] == "libz",
                  f"the plan upgraded a package the deployment does not run: {one}")
    # A deployment that runs nothing is never in a plan.
    ctx.expect(scan(ctx, "d2", packages=[]), 200)
    answer = ctx.ops.post("/plans", {"day": 1, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    for one in upgrades_of(answer):
        ctx.check(one["deployment_id"] != "d2",
                  f"the plan upgraded a deployment that runs nothing: {one}")


@case("5, 130", "a plan upgrades only to a released version newer than the one the deployment "
              "runs", wi="wi5")
def plan_upgrades_to_a_newer_release(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "2.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "0.9.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", introduced="0.0.1", fixed="2.0.0"), 201)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    for one in upgrades_of(answer):
        ctx.check(one["package"] == "libz", f"the plan upgraded another package: {one}")
        ctx.check(version(one["version"]) > version("1.0.0"),
                  f"the plan upgraded to a version that is not newer: {one}")
        ctx.check(one["version"] in ("2.0.0",),
                  f"the plan upgraded to a version that was not released: {one}")


@case("6", "a plan makes at most slots upgrades", wi="wi5")
def plan_respects_the_slots(ctx):
    two_deployments(ctx)
    # d1 patches on the days 0 and 3, d2 every day. The days keep rising so that no
    # day is planned twice.
    for day, slots, wanted in ((0, 0, 0), (1, 1, 1), (3, 2, 2), (7, 5, 2)):
        answer = ctx.ops.post("/plans", {"day": day, "slots": slots}, key=new_key())
        ctx.expect(answer, 201)
        got = len(upgrades_of(answer))
        ctx.check(got <= slots, f"the plan made {got} upgrades with {slots} slots")
        ctx.check(got == wanted,
                  f"the plan made {got} upgrades with {slots} slots on day {day}, "
                  f"expected {wanted}")


@case("7", "a plan makes at most one upgrade per deployment and package", wi="wi5")
def plan_one_upgrade_per_deployment_and_package(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "2.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    # Two advisories on the same package: two exposures, one upgrade.
    ctx.expect(advisory(ctx, "A1", "libz", introduced="0.0.1", fixed="2.0.0"), 201)
    ctx.expect(advisory(ctx, "A2", "libz", introduced="0.0.1", fixed="2.0.0"), 201)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 10}, key=new_key())
    ctx.expect(answer, 201)
    seen = set()
    for one in upgrades_of(answer):
        key = (one["deployment_id"], one["package"])
        ctx.check(key not in seen, f"the plan upgraded {key} twice: {upgrades_of(answer)}")
        seen.add(key)


@case("8", "a plan makes fewer than slots upgrades only when no further upgrade would "
            "close an open exposure", wi="wi5")
def plan_fills_the_slots(ctx):
    # No release is newer than what d1 runs, so no upgrade is allowed by rule 3 at all.
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", introduced="0.0.1", fixed="2.0.0"), 201)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    ctx.check(upgrades_of(answer) == [],
              f"the plan upgraded although no newer release exists: {upgrades_of(answer)}")

    # Now a release outside the range exists: an upgrade that closes the exposure is
    # allowed, so the plan may not leave the slots unused.
    ctx.expect(release_version(ctx, "libz", "2.0.0"), 201)
    answer = ctx.ops.post("/plans", {"day": 1, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    upgrades = upgrades_of(answer)
    ctx.check(len(upgrades) == 1,
              f"the plan did not upgrade although a version closes the exposure: {upgrades}")
    ctx.check(upgrades and upgrades[0].get("version") == "2.0.0",
              f"the plan did not upgrade to the release outside the range: {upgrades}")


@case("103", "an upgrade closes an exposure when the ranges do not contain the version",
      wi="wi5")
def upgrade_closes_the_exposure(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "2.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", introduced="0.0.1", fixed="2.0.0"), 201)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 1}, key=new_key())
    ctx.expect(answer, 201)
    upgrades = upgrades_of(answer)
    ctx.check(len(upgrades) == 1, f"the plan has no upgrade: {answer.text[:300]}")
    one = upgrades[0]
    ctx.check(not inside_range(one["version"], "0.0.1", "2.0.0"),
              f"the upgrade does not close the exposure: {one}")
    # The team carries the upgrade out and the scanner reports it.
    ctx.expect(scan(ctx, "d1", day=0, packages=[{"package": "libz",
                                                 "version": one["version"]}]), 200)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    ctx.check((answer.json or {}).get("exposures") == [],
              f"the exposure did not close: {answer.text[:300]}")


@case("104", "a plan changes nothing a deployment runs", wi="wi5")
def plan_changes_nothing(ctx):
    two_deployments(ctx)
    ctx.expect(ctx.ops.post("/plans", {"day": 0, "slots": 5}, key=new_key()), 201)
    for deployment, package in (("d1", "libz"), ("d2", "liby")):
        answer = ctx.ops.get(f"/deployments/{deployment}")
        ctx.expect(answer, 200)
        ctx.check(subset(answer.json, {"deployment": {"packages": [{"package": package,
                                                                    "version": "1.0.0"}]}}),
                  f"the plan changed what {deployment} runs: {answer.text[:300]}")


@case("101", "the plan follows rules 3 and 4 of §1", wi="wi5")
def plan_follows_the_rules(ctx):
    two_deployments(ctx)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 5}, key=new_key())
    ctx.expect(answer, 201)
    upgrades = upgrades_of(answer)
    ctx.check(len(upgrades) <= 5, f"the plan made more upgrades than slots: {upgrades}")
    for one in upgrades:
        running = {"d1": {"libz": "1.0.0"}, "d2": {"liby": "1.0.0"}}
        deployment = one["deployment_id"]
        ctx.check(one["package"] in running.get(deployment, {}),
                  f"the plan upgraded a package the deployment does not run: {one}")
        ctx.check(version(one["version"]) > version(running[deployment][one["package"]]),
                  f"the plan upgraded to a version that is not newer: {one}")
        ctx.check(deployment == "d1" or deployment == "d2",
                  f"the plan upgraded a deployment that does not exist: {one}")
    # Rule 3: the windows of the plan's day.
    for one in upgrades:
        windows = {"d1": [0, 3], "d2": [0, 1, 2, 3, 4, 5, 6]}[one["deployment_id"]]
        ctx.check(0 % 7 in windows, f"the plan upgraded outside the windows: {one}")
    # Rule 4: the plan may not leave an exposure that a release would close.
    ctx.check(len(upgrades) == 2,
              f"the plan left an upgrade that would close an exposure: {upgrades}")


# --------------------------------------------------------------------------- §11 risk


@case("107", "GET /summary answers day, open_exposures, overdue, exploited_open and risk",
      wi="wi5")
def summary_shape(ctx):
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    doc = answer.json or {}
    for name in ("day", "open_exposures", "overdue", "exploited_open", "risk"):
        ctx.check(name in doc, f"the summary has the keys {sorted(doc)}, not a {name!r}")


@case("105", "the weight of an open exposure is criticality x severity x the factors",
      wi="wi5")
def weight_formula(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", severity=50), 201)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"day": 0, "open_exposures": 1, "overdue": 0,
                                   "exploited_open": 0, "risk": 150}),
              f"the summary is not what the formula says: {answer.text[:300]}")
    # Another severity gives another weight.
    ctx.expect(advisory(ctx, "A2", "libz", severity=90), 201)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"open_exposures": 2, "risk": 150 + 270}),
              f"the summary is not what the formula says: {answer.text[:300]}")


@case("106", "the weight uses the criticality the deployment has on the day", wi="wi5")
def weight_uses_the_criticality(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", severity=50), 201)
    answer = ctx.ops.get("/summary")
    ctx.check(subset(answer.json, {"risk": 150}), f"the risk is not 150: {answer.text[:300]}")
    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 1, "criticality": 5},
                             key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.check(subset(answer.json, {"day": 1, "risk": 250}),
              f"the risk did not use the new criticality: {answer.text[:300]}")


@case("135", "the exploited factor applies from the exploited_day on and the overdue "
             "factor only strictly after the fix-by day", wi="wi5")
def weight_factors(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", severity=95), 201)      # fix_by = 0 + 7
    answer = ctx.ops.get("/summary")
    ctx.check(subset(answer.json, {"day": 0, "risk": 3 * 95}),
              f"the risk is not 3 x 95: {answer.text[:300]}")

    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 4, "criticality": 3},
                             key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.check(subset(answer.json, {"day": 4, "risk": 3 * 95}),
              f"the risk changed before the exploited day: {answer.text[:300]}")

    ctx.expect(ctx.feed.post("/advisories/A1/exploited", {"day": 5}, key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.check(subset(answer.json, {"day": 5, "risk": 3 * 95 * 10, "exploited_open": 1}),
              f"the exploited factor was not applied on the exploited day: "
              f"{answer.text[:300]}")

    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 7, "criticality": 3},
                             key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.check(subset(answer.json, {"day": 7, "risk": 3 * 95 * 10, "overdue": 0}),
              f"the overdue factor was applied on the fix-by day: {answer.text[:300]}")

    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 8, "criticality": 3},
                             key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.check(subset(answer.json, {"day": 8, "risk": 3 * 95 * 10 * 5, "overdue": 1}),
              f"the overdue factor was not applied after the fix-by day: "
              f"{answer.text[:300]}")


@case("136", "overdue and the overdue factor use the same comparison", wi="wi5")
def overdue_uses_the_same_comparison(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", severity=39), 201)      # fix_by = 0 + 180
    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 180, "criticality": 3},
                             key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"day": 180, "overdue": 0}),
              f"the exposure is overdue on the fix-by day itself: {answer.text[:300]}")
    ctx.expect(ctx.ops.post("/deployments/d1/changes", {"day": 181, "criticality": 3},
                             key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"day": 181, "overdue": 1}),
              f"the exposure is not overdue after the fix-by day: {answer.text[:300]}")
    ctx.check(subset(answer.json, {"risk": 3 * 39 * 5}),
              f"the overdue factor was not applied: {answer.text[:300]}")


@case("108", "exploited_open counts the open exposures that are exploited", wi="wi5")
def exploited_open(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(scan(ctx, "d2", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", severity=50), 201)
    ctx.expect(advisory(ctx, "A2", "libz", severity=50), 201)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"open_exposures": 2, "exploited_open": 0}),
              f"the summary: {answer.text[:300]}")
    ctx.expect(ctx.feed.post("/advisories/A1/exploited", {"day": 1}, key=new_key()), 200)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"open_exposures": 2, "exploited_open": 1}),
              f"the summary: {answer.text[:300]}")


@case("109", "risk is the sum of the weights of the open exposures", wi="wi5")
def risk_is_the_sum(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(scan(ctx, "d2", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", severity=50), 201)
    ctx.expect(advisory(ctx, "A2", "libz", severity=90), 201)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    want = 3 * 50 + 5 * 90
    ctx.check(subset(answer.json, {"open_exposures": 2, "risk": want}),
              f"the risk is not {want}: {answer.text[:300]}")


@case("101", "the version a plan aims at, and the exposure it would open (an observation)",
      wi="wi5", kind="INFERRED")
def plan_target_and_the_exposure_it_opens(ctx):
    # A1 covers 1.0.0 and is closed by 2.0.0 or by 3.0.0; A2 covers 2.0.0. A target of
    # 2.0.0 closes A1 and opens A2 on the same day; a target of 3.0.0 closes A1 and
    # opens nothing. Which one a plan aims at is the service's decision, so this probe
    # only reports it.
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "2.0.0"), 201)
    ctx.expect(release_version(ctx, "libz", "3.0.0"), 201)
    ctx.expect(scan(ctx, "d1", packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", introduced="0.0.1", fixed="2.0.0"), 201)
    ctx.expect(advisory(ctx, "A2", "libz", introduced="2.0.0", fixed="3.0.0"), 201)

    answer = ctx.ops.post("/plans", {"day": 0, "slots": 1}, key=new_key())
    ctx.expect(answer, 201)
    upgrades = upgrades_of(answer)
    target = upgrades[0]["version"] if upgrades else None
    opens = target is not None and inside_range(target, "2.0.0", "3.0.0")
    ctx.note(f"the plan upgrades to {target}: it closes A1 and "
             f"{'opens an exposure to A2 as well' if opens else 'opens no other exposure'}")
    if target:
        ctx.expect(scan(ctx, "d1", day=0,
                        packages=[{"package": "libz", "version": target}]), 200)
        rows = [(one.get("advisory_id"), one.get("version")) for one in open_exposures(ctx)]
        ctx.note(f"after the upgrade the open exposures are {rows}")


@case("89", "the fix-by day of an exposure is the day it opened plus the severity's time",
      wi="wi5")
def fix_by_of_an_open_exposure(ctx):
    ctx.expect(release_version(ctx, "libz", "1.0.0"), 201)
    ctx.expect(scan(ctx, "d1", day=4, packages=[{"package": "libz", "version": "1.0.0"}]), 200)
    ctx.expect(advisory(ctx, "A1", "libz", severity=95, day=4), 201)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    one = (answer.json or {})["exposures"][0]
    ctx.check(one["fix_by"] == fix_by(4, 95),
              f"the fix-by day is {one.get('fix_by')}, expected {fix_by(4, 95)}")
