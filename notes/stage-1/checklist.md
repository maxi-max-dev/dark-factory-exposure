# Exposure — Stage 1 checklist

One numbered line per testable requirement, each quoting the sentence of
`challenges/exposure/spec/stage-1.md` it comes from. The spec is the contract; the shipped
checks are only a sample of it.

Tags: `[MUST]` a requirement of the spec. `[LIMIT]` a stated limit. `[POLICY]` the spec's
starting policy — explicitly "not a requirement", so it is never a reason to reject.

Reviewers: a line is verified only with evidence. Report the checklist line numbers you
exercised, the command and the output.

---

## §1 Scope — the rules that apply to everything

1. `[MUST]` A deployment is exposed to an advisory exactly while it runs the advisory's
   package at a version inside one of the advisory's ranges. — "A deployment is exposed to an
   advisory exactly while it runs the advisory's package at a version inside one of the
   advisory's ranges."
2. `[MUST]` What a deployment runs is what its latest scan reported; nothing else changes
   it. — "What a deployment runs is what its latest scan reported. Nothing else changes it."
3. `[MUST]` A plan upgrades only deployments whose windows include the plan's day. — "A plan
   upgrades only deployments whose windows include the plan's day"
4. `[MUST]` A plan upgrades only packages the deployment runs. — "only packages the deployment
   runs"
5. `[MUST]` A plan upgrades only to a released version newer than the one it runs. — "only to
   a released version newer than the one it runs."
6. `[MUST]` A plan makes at most `slots` upgrades. — "It makes at most `slots` upgrades"
7. `[MUST]` A plan makes at most one upgrade per deployment and package. — "and at most one
   per deployment and package."
8. `[MUST]` A plan makes fewer than `slots` upgrades only when no further upgrade allowed by
   rule 3 would close an open exposure. — "A plan makes fewer than `slots` upgrades only when
   no further upgrade allowed by 3 would close an open exposure."
9. `[MUST]` An exposure's fix-by day is set when the exposure opens and never changes. —
   "An exposure's fix-by day is set when the exposure opens and never changes."
10. `[MUST]` Days are integers and all arithmetic is exact. — "Days are integers and all
    arithmetic is exact."
11. `[MUST]` Teams and deployments all exist before they can be referenced. — "Teams and
    deployments all exist before they can be referenced."
12. `[MUST]` An exposure opens on the day rule 2 starts to hold — through a scan or through
    the advisory's publication — and closes on the day it stops holding. — "It opens on the
    day rule 2 starts to hold, through a scan or through the advisory's publication, and
    closes on the day it stops holding."
13. `[MUST]` An exposure that closes and later holds again is a new exposure. — "An exposure
    that closes and later holds again is a new exposure."

## §2 Delivery, deployment and limits

14. `[MUST]` Deliver an HTTP service, a `Dockerfile` and a `RUN.md` with a command that
    builds and starts the service without manual setup. — "Deliver an HTTP service, a
    `Dockerfile` and a `RUN.md` with a command that builds and starts the service without
    manual setup."
15. `[MUST]` The submitted `Dockerfile` is built, the resulting image is started with
    `-e PORT=<port>` and a port mapping, and only its HTTP behaviour is exercised. — "The
    submitted `Dockerfile` is built, the resulting image is started with `-e PORT=<port>` and
    a port mapping, and only its HTTP behaviour is exercised."
16. `[MUST]` The running service has no outbound network access. — "Runtime networking has no
    outbound access."
17. `[LIMIT]` The service must fit in 2 vCPU and 3 GiB of memory. — "| CPU | 2 vCPU |",
    "| Memory | 3 GiB |"
18. `[LIMIT]` The first healthy response must come within 60 s of the container starting. —
    "| Start to first healthy response | 60 s |"
19. `[LIMIT]` The service must answer up to 50 requests in flight at once. — "| Concurrent
    requests | up to 50 in flight |"
20. `[LIMIT]` The service must handle the stated data volume: 20 teams, 300 deployments, 100
    packages, 3,000 releases, 600 advisories, 30 packages per deployment and 180 days. —
    "| Data volume | up to 20 teams, 300 deployments, 100 packages, 3,000 releases, 600
    advisories, 30 packages per deployment and 180 days |"
21. `[LIMIT]` A request must be answered within 1 s; `POST /_test/reset` and
    `POST /_test/import` get 10 s. — "| Per-request timeout | 1 s (10 s for `POST /_test/reset`
    and `POST /_test/import`) |"
