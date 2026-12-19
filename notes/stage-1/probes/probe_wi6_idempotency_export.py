"""Acceptance probes for retries, state transfer and the order of the checks.

Checklist lines: 111-121, and the place of the repeated key in the order of §4.
"""
from __future__ import annotations

from probe_lib import case, new_key, subset

SEVEN = [
    ("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "feed"),
    ("/advisories", {"advisory_id": "A1", "package": "libz",
                      "ranges": [{"introduced": None, "fixed": None}],
                      "severity": 50, "likelihood": 100, "day": 0}, "feed"),
    ("/advisories/A1/exploited", {"day": 0}, "feed"),
    ("/deployments/d1/scans", {"day": 0, "packages": []}, "scanner"),
    ("/deployments/d1/changes", {"day": 0, "criticality": 2}, "ops"),
    ("/tokens", {"team_id": "t1", "token": "a-fresh-token", "day": 0}, "ops"),
    ("/plans", {"day": 0, "slots": 1}, "ops"),
]


def client_for(ctx, role):
    return {"feed": ctx.feed, "scanner": ctx.scanner, "ops": ctx.ops}[role]


@case("111", "the seven endpoints need an Idempotency-Key of 1 to 200 characters", wi="wi6")
def idempotency_key_required(ctx):
    for path, body, role in SEVEN:
        client = client_for(ctx, role)
        answer = client.post(path, body)
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)
        answer = client.post(path, body, key="")
        ctx.expect(answer, 422)
        answer = client.post(path, body, key="k" * 201)
        ctx.expect(answer, 422)
    # One character and 200 characters are allowed.
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0},
                              key="k"), 201)
    ctx.expect(ctx.feed.post("/releases", {"package": "liby", "version": "1.0.0", "day": 0},
                              key="k" * 200), 201)


@case("113", "the same key with the same body answers the first response again", wi="wi6")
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


@case("114", "a first answer that was a refusal is answered again the same way", wi="wi6")
def a_refusal_is_remembered(ctx):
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
             "idempotency_key_reuse", wi="wi6")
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


@case("112", "a key belongs to the caller, not to its token", wi="wi6")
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
    # Another caller does not share the key.
    other = ctx.ops.post("/releases", {"package": "liby", "version": "1.0.0", "day": 0},
                          key=key)
    ctx.expect(other, 201)


@case("116", "a repeat is recognised before the stale_time check", wi="wi6")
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


@case("43", "the repeated key is checked before the day and before the state", wi="wi6")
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
    scan = {"day": 20, "packages": [{"package": "libz", "version": "5.0.0"}]}
    refused = ctx.scanner.post("/deployments/d1/scans", scan, key=other)
    ctx.expect(refused, 409)
    ctx.expect(refused, 409, "unknown_release")
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "5.0.0", "day": 20},
                              key=new_key()), 201)
    again = ctx.scanner.post("/deployments/d1/scans", scan, key=other)
    ctx.expect(again, 409)
    ctx.check(again.text == refused.text,
              f"the answer is not the first one: {refused.text[:200]} vs {again.text[:200]}")


@case("118", "GET /_test/export holds the teams, deployments, tokens and the rest",
      wi="wi6")
def export_holds_the_state(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 3},
                              key=new_key()), 201)
    ctx.expect(ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                             "ranges": [{"introduced": None, "fixed": None}],
                                             "severity": 50, "likelihood": 100, "day": 3},
                              key=new_key()), 201)
    ctx.expect(ctx.ops.post("/tokens", {"team_id": "t1", "token": "a-brand-new-token",
                                        "day": 3}, key=new_key()), 200)
    answer = ctx.ops.get("/_test/export")
    ctx.expect(answer, 200)
    document = answer.json
    ctx.check(isinstance(document, dict), f"the export is not a JSON object: {answer.text[:200]}")
    text = answer.text
    for wanted in ("t1", "d1", "team-token-t1", "ops-token", "feed-token", "scanner-token",
                   "a-brand-new-token", "libz", "A1"):
        ctx.check(wanted in text, f"the export does not hold {wanted!r}: {text[:400]}")


