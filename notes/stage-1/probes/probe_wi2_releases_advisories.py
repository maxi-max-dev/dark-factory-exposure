"""Acceptance probes for versions, ranges, releases and advisories.

Checklist lines: 29-34, 66-75, 134.
"""
from __future__ import annotations

from probe_lib import case, inside_range, new_key, subset, version

ADVISORY = {"advisory_id": "A1", "package": "libz",
            "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": 50, "likelihood": 100, "day": 0}


def publish(ctx, advisory_id="A1", day=0, **changes):
    body = dict(ADVISORY)
    body["advisory_id"] = advisory_id
    body["day"] = day
    body.update(changes)
    return ctx.feed.post("/advisories", body, key=new_key())


# --------------------------------------------------------------------------- §3 versions


@case("29", "a version is MAJOR.MINOR.PATCH, at most 9 digits, no leading zero", wi="wi2")
def version_shape(ctx):
    for good in ("0.0.0", "1.2.3", "0.10.0", "10.20.30", "999999999.0.0", "1.0.0"):
        answer = ctx.feed.post("/releases", {"package": "libz", "version": good, "day": 0},
                                key=new_key())
        ctx.expect(answer, 201)
    for bad in ("1.2", "1.2.3.4", "01.2.3", "1.02.3", "1.2.03", "1.2.3-rc1", "1.2.3 ",
                " 1.2.3", "-1.2.3", "1.2.-3", "1..3", "1.2.3a", "v1.2.3", "1.2.3\n", "",
                "1000000000.0.0", "1.2.3+build", "+1.2.3", "1.2.3\t"):
        answer = ctx.feed.post("/releases", {"package": "libz", "version": bad, "day": 0},
                                key=new_key())
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)


@case("31", "any other text where a version is expected is 422 validation_failed", wi="wi2")
def other_text_is_422(ctx):
    answer = ctx.feed.post("/releases", {"package": "libz", "version": "abc", "day": 0},
                            key=new_key())
    ctx.expect(answer, 422)
    ctx.expect(answer, 422, "validation_failed")

    answer = publish(ctx, ranges=[{"introduced": "x", "fixed": "1.0.0"}])
    ctx.expect(answer, 422)

    answer = publish(ctx, ranges=[{"introduced": "1.0.0", "fixed": "y"}])
    ctx.expect(answer, 422)


@case("31", "text where a version is expected in a scan is 422", wi="wi3")
def other_text_is_422_in_a_scan(ctx):
    answer = ctx.scanner.post("/deployments/d1/scans",
                               {"day": 0, "packages": [{"package": "libz",
                                                        "version": "1.2"}]},
                               key=new_key())
    ctx.expect(answer, 422)


@case("30", "versions compare component by component as numbers", wi="wi2")
def versions_compare_numerically(ctx):
    # 1.9.0 is older than 1.10.0, so this range is well formed and accepted.
    answer = publish(ctx, advisory_id="A1",
                     ranges=[{"introduced": "1.9.0", "fixed": "1.10.0"}])
    ctx.expect(answer, 201)
    # The other way round is not: 1.10.0 is older than 1.9.0, so introduced is not older.
    answer = publish(ctx, advisory_id="A2",
                     ranges=[{"introduced": "1.10.0", "fixed": "1.9.0"}])
    ctx.expect(answer, 422)


@case("30", "a released 1.10.0 is newer than 1.9.0", wi="wi5")
def newer_version_is_newer(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.9.0", "day": 0},
                              key=new_key()), 201)
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.10.0", "day": 0},
                              key=new_key()), 201)
    ctx.expect(ctx.scanner.post("/deployments/d1/scans",
                                {"day": 0, "packages": [{"package": "libz",
                                                         "version": "1.9.0"}]},
                                key=new_key()), 200)
    ctx.expect(publish(ctx, advisory_id="A1",
                       ranges=[{"introduced": "0.0.1", "fixed": "1.10.0"}]), 201)
    answer = ctx.ops.post("/plans", {"day": 0, "slots": 1}, key=new_key())
    ctx.expect(answer, 201)
    doc = answer.json or {}
    upgrades = (doc.get("plan") or {}).get("upgrades") or []
    ctx.check(upgrades and upgrades[0].get("version") == "1.10.0",
              f"the plan did not treat 1.10.0 as newer than 1.9.0: {answer.text[:300]}")


@case("32", "a range is exactly {\"introduced\": version or null, \"fixed\": version or null}",
      wi="wi2")