22. `[LIMIT]` Disk is kept across a restart of the container. — "| Disk | kept across a
    restart of the container |"
23. `[MUST]` State survives a restart of the container, including one that gives the process
    no chance to shut down: every response the service has sent stays true after it. —
    "State survives a restart of the container, including one that gives the process no
    chance to shut down: every response the service has sent stays true after it."

## §3 Days, versions, ranges and names

24. `[MUST]` Every request that changes state carries `day`, an integer 0 or more. — "Every
    request that changes state carries `day`, an integer 0 or more."
25. `[MUST]` The service takes the day from the request and never from its own clock. — "The
    service takes the day from the request and never from its own clock."
26. `[MUST]` A request whose `day` is lower than the highest `day` the service has accepted
    is refused with `409 stale_time`, changing nothing. — "A request whose `day` is lower
    than the highest `day` the service has accepted is refused with `409 stale_time`, changing
    nothing."
27. `[MUST]` The highest accepted `day` rises only with a `200` or `201` response. — "The
    highest accepted `day` rises only with a `200` or `201` response."
28. `[MUST]` A day `d` is in a deployment's windows when `d mod 7` is one of its `windows`. —
    "A day `d` is in a deployment's windows when `d mod 7` is one of its `windows`."
29. `[MUST]` A version is `MAJOR.MINOR.PATCH`: three non-negative integers of at most 9 digits
    each, separated by dots, with no leading zero (`0` itself is allowed) and nothing else. —
    "A version is `MAJOR.MINOR.PATCH`: three non-negative integers of at most 9 digits each,
    separated by dots, with no leading zero (`0` itself is allowed) and nothing else."
30. `[MUST]` Versions compare component by component, as numbers: `1.10.0` is newer than
    `1.9.0`. — "Versions compare component by component, as numbers: `1.10.0` is newer than
    `1.9.0`."
31. `[MUST]` Any other text where a version is expected is `422 validation_failed`. — "Any
    other text where a version is expected is `422 validation_failed`."
32. `[MUST]` A range is `{"introduced": <version or null>, "fixed": <version or null>}`. — "A
    range is `{"introduced": <version or null>, "fixed": <version or null>}`."
33. `[MUST]` A version `v` is inside a range when `introduced` is null or `v` is at least
    `introduced`, and `fixed` is null or `v` is older than `fixed`. — "A version `v` is
    inside it when `introduced` is null or `v` is at least `introduced`, and `fixed` is null
    or `v` is older than `fixed`."
34. `[MUST]` When both bounds are versions, `introduced` is older than `fixed`. — "When both
    are versions, `introduced` is older than `fixed`."
35. `[MUST]` A package name matches `^[a-z0-9][a-z0-9-]{0,63}$`. — "A package name matches
    `^[a-z0-9][a-z0-9-]{0,63}$`."
36. `[MUST]` Ids (`team_id`, `deployment_id`, `advisory_id`) match `^[A-Za-z0-9_.:-]{1,64}$`. —
    "Ids (`team_id`, `deployment_id`, `advisory_id`) match `^[A-Za-z0-9_.:-]{1,64}$`."
37. `[MUST]` Wherever names or ids give an order, they compare as strings, character by
    character. — "Wherever names or ids give an order, they compare as strings, character by
    character."

## §4 Runtime contract

38. `[MUST]` `GET /health` returns `200` once the service is ready. — "`GET /health` returns
    `200` once the service is ready."
39. `[MUST]` Errors are `{"error": {"code": "<code>", "message": "<text>"}}`. — "Errors are
    `{"error": {"code": "<code>", "message": "<text>"}}` with the status given in this
    document."
40. `[MUST]` A malformed body, a missing field, a wrong type or a value out of range is
    `422 validation_failed`. — "A malformed body, a missing field, a wrong type or a value
    out of range is `422 validation_failed`."
41. `[MUST]` A request body, or an object inside it, with a field that is not named for it is
    `422 validation_failed`. — "A request body, or an object inside it, with a field that is
    not named for it is `422 validation_failed`."
