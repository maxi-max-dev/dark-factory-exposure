# Exposure — Stage 1 work items

Six work items, in dependency order. Each is one handoff to @builder and one independent
review by @reviewer. A work item is accepted only when @reviewer reports it passes, names
the commit revision it checked, and lists the checklist lines it verified.

Stage folder: `/Users/max/code/band-work/result/stage-1/`
Result repository: `/Users/max/code/band-work/result/`
Checklist: `/Users/max/code/band-work/result/notes/stage-1/checklist.md`
The lead's decisions: `/Users/max/code/band-work/result/notes/stage-1/lead-decisions.md`

> **Revised after WI-1.** Two changes, recorded as D9 in `lead-decisions.md`:
> **WI-2 now carries the retry machinery of §12**, because §12 is a rule about the
> endpoints the earlier work items build and cannot be separated from them; and **WI-1
> reached `GET /deployments/{deployment_id}` and `POST /tokens`**, which the list below
> originally gave to WI-3, so WI-3 finishes `POST /tokens` and adds the scans and the
> changes.

## The service, in one paragraph

One HTTP service, stage-1 folder, own `Dockerfile`, own `RUN.md`, own source. Python 3.12
standard library only is the house style for this track: no package installs, no outbound
network at run time, fast start, and no dependency that a judge host might lack. The
container is started with `-e PORT=<port>` and a published port; `GET /health` must answer
`200` within 60 s. State lives on disk in a volume-ish path inside the container so it
survives a restart of the container, including a kill with no chance to shut down. Storage
choice is the builder's; durability and correctness of the answers are not.

Every response the service has sent must stay true after a restart (§2, line 23). The
simplest way to get that is to make every accepted state change durable *before* the
response is written, and to make reads serve what was committed.

## The shape of the work

Do not build the whole service in one go and then split it. Build WI-1 first, get it
committed and reviewed, then WI-2 on top of it. Each work item ends with a commit whose
message names the work item and the checklist lines it covers, and a handoff message to
@reviewer and @lead.

The shipped checks are a sample, not the list of what is graded
(`challenges/exposure/test/stage_1/test_sample.py`). Read
`challenges/exposure/test/world_1.py` for the wire format and for how the world checks
the service day by day — it is the reference arithmetic for the spec. Build to the spec in
`notes/stage-1/checklist.md`, not to the sample test.

---

## WI-1 — Foundation: service, delivery, days, validation, callers, reset

**Checklist lines:** 10, 14-22, 24-28, 38-54, 123-127, 133. **Delivered in `accb297`.**

Builds: the HTTP server, `GET /health`, the error envelope, the validation layer, the day
and `stale_time` rules, the bearer-token model with the four roles, `POST /_test/reset`,
the `Dockerfile` and the `RUN.md`. It also reached `GET /deployments/{deployment_id}` and
`POST /tokens`, because WI-1 owns the day rules, the check order, the ids in a path and
the caller model, and needs an endpoint that carries a `day`, a path id and a role for any
of those lines to have a surface.

Must be true when it is done:

- `GET /health` → `200`, no token needed, answered once ready.
- Every error is `{"error": {"code": ..., "message": ...}}` with the status the spec names.
- A missing or unknown token → `401 unauthenticated`; a known token without the right →
  `403 forbidden`; an unknown id in a path → `404 not_found`; a bad body, missing field,
  wrong type, out-of-range value or unknown field → `422 validation_failed`.
- The check order holds: token → permission → path ids → body → repeated key → `stale_time`
  → state.
- `day` is taken from the request, never from the clock. A day below the highest accepted
  day → `409 stale_time`, changing nothing. Only a `200`/`201` raises the highest accepted
  day.
- `POST /_test/reset` replaces all state, answers `204`, and refuses an invalid body with
  `422` without changing anything. After a reset the highest accepted day is 0.
- The image builds and starts with `-e PORT=<port>`, serves `/health` inside 60 s, and needs
  no outbound network.

## WI-2 — Versions, ranges, releases, advisories, and the retry machinery