def range_shape(ctx):
    answer = publish(ctx, advisory_id="A1", ranges=[{"introduced": "1.0.0"}])
    ctx.expect(answer, 422)
    answer = publish(ctx, advisory_id="A1", ranges=[{"fixed": "1.0.0"}])
    ctx.expect(answer, 422)
    answer = publish(ctx, advisory_id="A1",
                     ranges=[{"introduced": "1.0.0", "fixed": "2.0.0", "extra": 1}])
    ctx.expect(answer, 422)
    answer = publish(ctx, advisory_id="A1", ranges=[{}])
    ctx.expect(answer, 422)
    answer = publish(ctx, advisory_id="A1", ranges=[{"introduced": None, "fixed": None}])
    ctx.expect(answer, 201)
    ctx.check(subset(answer.json, {"advisory": {"ranges": [{"introduced": None,
                                                            "fixed": None}]}}),
              f"the range was not echoed: {answer.text[:300]}")


@case("34", "when both bounds are versions, introduced is older than fixed", wi="wi2")
def introduced_must_be_older(ctx):
    answer = publish(ctx, advisory_id="A1",
                     ranges=[{"introduced": "2.0.0", "fixed": "1.0.0"}])
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)


@case("34", "introduced equal to fixed is refused: introduced must be older than fixed",
      wi="wi2")
def introduced_equal_to_fixed(ctx):
    answer = publish(ctx, advisory_id="A1", ranges=[{"introduced": "1.0.0", "fixed": "1.0.0"}])
    ctx.expect(answer, 422)
    ctx.expect_envelope(answer)


# --------------------------------------------------------------------------- §6 releases


@case("66", "POST /releases answers 201 with the release echoed", wi="wi2")
def release_is_echoed(ctx):
    answer = ctx.feed.post("/releases", {"package": "libz", "version": "1.2.0", "day": 4},
                            key=new_key())
    ctx.expect(answer, 201)
    ctx.check(subset(answer.json, {"release": {"package": "libz", "version": "1.2.0",
                                               "day": 4}}),
              f"the release was not echoed: {answer.text[:300]}")


@case("68", "releasing a package and version that are already released is 409 already_released",
      wi="wi2")
def release_twice(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.2.0", "day": 0},
                              key=new_key()), 201)
    answer = ctx.feed.post("/releases", {"package": "libz", "version": "1.2.0", "day": 1},
                            key=new_key())
    ctx.expect(answer, 409)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 409, "already_released")
    # The same version of another package is not a repeat.
    answer = ctx.feed.post("/releases", {"package": "liby", "version": "1.2.0", "day": 1},
                            key=new_key())
    ctx.expect(answer, 201)


@case("67", "a package exists once it has a release", wi="wi3")
def package_exists_after_a_release(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.2.0", "day": 0},
                              key=new_key()), 201)
    answer = ctx.scanner.post("/deployments/d1/scans",
                               {"day": 0, "packages": [{"package": "libz",
                                                        "version": "1.2.0"}]},
                               key=new_key())
    ctx.expect(answer, 200)


# --------------------------------------------------------------------------- §7 advisories


@case("69", "ranges hold 1 to 10, severity 0 to 100, likelihood 0 to 1000", wi="wi2")
def advisory_ranges_and_numbers(ctx):
    answer = publish(ctx, advisory_id="A1", ranges=[])
    ctx.expect(answer, 422)
    answer = publish(ctx, advisory_id="A1",
                     ranges=[{"introduced": None, "fixed": None}] * 10)
    ctx.expect(answer, 201)
    answer = publish(ctx, advisory_id="A2",
                     ranges=[{"introduced": None, "fixed": None}] * 11)
    ctx.expect(answer, 422)
    for bad in (-1, 101, "50", 50.5):
        answer = publish(ctx, advisory_id="A3", severity=bad)
        ctx.expect(answer, 422)
    for bad in (-1, 1001, "100", 100.5):
        answer = publish(ctx, advisory_id="A3", likelihood=bad)
        ctx.expect(answer, 422)
    for number, good in enumerate((0, 100)):
        answer = publish(ctx, advisory_id=f"A4-{number}", severity=good)
        ctx.expect(answer, 201)
    for number, good in enumerate((0, 1000)):
        answer = publish(ctx, advisory_id=f"A5-{number}", likelihood=good)
        ctx.expect(answer, 201)


@case("70", "the package of an advisory need not have a release yet", wi="wi2")
def advisory_without_a_release(ctx):
    answer = publish(ctx, advisory_id="A1", package="nosuchpackage")
    ctx.expect(answer, 201)
    ctx.check(subset(answer.json, {"advisory": {"package": "nosuchpackage"}}),
              f"the package was not echoed: {answer.text[:300]}")


@case("71", "a known advisory id is 409 already_exists", wi="wi2")
def advisory_twice(ctx):
    ctx.expect(publish(ctx, advisory_id="A1"), 201)
    answer = publish(ctx, advisory_id="A1")
    ctx.expect(answer, 409)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 409, "already_exists")


@case("72", "an accepted advisory answers 201 with published_day and exploited_day null",
      wi="wi2")
