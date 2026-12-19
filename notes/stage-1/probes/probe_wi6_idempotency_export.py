"""Acceptance probes for state transfer (spec §13).

Checklist lines: 118, 119, 120, 121.
"""
from __future__ import annotations

from probe_lib import case, new_key, subset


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
