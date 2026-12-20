"""Acceptance probes for the retry machinery of spec §12.

Checklist lines: 111, 113, 114, 115, 116, and the place of the repeated key in the
order of §4.
"""
from __future__ import annotations

from probe_lib import case, new_key, subset

# The seven endpoints of §12, split by the work item that brings each one.
SEVEN = [
    ("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "feed"),
    ("/advisories", {"advisory_id": "A1", "package": "libz",
                      "ranges": [{"introduced": None, "fixed": None}],
                      "severity": 50, "likelihood": 100, "day": 0}, "feed"),
    ("/advisories/A1/exploited", {"day": 0}, "feed"),
    ("/tokens", {"team_id": "t1", "token": "a-fresh-token", "day": 0}, "ops"),
]
SEVEN_WITH_SCANS = [
    ("/deployments/d1/scans", {"day": 0, "packages": []}, "scanner"),
    ("/deployments/d1/changes", {"day": 0, "criticality": 2}, "ops"),
]
SEVEN_WITH_PLANS = [
    ("/plans", {"day": 0, "slots": 1}, "ops"),
]


def client_for(ctx, role):
    return {"feed": ctx.feed, "scanner": ctx.scanner, "ops": ctx.ops}[role]


@case("113, 114", "a refusal before the key is consulted is not remembered", wi="wi2")
def a_refusal_before_the_key_is_not_remembered(ctx):
    """§4 checks the body before the key, so a refusal there leaves nothing under the
    key and the key is free for the next request."""
    key = new_key()
    first = ctx.feed.post("/releases", {"package": "libz"}, key=key)
    ctx.expect(first, 422)
    ctx.expect_envelope(first)
    # The same key with a body that is valid is a new request, not a reuse.
    second = ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                            key=key)
    ctx.expect(second, 201)


@case("113", "the same body in another key order, or with other spacing, is the same body",
      wi="wi2")
def the_same_body_in_another_order(ctx):
    key = new_key()
    first = ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                          key=key)
    ctx.expect(first, 201)
    # The keys in another order: the same body, so the first answer again. A fresh
    # request would be refused, because the release exists.
    again = ctx.feed.post("/releases", {"day": 0, "version": "1.0.0", "package": "libz"},
                           key=key)
    ctx.expect(again, 201)
    ctx.check(again.text == first.text,
              f"the second answer is not the first one: {first.text[:200]} vs "
              f"{again.text[:200]}")
    # The same body with other spacing: still the same body.
    spaced = ctx.feed.post_raw("/releases",
                               b'{"package": "libz",  "version": "1.0.0", "day": 0}',
                               key=key)
    ctx.expect(spaced, 201)
    ctx.check(spaced.text == first.text,
              f"the third answer is not the first one: {first.text[:200]} vs "
              f"{spaced.text[:200]}")


def key_is_required(ctx, endpoints):
    """Every one of these endpoints refuses a request without a usable key.

    The ids in the path are checked before the key (§4), so the advisory the exploited
    endpoint names has to exist before the key is asked about.
    """
    if any(path.startswith("/advisories/") for path, _body, _role in endpoints):
        ctx.expect(ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                                 "ranges": [{"introduced": None,
                                                             "fixed": None}],
                                                 "severity": 50, "likelihood": 100,
                                                 "day": 0}, key=new_key()), 201)
    for path, body, role in endpoints:
        client = client_for(ctx, role)
        answer = client.post(path, body)
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)
        answer = client.post(path, body, key="")
        ctx.expect(answer, 422)
        answer = client.post(path, body, key="k" * 201)
        ctx.expect(answer, 422)


@case("111", "the endpoints of §12 that exist now need an Idempotency-Key of 1 to 200 "
             "characters", wi="wi2")
def idempotency_key_required(ctx):
    key_is_required(ctx, SEVEN)
    # One character and 200 characters are allowed.
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                              key="k"), 201)
    ctx.expect(ctx.feed.post("/releases", {"package": "liby", "version": "1.0.0", "day": 0},
                              key="k" * 200), 201)


@case("111", "the endpoints of §12 that come with WI-3 need an Idempotency-Key", wi="wi3")
def idempotency_key_required_for_scans(ctx):
    key_is_required(ctx, SEVEN_WITH_SCANS)


@case("111", "the endpoints of §12 that come with WI-5 need an Idempotency-Key", wi="wi5")
def idempotency_key_required_for_plans(ctx):
    key_is_required(ctx, SEVEN_WITH_PLANS)