def advisory_shape(ctx):
    answer = publish(ctx, advisory_id="A1", day=3)
    ctx.expect(answer, 201)
    ctx.check(subset(answer.json, {"advisory": {"advisory_id": "A1", "package": "libz",
                                                 "ranges": [{"introduced": "1.0.0",
                                                             "fixed": "1.2.0"}],
                                                 "severity": 50, "likelihood": 100,
                                                 "published_day": 3, "exploited_day": None}}),
              f"the advisory was not echoed as §7 says: {answer.text[:300]}")


@case("73", "POST /advisories/{id}/exploited answers 200 with exploited_day", wi="wi2")
def flag_exploited(ctx):
    ctx.expect(publish(ctx, advisory_id="A1", day=3), 201)
    answer = ctx.feed.post("/advisories/A1/exploited", {"day": 9}, key=new_key())
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"advisory": {"advisory_id": "A1", "exploited_day": 9}}),
              f"the advisory was not echoed: {answer.text[:300]}")


@case("74", "an advisory already flagged is 409 already_exploited", wi="wi2")
def flag_exploited_twice(ctx):
    ctx.expect(publish(ctx, advisory_id="A1", day=3), 201)
    ctx.expect(ctx.feed.post("/advisories/A1/exploited", {"day": 9}, key=new_key()), 200)
    answer = ctx.feed.post("/advisories/A1/exploited", {"day": 10}, key=new_key())
    ctx.expect(answer, 409)
    ctx.expect_envelope(answer)
    ctx.expect(answer, 409, "already_exploited")


@case("75", "GET /advisories/{id} is for ops and returns the advisory", wi="wi2")
def read_advisory(ctx):
    ctx.expect(publish(ctx, advisory_id="A1", day=3), 201)
    answer = ctx.ops.get("/advisories/A1")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"advisory": {"advisory_id": "A1", "package": "libz",
                                                 "severity": 50, "likelihood": 100,
                                                 "published_day": 3, "exploited_day": None}}),
              f"the advisory was not echoed: {answer.text[:300]}")
    answer = ctx.ops.get("/advisories/ghost")
    ctx.expect(answer, 404)
    ctx.expect(answer, 404, "not_found")
    answer = ctx.team("t1").get("/advisories/A1")
    ctx.expect(answer, 403)
    ctx.expect(answer, 403, "forbidden")


@case("33", "a version is inside a range when introduced is null or v >= introduced, and "
             "fixed is null or v < fixed", wi="wi4")
def range_predicate(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                              key=new_key()), 201)
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.1.0", "day": 0},
                              key=new_key()), 201)
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.2.0", "day": 0},
                              key=new_key()), 201)
    ctx.expect(publish(ctx, advisory_id="A1",
                       ranges=[{"introduced": "1.0.0", "fixed": "1.2.0"}]), 201)

    def exposed(version_text):
        answer = ctx.scanner.post("/deployments/d1/scans",
                                   {"day": 0, "packages": [{"package": "libz",
                                                            "version": version_text}]},
                                   key=new_key())
        ctx.expect(answer, 200)
        listed = ctx.ops.get("/exposures").json or {}
        return bool(listed.get("exposures"))

    ctx.check(inside_range("1.0.0", "1.0.0", "1.2.0"), "the probe's own range helper is wrong")
    ctx.check(exposed("1.0.0"), "1.0.0 is introduced, so it is inside the range")
    ctx.check(exposed("1.1.0"), "1.1.0 is inside the range")
    ctx.check(not exposed("1.2.0"), "1.2.0 is the fixed version, so it is outside the range")

    # introduced null: every version is at least it.
    ctx.expect(publish(ctx, advisory_id="A2",
                       ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    ctx.check(any(one.get("advisory_id") == "A2" for one in answer.json["exposures"]),
              f"introduced null did not include 1.0.0: {answer.text[:300]}")

    # fixed null: every version is older than it.
    ctx.expect(publish(ctx, advisory_id="A3",
                       ranges=[{"introduced": None, "fixed": None}]), 201)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    ctx.check(any(one.get("advisory_id") == "A3" for one in answer.json["exposures"]),
              f"a range with no bounds did not include the version: {answer.text[:300]}")


@case("134", "an advisory for a package that no deployment runs creates no exposure",
      wi="wi4")
def advisory_for_an_unused_package(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                              key=new_key()), 201)
    ctx.expect(ctx.scanner.post("/deployments/d1/scans",
                                {"day": 0, "packages": [{"package": "libz",
                                                         "version": "1.0.0"}]},
                                key=new_key()), 200)
    ctx.expect(publish(ctx, advisory_id="A9", package="other",
                       ranges=[{"introduced": None, "fixed": None}]), 201)
    answer = ctx.ops.get("/exposures")
    ctx.expect(answer, 200)
    for one in answer.json["exposures"]:
        ctx.check(one.get("advisory_id") != "A9",
                  f"an advisory for an unused package made an exposure: {answer.text[:300]}")