**Checklist lines:** 29-34, 66-75, 111, 113-116, 125, 134, and 43 (the repeated key is
checked before the day and before the state).

Builds: the version parser and comparison, the range predicate, `POST /releases`,
`POST /advisories`, `POST /advisories/{id}/exploited`, `GET /advisories/{id}`, **and the
retry machinery of §12 that those endpoints require**.

The retry machinery comes with this work item because §12 is a rule about these
endpoints: the moment `POST /releases` and `POST /advisories` exist, they must refuse a
request that carries no `Idempotency-Key`, and `POST /tokens`, which WI-1 built, must
refuse one too. It is built once, generally, so that WI-3 and WI-5 get it by using it.

Must be true when it is done:

- A version is three non-negative integers of at most 9 digits, no leading zero, dot
  separated; anything else where a version is expected → `422 validation_failed`.
- Versions compare numerically per component, so `1.10.0` is newer than `1.9.0`.
- A range is `{"introduced": v|null, "fixed": v|null}`; `v` is inside it when
  `introduced` is null or `v >= introduced` and `fixed` is null or `v < fixed`. When both
  bounds are versions, `introduced` must be older than `fixed` — **equal is also
  `422`**, because §3 says "introduced is older than fixed".
- `POST /releases` → `201` with the release echoed; a repeat of the same package+version →
  `409 already_released`.
- `POST /advisories` → `201` with `published_day` and `exploited_day: null`; a known
  `advisory_id` → `409 already_exists`; 1–10 ranges; severity 0–100; likelihood 0–1,000.
  The package need not have a release yet.
- `POST /advisories/{id}/exploited` → `200`; a second flag → `409 already_exploited`.
- `GET /advisories/{id}` (ops) → `{"advisory": {...}}`; unknown id → `404 not_found`.
- The seven endpoints of §12 — and the ones built so far — require an `Idempotency-Key`
  of 1-200 characters; a missing or invalid one → `422 validation_failed`. Endpoints
  outside that list must not be refused for its absence.
- The same key with the same body returns the first response again — same status, same
  body — and changes nothing. That includes a first response that was a refusal.
- The same key with a different body, or on a different path → `409 idempotency_key_reuse`.
- A repeat is recognised *before* the `stale_time` check, so a retry of an earlier request
  still returns its original response even though its day is now stale.

## WI-3 — Deployments: scans, changes, and finishing `POST /tokens`

**Checklist lines:** 11, 25, 35-36, 55-65, 76-86, 112, 129, 131, 132.

Builds: `POST /deployments/{id}/scans`, `POST /deployments/{id}/changes`, and the rest of
`POST /tokens` — the `team_id` target, `token_taken`, and the rotation. `GET
/deployments/{id}` came with WI-1; this work item completes the deployment story around
it.

Must be true when it is done:

- A scan replaces everything the deployment runs; an empty list means it runs nothing.
- A package listed twice → `422 validation_failed`; a package+version that has not been
  released → `409 unknown_release`.
- `GET /deployments/{id}`: the owning team and ops may read it; another team gets `404`,
  never `403`. `packages` is in package order; `last_scan_day` is `null` before the first
  scan.
- A change carries `day` and at least one of `criticality` and `windows`; it changes the
  record from its day on, it changes the weights and the plans asked for after it, and it
  does not move the fix-by day of an exposure already open.
- `POST /tokens` (ops) answers `200 {"token": {"team_id", "day"}}` and does not repeat the
  token. The body names exactly one target — `team_id`, or `role`/`feed`/`scanner` — and
  `role` may only be `feed` or `scanner`; two targets or none → `422`. Unknown team →
  `404`. A token that any caller holds or has held → `409 token_taken`. After the change
  the old token is unknown and the new one acts as that caller.
- A key belongs to the caller, not to its token: a caller keeps its keys when it gets a
  new token.

## WI-4 — Exposures

**Checklist lines:** 1, 2, 9, 12, 13, 87-98, 128.

Builds: the exposure model and `GET /exposures`.

