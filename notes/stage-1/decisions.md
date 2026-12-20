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
volume takes 40 ms.

**The write-ahead log is what the band has decided, and it is WI-2b.** The line this
replaces said a log was "not needed here", which was written in WI-1 and was superseded by
my own WI-2 measurement: the keyed answers live in the state, so the state grows with the
**number of requests served**, and §2 bounds the data volume, not the request count. A
design whose write cost grows without bound is a latent failure against the 1 s limit, not
a number that happens to fit today. The lead's D12 records the decision and D14 settles
the order: the verdict on WI-2 first, then **WI-2b**, then WI-3 — the storage layer
changes before more endpoints go on top of it.

The shape the log takes, when WI-2b comes: the log is the durable record and the state
is its fold. Each accepted change appends a record, and the record is flushed and fsynced
before the answer goes out; on start the log is folded back into the state before
`/health` answers; `POST /_test/reset` starts a new log. A record carries the **piece of
the state that changed** rather than the operation that changed it — a set at a path, an
addition to a list, a removal, or the whole state of a reset — because a fold of pieces
is exact whatever the endpoints do later, while a fold of operations would replay today's
logic over yesterday's records. An append needs neither the rename nor the directory
fsync that a whole-state rewrite needs, so a change costs its own size and one fsync.
Compaction and the export format stay with WI-6.

### The fold, and the check that buys it

WI-2b is bought on one property: **the fold of the log reproduces the state exactly**.
So the fold is not a check that happens to run — it is the work item's own proof, and it
is reported as a comparison of the folded log with the live state, key by key.

The comparison is exact by construction rather than by care: the live state and the fold
use the *same* helpers to set, add and remove at a path, so a handler and its record
cannot disagree about what a path means. Three cases are where a path-based record goes
wrong, and the shared helpers answer all three:

- **A reset and then more changes.** The reset is a record of its own — the whole state
  as it stands — so the fold replaces the state with it and the later records apply to
  the state the reset left, not to the one it replaced. `POST /_test/reset` starts a new
  log, so this is the shape of every log that begins with a reset.
- **A removal of something that is not there.** The fold removes a path that is not there
  by doing nothing, and the live state does the same, so the fold is defined rather than
  an error.
- **A path that names something that was never in the state.** Setting at a path creates
  the parts that are missing, in the fold and in the live state alike, so the two agree
  on what an absent path means.

What WI-2b reports, measured the way the lead asks: the write path at 38 KiB and at the
§2 volume, from inside the container, against the ~0.1 s and ~0.47 s baselines, with the
state size and the log's length beside each number — and the two should now be about the
same, which is the whole point of the log; the time from the container starting to the
first healthy answer with the log as it stands, and the log's size beside it; and the
keyed request across a SIGKILL, which must still answer with its first answer.

### What the log looks like on disk, and what it cost

The log is `$EXPOSURE_STATE_DIR/state.log`: one JSON record per line, of which the
state is the fold. A record carries the piece of the state that changed:

| record | what it means |
|---|---|
| `{"set": [path...], "value": ...}` | the value at that path is this |
| `{"add": [path...], "value": ...}` | this was added to the list at that path |
| `{"remove": [path...]}` | what was at that path is gone |
| `{"reset": {the state}}` | the state as it stood — the first record of a new log |

A path is a list of keys: `["releases", "libz", "1.0.0"]`, `["advisories", "A1",
"exploited_day"]`, `["keys", "feed", "the-key"]`. The live state and the fold set, add
and remove at a path with the same helpers, so a handler and its record cannot disagree
about what a path means.

**A record that was never finished is dropped.** A kill in the middle of writing a record
leaves a line without its newline; the fold stops there and the log is cut back to the
last whole record, so the next append lands on a whole log.

**The fold's cost, measured at the §2 volume:** a log of 7,302 records and 1,166 KiB is
read in 13.4 ms and folded in 2.4 ms — **15.8 ms** in all, against §2's 60 s to the
first healthy response. D13 asked whether the fold would come back in milliseconds or in
seconds, because seconds would move compaction from WI-6 into WI-2b. It comes back in
milliseconds, with three orders of magnitude to spare, so compaction stays WI-6's.

**The write path, measured from inside the container:**

| volume | state | log | 50 concurrent writes |
|---|---|---|---|
| WI-1's (20 teams, 300 deployments) | 36.7 KiB | 36.7 KiB | 0.045 s, 0.016 s, 0.017 s |
| §2's (3,000 releases, 600 advisories, the replay store) | 914.5 KiB | 1,152 KiB | 0.031 s, 0.016 s, 0.013 s |

The two volumes cost about the same, which is what a record that is O(its own size)
should do — and the slowest request at the §2 volume was 0.025 s, where the whole-state
rewrite took 1.164 s with four of the fifty over a second.

## The retries of §12: what is remembered, and what makes two bodies the same

The lead settled these in D11 before WI-2 began; what follows is how they are built.

**The order is the code's shape.** Every endpoint has two halves: `parse` checks the ids
in the path and the body, and `act` does the work. The dispatcher runs them with the
repeated key between them — the path ids, then the body, then the key, then the day, then
the state the request needs. What is remembered of a request follows from where it
fails: a refusal in `parse` happens before the key is consulted, so nothing is left
under the key; everything from the key onwards is left, the replay, a `409 stale_time`
and the refusals about the state alike.

**Two bodies are the same when their canonical JSON is the same** — the keys sorted, no
insignificant spacing. The body is hashed, not kept, so that remembering a request costs
a fixed size however long its body is; a scan body carries thirty packages, and a
quarter makes thousands of requests.

**A key belongs to the caller's stable identity** — its role, or its team — and not to
the token string, so a caller keeps its keys when it gets a new token. The identity is
already in the state, because WI-1's rotation needs it.

**The endpoints that exist so far require the key**: `POST /releases`,
`POST /advisories`, `POST /advisories/{id}/exploited` and `POST /tokens`. The other
three of §12 — the scans, the changes and the plans — come with WI-3 and WI-5, and the
route table says which endpoints are keyed, so the next endpoint cannot forget it.

**The replay is the first answer byte for byte**: the payload is kept as it was built,
and the same serializer writes it again, so a retry answers with the same status and the
same bytes.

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

**The write path is the one that will not scale.** The state is rewritten whole on
every change, and that costs the whole state, not the change. At the volume of §2 with
the replay store WI-2 adds — 20 teams, 300 deployments of thirty packages, 3,000
releases, 600 advisories and 5,000 keyed answers — the state is 1.9 MB, of which 8 to
10 ms is serializing it and 1 ms is writing it and flushing it. Fifty concurrent writes
come to about 0.47 s, inside the 1 s budget but with a factor of two of headroom instead
of a factor of sixteen. The largest quarter the reference world plays makes 4,332
requests, so the replay store is part of that.

The fix is an append-only log of changes with a periodic compaction, which makes a
change cost its own size. It is not in WI-2, and it is not mine to put there: the lead's
D1 records the whole-state rewrite as the house style with its cost, and WI-6 owns "the
limits". It is raised in the room with these numbers, so the decision is made with them
in hand rather than with a surprise.