@case("113", "the same key with the same body answers the first response again", wi="wi2")
def same_key_same_body(ctx):
    body = {"package": "countpkg", "version": "7.7.7", "day": 0}
    key = new_key()
    first = ctx.feed.post("/releases", body, key=key)
    ctx.expect(first, 201)
    second = ctx.feed.post("/releases", body, key=key)
    ctx.expect(second, 201)
    ctx.check(second.text == first.text,
              f"the second answer is not the first one: {first.text[:200]} vs {second.text[:200]}")
    # And there is one release: a fresh key for the same package and version is refused.
    third = ctx.feed.post("/releases", body, key=new_key())
    ctx.expect(third, 409)
    ctx.expect(third, 409, "already_released")


@case("114", "a first answer that was a refusal is answered again the same way", wi="wi2")
def a_refusal_is_remembered(ctx):
    """A refusal from the state is remembered: the release that is already out."""
    body = {"package": "libz", "version": "1.0.0", "day": 0}
    key = new_key()
    ctx.expect(ctx.feed.post("/releases", body, key=new_key()), 201)
    first = ctx.feed.post("/releases", body, key=key)
    ctx.expect(first, 409)
    ctx.expect(first, 409, "already_released")
    second = ctx.feed.post("/releases", body, key=key)
    ctx.expect(second, 409)
    ctx.check(second.text == first.text,
              f"the second answer is not the first one: {first.text[:200]} vs {second.text[:200]}")


@case("114", "a refusal from the state is remembered, on a scan", wi="wi3")
def a_refusal_is_remembered_on_a_scan(ctx):
    body = {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]}
    key = new_key()
    first = ctx.scanner.post("/deployments/d1/scans", body, key=key)
    ctx.expect(first, 409)
    ctx.expect(first, 409, "unknown_release")
    # Now the release exists: the remembered answer is still the first one.
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                              key=new_key()), 201)
    second = ctx.scanner.post("/deployments/d1/scans", body, key=key)
    ctx.expect(second, 409)
    ctx.check(second.text == first.text,
              f"the second answer is not the first one: {first.text[:200]} vs {second.text[:200]}")


@case("115", "the same key with a different body or on a different path is 409 "
             "idempotency_key_reuse", wi="wi2")
def key_reuse(ctx):
    key = new_key()
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                              key=key), 201)
    other = ctx.feed.post("/releases", {"package": "libz", "version": "2.0.0", "day": 0},
                           key=key)
    ctx.expect(other, 409)
    ctx.expect_envelope(other)
    ctx.expect(other, 409, "idempotency_key_reuse")
    another = ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                            "ranges": [{"introduced": None, "fixed": None}],
                                            "severity": 50, "likelihood": 100, "day": 0},
                            key=key)
    ctx.expect(another, 409)
    ctx.expect(another, 409, "idempotency_key_reuse")


@case("116", "a repeat is recognised before the stale_time check", wi="wi2")
def repeat_before_stale(ctx):
    key = new_key()
    first = ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 10},
                           key=key)
    ctx.expect(first, 201)
    ctx.expect(ctx.feed.post("/releases", {"package": "liby", "version": "1.0.0", "day": 20},
                              key=new_key()), 201)
    again = ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 10},
                           key=key)
    ctx.expect(again, 201)
    ctx.check(again.text == first.text,
              f"the answer is not the first one: {first.text[:200]} vs {again.text[:200]}")


@case("43", "the repeated key is checked before the day and before the state", wi="wi2")
def key_before_day_and_state(ctx):
    key = new_key()
    body = {"package": "libz", "version": "1.0.0", "day": 0}
    first = ctx.feed.post("/releases", body, key=key)
    ctx.expect(first, 201)
    # The day moves on, so the body of the first request is stale now.
    ctx.expect(ctx.feed.post("/releases", {"package": "liby", "version": "1.0.0", "day": 20},
                              key=new_key()), 201)
    # The repeat is still the first answer, not a stale_time.
    again = ctx.feed.post("/releases", body, key=key)
    ctx.expect(again, 201)
    ctx.check(again.text == first.text,
              f"the answer is not the first one: {first.text[:200]} vs {again.text[:200]}")

    # The same for the state: a request refused because of the state keeps its answer
    # even when the state has changed since.
    other = new_key()
    release = {"package": "libz", "version": "5.0.0", "day": 20}
    ctx.expect(ctx.feed.post("/releases", release, key=new_key()), 201)
    refused = ctx.feed.post("/releases", release, key=other)
    ctx.expect(refused, 409)
    ctx.expect(refused, 409, "already_released")
    ctx.expect(ctx.feed.post("/releases", {"package": "liby", "version": "5.0.0", "day": 21},
                              key=new_key()), 201)
    again = ctx.feed.post("/releases", release, key=other)
    ctx.expect(again, 409)
    ctx.check(again.text == refused.text,
              f"the answer is not the first one: {refused.text[:200]} vs {again.text[:200]}")