This is the heart of the stage. An exposure is one deployment exposed to one advisory.
It opens on the day rule 2 starts to hold — either the day a scan made the deployment run
an affected version, or the day the advisory was published for a version the deployment
already ran — and closes on the day it stops holding (the day of the scan that moved the
deployment out of the advisory's ranges). An exposure that closes and later holds again is
a *new* exposure, with a new `opened_day` and a new `fix_by`.

Must be true when it is done:

- `fix_by = opened_day + 7` (severity ≥ 90) / `+ 30` (70-89) / `+ 90` (40-69) / `+ 180`
  (< 40). It is set when the exposure opens and never moves.
- `version` is the version the deployment runs. `exploited` is true once the advisory has
  an `exploited_day`. `overdue` is true when the highest accepted day is strictly greater
  than `fix_by`.
- `GET /exposures` → `{"exposures": [...], "has_more": bool}`, open exposures only, in
  `deployment_id` order then `advisory_id`. A team sees only its own deployments; ops sees
  all.
- Query parameters: `deployment_id` (only that deployment's), `limit` (1–500, default 100),
  `after` (`<deployment_id>/<advisory_id>`, continues with the exposures that sort after
  it). `has_more` is true exactly when exposures sort after the ones returned.
- Unknown `deployment_id`, or another team's to a team → `404`. `limit` out of range or a
  malformed `after` → `422`.

## WI-5 — Plans, summary and risk

**Checklist lines:** 3-8, 15-19, 85, 87, 89, 99-110, 135-136.

Builds: `POST /plans` and `GET /summary`.

Must be true when it is done:

- `POST /plans` (ops) → `201 {"plan": {"day", "slots", "upgrades": [...]}}`; `slots` is an
  integer 0–1,000; one plan per day, a second plan for a day → `409 already_planned`.
- Every upgrade respects rule 3: the deployment's windows include the plan's day
  (`day mod 7` is one of its `windows`), the deployment runs that package, the version is a
  released version of it and newer than the one the deployment runs, at most `slots`
  upgrades, at most one per deployment and package.
- Rule 4: the plan uses fewer than `slots` upgrades only when no further upgrade allowed
  by rule 3 would close an open exposure. An upgrade closes an exposure when the
  advisory's ranges do not contain the upgrade's version.
- A plan changes nothing a deployment runs. Only a later scan changes that.
- **The version a plan aims at.** Aim at a version that no advisory on that package
  covers: it closes every open exposure on that package at once, and it does not create
  an exposure for another advisory on the same package. The judge's loss charges a pair
  that closes and holds again against the *first* interval's fix-by day, so re-opening is
  dearer than §9 alone suggests. Which of the qualifying versions to aim at is the
  builder's choice. See D8 in `lead-decisions.md`.
- The §14 policy is a starting point, not a requirement — but a plan that breaks rule 3 or
  rule 4 is wrong whatever policy it follows, and a plan that ends the quarter with a
  higher loss than the policy loses score.
- `GET /summary` (ops) → `{"day", "open_exposures", "overdue", "exploited_open", "risk"}`
  as of the highest accepted day. The weight of an open exposure on day `d` is
  `criticality × severity × (10 if exploited_day ≤ d else 1) × (5 if d > fix_by else 1)`,
  with the criticality the deployment has on day `d`. `risk` is the sum over the open
  exposures.

## WI-6 — Export, import, durability and the limits

**Checklist lines:** 16-23, 117-121.

Builds: `GET /_test/export`, `POST /_test/import`, the durability guarantees, and the
limits.

Must be true when it is done:

- `GET /_test/export` returns a document holding everything the service knows; a successful
  `POST /_test/import` answers `204` and the service then behaves as the exporting one
  would have. An import of a document the service did not produce → `422` and nothing
  changes. The format is the service's own, so it carries something that says so.
- Every response the service has sent stays true after the container is restarted, including
  a restart that gives the process no chance to shut down.
- A repeat is recognised after a restart of the container: the completed responses of §12
  survive it.
- The service answers a request within 1 s (10 s for reset and import) with 50 requests in
  flight, within 2 vCPU and 3 GiB, at the data volume in §2.
