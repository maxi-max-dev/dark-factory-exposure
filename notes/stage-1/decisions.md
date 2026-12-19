# Stage 1 — the readings the spec leaves open, and what was chosen

Each entry names the point, the reading taken, the reason, and where it shows in the
code. WI-1 is the work item these come from; later work items inherit them.

## WI-1 reaches two endpoints that `work-items.md` gives to WI-3

`GET /deployments/{deployment_id}` and `POST /tokens` are built in WI-1, though the
work-item list puts them in WI-3.

**Why.** WI-1 owns the day rules (checklist lines 24–27, 123–124), the check order
(line 43), the ids in a path (line 42) and the caller model (lines 52–54). With only
`/health` and `POST /_test/reset` — neither of which carries a `day`, a path id or a
role — none of those lines has a surface a check could be written against. WI-2 is
untouched, as instructed: no release, advisory, version or range is parsed yet.

**What this costs.** WI-2 carries the retry machinery of §12 — the `Idempotency-Key`
header and the replay of the first answer — with the first endpoints that need it. WI-3
keeps the scans and the changes, finishes the rest of `POST /tokens` (the `team_id`
target, `token_taken`, the rotation) and takes line 112, a key belonging to the caller
across a token rotation.

## The token is checked before the endpoint is looked up

A request without a valid bearer token is refused `401 unauthenticated` whatever path
it asks for, including a path the service does not have. A request with a valid token
to a path the service does not have is `404 not_found`.

**Why.** §4 puts the token first in the order a request is checked in, and §5 says
plainly that "a missing or unknown token is `401 unauthenticated`", without making an
exception for unknown paths. Only `/health` and the `/_test/` paths are answered
without a token (§5, line 126).

## `POST /tokens`: what the body may say

The body names exactly one of `role`, `feed`, `scanner` or `team_id`; naming two of
them, or none of them, is `422 validation_failed`. These forms are accepted:

```json
{"role": "feed",    "token": "...", "day": 12}
{"role": "scanner", "token": "...", "day": 12}
{"feed":    "...",   "day": 12}
{"scanner": "...",   "day": 12}
{"team_id": "t1",    "token": "...", "day": 12}
```

**Why.** §5 says "the body names exactly one of `role`, `feed` or `scanner`, and
`team_id`". `role` carries the role's name (`"feed"`, `"scanner"`), and `team_id`
carries a team's id — the two forms the reference world (`test/world_1.py`) and the
shipped sample use. The `feed` and `scanner` fields are accepted because §5 names them
beside `role`; when they are used they hold the token, and a `token` field may be used
instead as long as the two do not disagree.

**The answer.** For a team it is `{"token": {"team_id": "t1", "day": 12}}`, the spec's
example exactly. For the feed or the scanner it is `{"token": {"role": "feed", "day":
12}}` — the spec's example is a team's, and the answer never repeats the token.

**Not yet.** `POST /tokens` does not yet refuse a missing `Idempotency-Key`. The lead's
D9 moved the retry machinery of §12 to WI-2, which brings it with the first endpoints
that need it; WI-1 leaves the header accepted and ignored.

That is checklist line 111, a MUST line, so the WI-1 state does **not** satisfy it: it
is an open MUST that WI-2 closes, not a WI-1 failure and not a pass. Nothing may be
built on top of it past WI-2.

## A reset body that names a team that is not listed is `422`, not `404`

**Why.** §4 says an invalid reset body is `422 validation_failed` and changes nothing,
and "every deployment's `team_id` is a listed team" is one of the body's rules. The
`404` of §4 is for an unknown id *in a path*, and a reset has no path id. The same
holds for a token that is not unique, a `criticality` out of range, a `windows` list
that is empty or holds a day outside 0–6, and a field the body does not name.

## An id in a path that is not an id is `404`, not `422`

**Why.** §4 names `404 not_found` for an unknown id in a path, and reserves `422` for
"a malformed body, a missing field, a wrong type or a value out of range" — the body.
An id that does not match `^[A-Za-z0-9_.:-]{1,64}$` is an id the service has never
heard of.

## A request the server cannot read is answered in the error envelope

A malformed request line is `422 validation_failed`; a method the service does not have
is `404 not_found`. Both carry the `{"error": {"code", "message"}}` body of §4 rather
than the default HTML of the standard library.

## `GET /health` answers `{"status": "ok"}`

§4 fixes only the status of `/health`, so the body carries nothing the spec does not
promise.

## Line 28 (`day mod 7` in a deployment's windows) has no WI-1 surface

No endpoint of WI-1 asks whether a day falls in a deployment's windows: the rule is
first observable when a change carries new windows (WI-3) and when a plan picks the
deployments it may touch (WI-5). WI-1 stores and validates the windows themselves
(line 49) and takes the day from the request (lines 24–27); the rule itself is not
implemented here, because nothing in WI-1 uses it.

## The state is written whole, atomically, before the answer goes out

The state lives in one file (`/data/state.json`, or `$EXPOSURE_STATE_DIR/state.json`).
Every accepted change is written to a temporary file, flushed, renamed over the state
file and the folder flushed as well, so a container that is killed leaves either the
state before the change or the state after it — never half of one.

**Why.** At the data volume of §2 (20 teams, 300 deployments) the whole state is a few
tens of kilobytes, so writing it whole is both simple and quick: a reset of the full
volume takes 40 ms. A write-ahead log is the place to go if a later stage's state
grows; it is not needed here.

## How the limits were measured

The service answers 50 requests in flight in about 0.1 s: 50 concurrent `GET /health`
take 0.103 s straight to the container over the container network and 0.092 s through
the published port from inside the virtual machine. The first healthy answer comes
after 0.27 s, a request after 1–6 ms, and the process holds 14 MiB of the 3 GiB the
spec allows.

**The first measurement of the burst from the host was wrong, and it was the service's
fault.** It took 1.9 s to 4.4 s, and I read that as the virtual machine's userspace TCP
relay: a plain `python -m http.server` behind the same port took longer still, so the
service looked like the faster of the two. The reviewer's controls settled it: the
accept backlog was set *after* the server had already started listening, so the queue
stayed at its default depth of five. Fifty connections arriving at once overflowed it,
and the kernel had to retry them.

The backlog is now set on the server class, before the socket exists. The same burst,
from the same host, through the same published port, with the same client: 0.038 s to
0.080 s in total, the slowest request 0.031 s to 0.072 s. The lesson is the lead's: an
environment explanation for a symptom is a hypothesis until a control isolates it — a
server with the suspected knob turned up, and a copy of the service with only that knob
turned up, compared through the same path.