42. `[MUST]` An unknown id in a path is `404 not_found`. — "An unknown id in a path is `404
    not_found`."
43. `[MUST]` A request is checked in this order, and the first failure is the response: the
    token, what the caller may do, the ids in the path, the body, a repeated key (§12),
    `stale_time` (§3), then the state the request needs. — "A request is checked in this
    order, and the first failure is the response: the token, what the caller may do, the ids
    in the path, the body, a repeated key (§12), `stale_time` (§3), then the state the request
    needs."
44. `[MUST]` `POST /_test/reset` replaces all state with the body below and returns `204`. —
    "`POST /_test/reset` replaces all state with the body below and returns `204`."
45. `[MUST]` An invalid reset body is `422 validation_failed` and changes nothing. — "An
    invalid body is `422 validation_failed` and changes nothing."
46. `[MUST]` The reset body carries exactly `teams`, `deployments`, `feed_token`,
    `scanner_token`, `ops_token`, with the shapes in §4. — the reset body in §4.
47. `[MUST]` Ids and tokens are unique non-empty strings. — "Ids and tokens are unique
    non-empty strings."
48. `[MUST]` `criticality` is an integer from 1 to 5. — "`criticality` is an integer from 1 to
    5."
49. `[MUST]` `windows` is a non-empty list of distinct integers from 0 to 6. — "`windows` is
    a non-empty list of distinct integers from 0 to 6."
50. `[MUST]` Every deployment's `team_id` is a listed team. — "Every deployment's `team_id` is
    a listed team."
51. `[MUST]` After a reset the highest accepted `day` is 0 and there are no releases,
    advisories, scans or plans. — "After a reset the highest accepted `day` is 0 and there
    are no releases, advisories, scans or plans."

## §5 Callers and tokens

52. `[MUST]` Every endpoint except `/health` and the `/_test/` endpoints requires
    `Authorization: Bearer <token>`. — "Every endpoint except `/health` and the `/_test/`
    endpoints requires `Authorization: Bearer <token>`."
53. `[MUST]` A missing or unknown token is `401 unauthenticated`. — "A missing or unknown
    token is `401 unauthenticated`."
54. `[MUST]` A token that is known but not allowed to make the call is `403 forbidden`. — "A
    token that is known but not allowed to make the call is `403 forbidden`."
55. `[MUST]` feed may publish releases and advisories, and flag an advisory exploited. — "| feed
    | publish releases and advisories; flag an advisory exploited |"
56. `[MUST]` scanner may report scans. — "| scanner | report scans |"
57. `[MUST]` team may read its own deployments and their exposures. — "| team | read its own
    deployments and their exposures |"
58. `[MUST]` ops may ask for plans, change deployments, give new tokens, and read every
    deployment, exposure and advisory, and the summary. — "| ops | ask for plans; change
    deployments; give new tokens; read every deployment, exposure and advisory, and the
    summary |"
59. `[MUST]` Another team's deployment is `404 not_found` to a team, not `403`. — "Another
    team's deployment is `404 not_found` to a team, not `403`."
60. `[MUST]` `POST /tokens` is ops-only and answers `200 {"token": {"team_id": "t1", "day":
    12}}`. — the example in §5.
61. `[MUST]` The `POST /tokens` body names exactly one of `role`, `feed` or `scanner`, and
    `team_id`; anything else is `422 validation_failed`. — "The body names exactly one of
    `role`, `feed` or `scanner`, and `team_id`; anything else is `422 validation_failed`."
62. `[MUST]` An unknown team is `404 not_found`. — "An unknown team is `404 not_found`."
63. `[MUST]` A token that any caller holds or has held is `409 token_taken`. — "A token that
    any caller holds or has held is `409 token_taken`."
64. `[MUST]` From then on the caller's old token is unknown and the new one acts as that
    caller. — "From then on the caller's old token is unknown and the new one acts as that
    caller."
65. `[MUST]` The answer does not repeat the token. — "The answer does not repeat the token."

## §6 Releases

66. `[MUST]` `POST /releases` is feed-only and answers `201 {"release": {"package": "libz",
    "version": "1.2.0", "day": 0}}`. — the example in §6.
67. `[MUST]` A package exists once it has a release. — "A package exists once it has a
    release."
68. `[MUST]` Releasing a package and version that are already released is `409
    already_released`. — "Releasing a package and version that are already released is `409
    already_released`."

## §7 Advisories

69. `[MUST]` `POST /advisories` is feed-only; `ranges` holds 1 to 10 ranges; `severity` is an
    integer from 0 to 100 and `likelihood` an integer from 0 to 1,000 (per mille). — "`ranges`
    holds 1 to 10 ranges. `severity` is an integer from 0 to 100 and `likelihood` an integer
    from 0 to 1,000 (per mille)."
70. `[MUST]` The package need not have a release yet. — "The package need not have a release
    yet."
71. `[MUST]` A known `advisory_id` is `409 already_exists`. — "A known `advisory_id` is `409
    already_exists`."
72. `[MUST]` An accepted advisory answers `201` with `{"advisory": {..., "published_day": 3,
    "exploited_day": null}}`. — "Accepted: `201` with" and the body in §7.
73. `[MUST]` `POST /advisories/{advisory_id}/exploited` is feed-only and answers `200
    {"advisory": {..., "exploited_day": 9}}`. — the example in §7.
74. `[MUST]` An advisory already flagged is `409 already_exploited`. — "An advisory already
    flagged is `409 already_exploited`."
75. `[MUST]` `GET /advisories/{advisory_id}` (ops) returns `{"advisory": {...}}`. — "`GET
    /advisories/{advisory_id}` (ops) returns `{"advisory": {...}}`."

## §8 Deployments, scans and changes

76. `[MUST]` `POST /deployments/{deployment_id}/scans` is scanner-only and answers `200
    {"deployment": {...}}`. — the example in §8.
77. `[MUST]` The scan list replaces everything the deployment runs; an empty list means it
    runs nothing. — "The list replaces everything the deployment runs; an empty list means it
    runs nothing."
78. `[MUST]` A package listed twice is `422 validation_failed`. — "A package listed twice is
    `422 validation_failed`."
79. `[MUST]` A package and version that have not been released is `409 unknown_release`. — "A
    package and version that have not been released is `409 unknown_release`."
80. `[MUST]` `GET /deployments/{deployment_id}` is allowed to the owning team and to ops, and
    returns `{"deployment": {"deployment_id", "team_id", "criticality", "windows", "packages",
    "last_scan_day"}}`. — the example in §8.
81. `[MUST]` `packages` is in package order. — "`packages` is in package order."
82. `[MUST]` `last_scan_day` is `null` before the first scan. — "`last_scan_day` is `null`
    before the first scan."
83. `[MUST]` `POST /deployments/{deployment_id}/changes` is ops-only and answers `200
    {"deployment": {...}}`. — the example in §8.
84. `[MUST]` A change carries `day` and at least one of `criticality` and `windows`, each as
    in §4. — "A change carries `day` and at least one of `criticality` and `windows`, each as
    in §4."
85. `[MUST]` From the change's day on, the deployment has the new values: its record, its
    weights (§11) and the plans asked for after the change (§10) use them. — "From the
    change's day on, the deployment has the new values: its record, its weights (§11) and the
    plans asked for after the change (§10) use them."
86. `[MUST]` A change does not move the fix-by day of an exposure already open. — "A change
    does not move the fix-by day of an exposure already open."

## §9 Exposures

87. `[MUST]` An exposure is one deployment exposed to one advisory, with the fields
    `deployment_id`, `advisory_id`, `package`, `version`, `opened_day`, `fix_by`, `exploited`,
    `overdue`. — the JSON in §9.
88. `[MUST]` `version` is the version the deployment runs. — "`version` is the version the
    deployment runs."
89. `[MUST]` `fix_by = opened_day + 7` for `severity` 90 or more, `+ 30` for 70 to 89, `+ 90`
    for 40 to 69 and `+ 180` below 40. — "fix_by = opened_day + 7 for `severity` 90 or more,
    `+ 30` for 70 to 89, `+ 90` for 40 to 69 and `+ 180` below 40."
90. `[MUST]` `exploited` is true once the advisory has an `exploited_day`. — "`exploited` is
    true once the advisory has an `exploited_day`."
91. `[MUST]` `overdue` is true when the highest accepted `day` is greater than `fix_by`. —
    "`overdue` is true when the highest accepted `day` is greater than `fix_by`."
92. `[MUST]` `GET /exposures` returns `{"exposures": [...], "has_more": bool}`. — "`GET
    /exposures` returns `{"exposures": [...], "has_more": bool}`"
93. `[MUST]` The list holds the open exposures in `deployment_id` order, then `advisory_id`. —
    "the open exposures in `deployment_id` order, then `advisory_id`"
94. `[MUST]` A team sees only its own deployments' exposures; ops sees all. — "A team sees
    only its own deployments' exposures; ops sees all."
95. `[MUST]` `GET /exposures` accepts the optional query parameters `deployment_id` (only
    that deployment's), `limit` (1 to 500, default 100) and `after`. — "Optional query
    parameters: `deployment_id` (only that deployment's), `limit` (1 to 500, default 100) and
    `after` (`<deployment_id>/<advisory_id>`: the list continues with the exposures that sort
    after it)."
96. `[MUST]` `after` continues the list with the exposures that sort after the given pair. —
    "the list continues with the exposures that sort after it"
97. `[MUST]` A `deployment_id` that is unknown, or is another team's to a team, is `404
    not_found`. — "A `deployment_id` that is unknown, or is another team's to a team, is `404
    not_found`."
98. `[MUST]` A `limit` outside its range or an `after` that is not two ids joined by `/` is
    `422 validation_failed`. — "A `limit` outside its range or an `after` that is not two
    ids joined by `/` is `422 validation_failed`."

## §10 Plans

99. `[MUST]` `POST /plans` is ops-only and answers `201 {"plan": {"day": 7, "slots": 12,
    "upgrades": [{"deployment_id", "package", "version"}]}}`. — the example in §10.
100. `[MUST]` `slots` is an integer from 0 to 1,000. — "`slots` is an integer from 0 to
     1,000."
101. `[MUST]` The plan follows rules 3 and 4 of §1. — "The plan follows rules 3 and 4 of §1."
102. `[MUST]` There is one plan per day: asking for a plan for a day that already has one is
     `409 already_planned`. — "There is one plan per day: asking for a plan for a day that
     already has one is `409 already_planned`."
103. `[MUST]` An upgrade closes an exposure when the advisory's ranges do not contain the
     upgrade's version. — "An upgrade closes an exposure when the advisory's ranges do not
     contain the upgrade's version."
104. `[MUST]` A plan changes nothing a deployment runs. — "A plan changes nothing a deployment
     runs (§1, rule 1)."

## §11 Risk, the summary and the quarter's loss

105. `[MUST]` An open exposure's weight on day `d` is `criticality × severity × (10 if the
     advisory's exploited_day ≤ d else 1) × (5 if d > fix_by else 1)`. — the formula in §11.
106. `[MUST]` The weight uses the criticality the deployment has on day `d`. — "with the
     criticality the deployment has on day `d` (§8)."
107. `[MUST]` `GET /summary` (ops) returns `{"day", "open_exposures", "overdue",
     "exploited_open", "risk"}` as of the highest accepted `day`. — "`GET /summary` (ops)
     returns the fleet as of the highest accepted `day`"
108. `[MUST]` `exploited_open` counts open exposures whose `exploited` is true. —
     "`exploited_open` counts open exposures whose `exploited` is true."
109. `[MUST]` `risk` is the sum of the weights of the open exposures on that day. — "`risk` is
     the sum of the weights of the open exposures on that day."
110. `[MUST]` A quarter's loss is the sum, over its days, of the weights of the exposures that
     hold once that day's plan has been carried out. — "A quarter's **loss** is the sum, over
     its days, of the weights of the exposures that hold once that day's plan has been
     carried out."

## §12 Retries

111. `[MUST]` `POST /releases`, `POST /advisories`, `POST /advisories/{id}/exploited`,
     `POST /deployments/{id}/scans`, `POST /deployments/{id}/changes`, `POST /tokens` and
     `POST /plans` require an `Idempotency-Key` header of 1 to 200 characters; a missing or
     invalid one is `422 validation_failed`. — "`POST /releases`, `POST /advisories`,
     `POST /advisories/{id}/exploited`, `POST /deployments/{id}/scans`,
     `POST /deployments/{id}/changes`, `POST /tokens` and `POST /plans` require an
     `Idempotency-Key` header of 1 to 200 characters; a missing or invalid one is `422
     validation_failed`."
112. `[MUST]` Keys are scoped to the caller, not to its token: a caller keeps its keys when it
     gets a new token. — "Keys are scoped to the caller, not to its token: a caller keeps its
     keys when it gets a new token."
113. `[MUST]` Repeating a request with the same key and the same body returns the first
     response again, status and body, and changes nothing. — "Repeating a request with the
     same key and the same body returns the first response again, status and body, and
     changes nothing: no second release, advisory, scan, change or plan."
114. `[MUST]` That includes a first response that was a refusal. — "That includes a first
     response that was a refusal."
115. `[MUST]` The same key with a different body or on a different path is `409
     idempotency_key_reuse`. — "The same key with a different body or on a different path is
     `409 idempotency_key_reuse`."
116. `[MUST]` A repeat is recognised before the `stale_time` check, so a retry of an earlier
     request still returns its response. — "A repeat is recognised before the `stale_time`
     check, so a retry of an earlier request still returns its response."
117. `[MUST]` A repeat is recognised after a restart of the container. — "A repeat is
     recognised after a restart of the container (§2)."

## §13 State transfer

118. `[MUST]` `GET /_test/export` returns a JSON document holding the teams, deployments and
     tokens of the reset, every release, advisory, scan, change, new token, exposure and
     plan, the highest accepted `day`, and the completed responses of §12. — §13.
119. `[MUST]` A successful `POST /_test/import` returns `204`. — "A successful import returns
     `204`."
120. `[MUST]` After an import, the service behaves as the exporting one would have. — "After
     an import, the service behaves as the exporting one would have."
121. `[MUST]` An import of a document the service did not produce is `422 validation_failed`
     and changes nothing. — "An import of a document the service did not produce is `422
     validation_failed` and changes nothing."

## §14 The starting policy (not a requirement)

122. `[POLICY]` The policy in §14 satisfies the document but is "a starting point, not a
     requirement"; a service that plans better than it ends the quarter with a lower loss. —
     "The following policy satisfies this document. It is a starting point, not a
     requirement." A plan is never rejected for departing from it.

---

## Derived requirements — readings the spec forces, stated here so they are testable

123. `[MUST]` A day equal to the highest accepted day is accepted; only a *lower* day is
     stale. — from "A request whose `day` is lower than the highest `day` the service has
     accepted is refused with `409 stale_time`" (§3)
124. `[MUST]` A refused request (any 4xx) does not raise the highest accepted day, and the
     day of the refusal is not remembered as the current day. — from "The highest accepted
     `day` rises only with a `200` or `201` response." (§3)
125. `[MUST]` An endpoint outside the seven that require `Idempotency-Key` must not be refused
     for the absence of one. — from the list in §12
126. `[MUST]` `GET /health` and the `/_test/` endpoints must answer without a token; a token
     supplied to them must not make them fail. — from "Every endpoint except `/health` and
     the `/_test/` endpoints requires `Authorization: Bearer <token>`" (§5)
127. `[MUST]` The error body's `code` must be exactly the code the spec names for that case
     (`unauthenticated`, `forbidden`, `not_found`, `validation_failed`, `stale_time`,
     `token_taken`, `already_released`, `already_exists`, `already_exploited`,
     `unknown_release`, `already_planned`, `idempotency_key_reuse`). — from "Errors are
     `{"error": {"code": "<code>", "message": "<text>"}}` with the status given in this
     document." (§4)
128. `[MUST]` `has_more` is true exactly when exposures sort after the ones returned. — from
     "`GET /exposures` returns `{"exposures": [...], "has_more": bool}`" and "`after` (...
     the list continues with the exposures that sort after it)" (§9)
129. `[MUST]` A plan's `upgrades` carry `deployment_id`, `package` and `version`. — from the
     plan example in §10
130. `[MUST]` The upgrade version the plan names must be a released version of that package
     newer than the one the deployment runs. — from rule 3, §1
131. `[MUST]` A scan does not change a deployment's criticality or windows, and a change does
     not change what the deployment runs. — from rule 1 (§1) and "A change does not move the
     fix-by day of an exposure already open." (§8)
132. `[MUST]` The order of `packages` in a scan request does not matter; the service stores
     and reports them in package order. — from "`packages` is in package order." (§8)
133. `[MUST]` A deployment that has never been scanned runs nothing, so it is exposed to
     nothing. — from rule 1 (§1)
134. `[MUST]` An advisory published for a package that no deployment runs creates no
     exposure. — from rule 2 (§1)
135. `[MUST]` The weight factors apply to the day being weighed: the exploited factor
     applies from the advisory's exploited_day onwards, and the overdue factor applies only
     strictly after the fix-by day. — from the formula in §11
136. `[MUST]` `overdue` and the overdue factor use the same comparison: the highest accepted
     day (or the day weighed) strictly greater than `fix_by`. — from §9 and §11