@case("119", "a successful POST /_test/import answers 204", wi="wi6")
def import_answers_204(ctx):
    document = ctx.ops.get("/_test/export")
    ctx.expect(document, 200)
    answer = ctx.ops.post("/_test/import", document.json, timeout=10.0)
    ctx.expect(answer, 204)
    ctx.check(answer.text.strip() == "", f"a 204 carried a body: {answer.text[:200]}")


@case("120", "after an import the service behaves as the exporting one", wi="wi6")
def import_restores_the_service(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 3},
                              key=new_key()), 201)
    ctx.expect(ctx.feed.post("/advisories", {"advisory_id": "A1", "package": "libz",
                                             "ranges": [{"introduced": "0.0.1",
                                                         "fixed": "2.0.0"}],
                                             "severity": 50, "likelihood": 100, "day": 3},
                              key=new_key()), 201)
    ctx.expect(ctx.scanner.post("/deployments/d1/scans",
                                {"day": 3, "packages": [{"package": "libz",
                                                         "version": "1.0.0"}]},
                                key=new_key()), 200)
    ctx.expect(ctx.ops.post("/plans", {"day": 4, "slots": 1}, key=new_key()), 201)
    key = new_key()
    ctx.expect(ctx.feed.post("/releases", {"package": "liby", "version": "1.0.0", "day": 4},
                              key=key), 201)

    before_summary = ctx.ops.get("/summary")
    ctx.expect(before_summary, 200)
    before_exposures = ctx.ops.get("/exposures")
    ctx.expect(before_exposures, 200)
    before_deployment = ctx.ops.get("/deployments/d1")
    ctx.expect(before_deployment, 200)

    document = ctx.ops.get("/_test/export")
    ctx.expect(document, 200)

    # Wipe the service and put the document back.
    ctx.expect(ctx.reset(), 204)
    answer = ctx.ops.get("/summary")
    ctx.expect(answer, 200)
    ctx.check(subset(answer.json, {"day": 0, "open_exposures": 0}),
              f"the reset did not wipe the service: {answer.text[:200]}")

    answer = ctx.ops.post("/_test/import", document.json, timeout=10.0)
    ctx.expect(answer, 204)

    after_summary = ctx.ops.get("/summary")
    ctx.expect(after_summary, 200)
    ctx.check(after_summary.text == before_summary.text,
              f"the summary is not the one of the exporting service: "
              f"{before_summary.text[:200]} vs {after_summary.text[:200]}")
    after_exposures = ctx.ops.get("/exposures")
    ctx.expect(after_exposures, 200)
    ctx.check(after_exposures.text == before_exposures.text,
              f"the exposures are not the ones of the exporting service: "
              f"{before_exposures.text[:200]} vs {after_exposures.text[:200]}")
    after_deployment = ctx.ops.get("/deployments/d1")
    ctx.expect(after_deployment, 200)
    ctx.check(after_deployment.text == before_deployment.text,
              f"the deployment is not the one of the exporting service: "
              f"{before_deployment.text[:200]} vs {after_deployment.text[:200]}")
    # The completed responses of §12 came back too.
    again = ctx.feed.post("/releases", {"package": "liby", "version": "1.0.0", "day": 4},
                           key=key)
    ctx.expect(again, 201)


@case("121", "an import of a document the service did not produce is 422 and changes nothing",
      wi="wi6")
def import_of_a_foreign_document(ctx):
    ctx.expect(ctx.feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 3},
                              key=new_key()), 201)
    before = ctx.ops.get("/summary")
    ctx.expect(before, 200)

    for document in ({"nonsense": True},
                     {"teams": []},
                     [],
                     "not a document"):
        answer = ctx.ops.post("/_test/import", document, timeout=10.0)
        ctx.expect(answer, 422)
        ctx.expect_envelope(answer)

    after = ctx.ops.get("/summary")
    ctx.expect(after, 200)
    ctx.check(after.text == before.text,
              f"a refused import changed the service: {before.text[:200]} vs "
              f"{after.text[:200]}")
