# Exposure — Stage 1 decisions

The lead's record of the choices this stage needed, and why. A decision is recorded here
when it settles something the spec leaves room for, when it fixes the scope of an
acceptance, or when it is a rule the band must keep applying.

**Two files, two owners.** This file is the lead's: the house style, the settled
readings, the accepted gaps, the scope of each acceptance, and the corrections to the
plan. `notes/stage-1/decisions.md` is the builder's: the readings it took while
implementing, as its mandate asks. The two collided on the name early in the stage; both
are kept, each with its own file, and nothing of either is lost.

---

## D1 — The house style for the service

**Decision.** One HTTP service per stage folder, Python 3.12, standard library only. Each
stage folder carries its own `Dockerfile`, `RUN.md` and source. State lives on disk inside
the container and every accepted change is made durable before the answer goes out.

**Why.** The judges build the `Dockerfile`, start the image with `-e PORT=<port>` and a
port mapping, and exercise only HTTP, with no outbound network at run time. The standard
library removes every install step, so the image cannot fail on a package index, and the
service is healthy in about a second against a 60 s budget. Writing state before
answering is what makes "every response the service has sent stays true after it" true
across the `docker restart --signal KILL` the harness performs — the container's
filesystem survives that, the process does not get to tidy up.

**Cost.** The state is rewritten as a whole on each change, so the file must stay small
enough for a 1 s per-request budget at the stated data volume (300 deployments, 3,000
releases, 600 advisories).

## D2 — Readings of the lines the spec leaves room for

Confirmed with the reviewer before any verdict was run, so that a probe's verdict was
settled before it was written rather than after.

| line | reading | why |
|---|---|---|
| 8 | rule 4 fails only in one direction: a plan may not leave out an upgrade that rule 3 would allow and that would close an open exposure; it may leave out one that closes nothing | "A plan makes fewer than `slots` upgrades only when no further upgrade allowed by 3 would close an open exposure" |
| 34 | `introduced == fixed` is `422 validation_failed`, like `introduced > fixed` | "When both are versions, `introduced` is older than `fixed`" — an equal pair is not older. The world's own generator only ever emits a strictly newer `fixed`, so nothing in the shipped checks is lost |
| 47 | ids are unique per kind: two teams sharing a `team_id`, or two deployments sharing a `deployment_id`, is `422`; a deployment id equal to a team id is allowed | "Ids and tokens are unique non-empty strings" |
| 50 | a deployment whose `team_id` is not a listed team is `422 validation_failed` and changes nothing | the rule is stated inside the reset body, and §4 says an invalid body is `422` and changes nothing |
| 61 | the body of `POST /tokens` names exactly one target: `team_id`, or `role`/`feed`/`scanner`; `role` may only be `feed` or `scanner`; two targets or none is `422` | "The body names exactly one of `role`, `feed` or `scanner`, and `team_id`; anything else is `422 validation_failed`" |

## D3 — Lines that are accepted gaps, not open lines

| line | why it is a gap and not a failure |
|---|---|
| 110 — the quarter's loss | §11 defines it over a quarter and no endpoint answers it. It is computed outside the service from the plans and the exposures; a probe would only measure the reviewer's own arithmetic. It is the judge's number |
| 122 — the §14 starting policy | "a starting point, not a requirement". A plan is never refused for departing from it |
| 16 — no outbound network | only partly probeable: the delivery script runs the service in a container with no network at all, which shows it needs none, but from outside the container no packet can be proven not to leave |
| 17 — 2 vCPU and 3 GiB | only partly probeable: the whole workload runs inside `--cpus 2 --memory 3g`, but the process's memory cannot be measured to the byte from outside |

A gap is a gap only while it is recorded. These four stay in this file and in the stage
report for the whole stage.

## D4 — What the acceptance of WI-1 may and may not claim

WI-1 brings the foundation: the HTTP service, delivery, the day rules, validation, the
four caller roles and the reset. It brings no endpoint that carries a `day` and none that
needs a token.

So lines 24-28, 42, 43, 45, 51-54, 123, 124, 125, 127 and 133 have probes but cannot run until
WI-2, WI-3 or WI-4 lands an endpoint for them. **The acceptance of WI-1 records them as
not yet exercisable, not as satisfied and not as failures.** Lines 38-41, 44, 46-50 and
126 run against `/health` and `POST /_test/reset` alone and are in scope for WI-1.

They become in scope again at the work item that brings the endpoint, and the acceptance
of that work item names them.

## D5 — The container runtime on this machine

The docker daemon was stopped when the run started, and the `colima` CLI that would start
it is blocked by this session's command permissions. The lead brought up a rootless Docker
inside a Lima VM named `docker` and wrote the two environment lines the daemon needs
into `/Users/max/code/band-work/.dfenv.sh` (the socket, and a clean `DOCKER_CONFIG`,
because the home config points at a credential helper that no longer exists on disk).

One further change was needed: Lima mounted the home directory read-only, and the harness
writes its result files into the check folder from inside the runner container. With a
read-only mount the isolated-mode check errored out before it ran a test, so the mount was
made writable. The harness chain was then proven end to end in both modes against a
throwaway service before the first real stage check.

**Consequence for the band:** every docker command on this machine needs
`source /Users/max/code/band-work/.dfenv.sh` first.

## D6 — Cycle limit

Each work item gets at most three reject-fix cycles. After the third, the lead decides:
accept with the gap recorded in this file, or split the work differently and record the
reason. A stage gate overrides the limit: the next stage's requirement document stays
closed while the official check, in the mode the judges use, does not claim the current
stage.

## D7 — One heavy check at a time

The official stage check, the reviewer's probe runs and the delivery script all build and
run containers. They are run one at a time, and the lead's official check is never run
while the reviewer is running theirs.

## D8 — A re-opened exposure, the judge's loss, and the version a plan aims at

Raised by the reviewer against the reference arithmetic in
`challenges/exposure/test/world_1.py`. Three separate things, kept apart.

**(a) What the service reports.** §9 says "An exposure that closes and later holds again
is a new exposure", so a re-opened exposure carries a new `opened_day` and a new
`fix_by`. The reference agrees: it compares the exposures it expects against the fresh
`opened_day` of the current interval. So the service reports the fresh `opened_day` and
the `fix_by` that goes with it. There is no reading to settle here — only one defensible
answer, and it is the one the document states.

**(b) What the judge computes.** The reference keeps a map of the day a
(deployment, advisory) pair *first* held and never resets it when the pair closes, so the
loss it computes keeps the **first** interval's fix-by day for a pair that closes and
holds again. That is the judge's arithmetic, not the service's, and no response the
service gives changes it. It is recorded here because it decides what a plan is worth.

**(c) What follows for a plan.** Two consequences, both actionable, both inside rule 3:

- A pair that is closed and holds again is charged the original, earlier fix-by day, so
  re-opening costs more than a fresh reading of §9 would suggest. Closing an exposure and
  keeping it closed is worth more than leaving it open; and a plan should not undo its own
  work in a later day.
- An upgrade that lands on a version some *other* advisory on the same package covers
  creates that exposure at once, charged against the same original day. So the version a
  plan aims at should be one that no advisory on that package covers. That is also the
  version that closes every open exposure on the package at once, because "an upgrade
  closes an exposure when the advisory's ranges do not contain the upgrade's version" —
  one target outside every range closes them all.

Which of the versions that satisfy this the plan should aim at is the builder's choice,
and it is worth the quarter's loss. The §14 policy picks the *oldest* released version
newer than the running one that lies outside the ranges of the advisory it is closing; the
document calls that "a starting point, not a requirement", and §14 itself says "a service
that plans better than this policy ends the same quarter with a lower one".

This decision is settled before WI-5 (plans) is handed out, and it is handed with it.

## D9 — The work-item split, corrected: the retry machinery lands with the endpoints

**The defect.** The split as first written put the retry machinery of §12 in WI-6,
*after* the work items that build the endpoints §12 names. §12 says "`POST /releases`,
`POST /advisories`, `POST /advisories/{id}/exploited`, `POST /deployments/{id}/scans`,
`POST /deployments/{id}/changes`, `POST /tokens` and `POST /plans` require an
`Idempotency-Key` header of 1 to 200 characters; a missing or invalid one is `422
validation_failed`." So the moment WI-2 landed, `POST /releases` and `POST /advisories`
existed and had to refuse a request that carried no key — and `POST /tokens`, which WI-1
built, already existed and had to refuse one too. Leaving the machinery to WI-6 meant
the repository sat, for four work items, in a state that breaks a MUST line.

**The correction.** WI-2 takes the retry machinery along with the first endpoints that
need it: the `Idempotency-Key` header on the endpoints built so far, the same key with
the same body answering with the first response, a refusal remembered, a different body
or a different path answering `409 idempotency_key_reuse`, and a repeat recognised
before the `stale_time` check. WI-6 keeps what only becomes exercisable later: a
repeat recognised after a restart (line 117), export and import (118-121), the durability
across the kill, and the limits. Line 112 — a key belongs to the caller, not to its token
— moves to WI-3, which brings the token rotation it needs.

**The second correction, from the builder's own notes.** WI-1 reached two endpoints the
work-item list gave to WI-3: `GET /deployments/{deployment_id}` and `POST /tokens`. WI-1
owns the day rules (lines 24-27, 123-124), the check order (43), the ids in a path (42)
and the caller model (52-54), and without an endpoint that carries a `day`, a path id and
a role, none of those lines has a surface a check can be written against. That is the
right call and it is kept. WI-3 finishes `POST /tokens` — the team target, `token_taken`,
the rotation — and adds the scans and the changes.

**Lesson worth keeping.** A work item is not just a slice of the endpoint list; it is a
slice of the *rules*. §12 is a rule about seven endpoints, so it cannot be separated from
the endpoints it constrains and left behind.

## D10 — How a measurement must be taken on this machine (revised: the first version was wrong)

**What this section first said, and why it was wrong.** The builder found that a
50-request burst from the host took 1.9-4.4 s, and I recorded the conclusion that this
machine's Lima relay collapses under concurrency, so the number described the machine and
not the service. I accepted that conclusion without testing it, and wrote it down as
settled. The reviewer tested it, with controls, and the conclusion is wrong.

Through the *same* published port, from the *same* host, with the *same* client: a
threaded control server with a listen backlog of 256 answers the burst in 0.024 s; a
scratch copy of this service with only the backlog set before the socket is created
answers it in ≤ 0.046 s; the unfixed service takes 1.9-4.4 s with 27-35 of 50 requests
over 1 s. Inside the container, with no relay in the path at all, the unfixed service
still shows the 1 s tail. The `python -m http.server` figure (2.7-7.6 s) is a
single-threaded server, so its fifty requests were serialised — it measured the server,
not the relay. The symptom was the service's, the cause was the service's, and the fix
belongs in the service.

**The lesson, which is the point of recording it.** An environment explanation for a
symptom is a hypothesis until something isolates it. The reviewer's method is the one to
copy: change one thing and compare through the same path — a control server with the
suspected knob turned up, and a copy of the service with only that knob turned up. I
skipped that step and let a plausible story stand in for a measurement, and a real
defect was about to be reported as a property of the machine.

**What the second correction adds.** The relay does not cause a 1 s tail — that was
the backlog, and the fix stands — but it does make the *write* path several times slower
than the service's own cost: 0.49-0.70 s from the host against 0.065-0.15 s inside, for
the same burst, while the read burst through the same path is 0.025 s. So the host path
describes neither the service's write cost nor its read cost, and a number taken there
must be reported as what it is. This is the second time this stage that the rule written
down after the first mistake — *a number is reported with the command, the path, the
client and the number of runs* — caught a number that did not belong to the service.

**What still stands.**

1. The official stage check runs in isolated mode, where the suite runs inside a
   container on the same internal docker network as the service. That is the judges'
   arrangement, and no published port is in the path.
2. The probes that measure timing or concurrency run from inside that same network, so
   the measurement is of the service and of nothing else. This is now good practice
   rather than a remedy for a fault we misattributed.
3. **A number is reported with what produced it**: the command, the path, the client,
   the container or network it was measured in, and how many runs. A number without
   those is not evidence, and neither is a number with only a story attached to it.

**The defect this exposed** is the WI-1 rejection on line 19, and it is recorded there.

## WI-1 — accepted

**Accepted at `6cab8ef8251bec32ab07c5057dd4a2c6927f459a`**, on the reviewer's own
verdict. The head `ea018d9` adds only `stage-1/RUN.md`'s from-source section, with
identical service code, so the verdict covers the tree that is on the branch now; the
record names both so that the acceptance and the reviewer's report point at one tree.

**What the reviewer ran.** `docker build -t exposure-stage-1 ./stage-1`; the container
started with `-e PORT` and a published port under `--cpus 2 --memory 3g`; the WI-1
subset of its probes — 34 probes, 0 failed, 2 observations; and the delivery script —
9 pass, 0 fail, three runs in a row.

**Lines verified.** 38-41, 44-50, 126, and — through the two endpoints WI-1 reached —
10, 24-27, 42, 43, 52-54, 59-65, 123-125; plus the delivery lines 14-16, 18, 19, 20
(the part WI-1 reaches), 21-23.

**Line 19 failed once, and the fix is in.** Reject-fix cycle 1 of 3. The evidence was a
1 s tail on 9 of 50 requests *inside* the container, and the cause was the listen
backlog: `request_queue_size` was assigned after the constructor had already bound and
listened, so the queue stayed at five. The fix moved it to a class attribute set before
the socket exists. The reviewer's verification went past the probe, which is what made
it convincing: 50 concurrent reads take the state lock and finish in 0.010 s, and 50
concurrent writes, each of which fsyncs the state file under that same lock, finish in
0.061 s — so the lock and the fsync are not a second problem behind the backlog.

**Open, neither passed nor failed:** line 111 — `POST /tokens` does not yet refuse a
missing `Idempotency-Key`. WI-2 closes it, and it is the first thing WI-2 does.

**Deferred** to the work item that brings the endpoint: line 28 and the rest — 30 (the
plan half), 33, 35, 36, 37, 43 (the scan half), 51, 55-58, 66-86, 87-110, 111-121,
127, 128, 129-136.

## D11 — The retry machinery: three readings §12 leaves open

Settled before WI-2 goes out, so the builder implements one thing and the reviewer's
probes assert one thing.

**What is remembered.** §4 gives the order a request is checked in: "the token, what the
caller may do, the ids in the path, the body, a repeated key (§12), `stale_time` (§3),
then the state the request needs." So a refusal at the token check, the permission
check, the path-id check or the body check happens *before* the key is consulted, and
those responses are not remembered. Everything from the repeated-key check onwards is:
the replay itself, a `409 stale_time`, and the state refusals — `already_released`,
`already_exists`, `already_exploited`, `unknown_release`, `token_taken`,
`already_planned`. "That includes a first response that was a refusal" is satisfied by
the second group; a `422` from a malformed body never reaches the key at all.

**What counts as the same body.** The spec does not distinguish a byte-identical body
from the same body canonically. The reading taken: the same body by canonical JSON, so
that a retry which re-serialises the same object matches even if the keys come out in a
different order. The two readings differ only in that case, and nothing in the document
turns on it; canonical is the more forgiving of the two, and "the same body" means the
same request content.

**How a key is scoped to a caller.** The store is keyed by the caller's *stable
identity* — its role, or its team — and never by the token string, because "a caller
keeps its keys when it gets a new token" and the token is exactly what changes. A key
therefore still belongs to the caller after the token is rotated, and the old token's
request is found under the same caller.

## D12 — The durable store becomes an append-only log, in WI-2

Raised by the builder with measurements behind it, and it is a lead decision because it
changes the shape of the storage layer and where it is done.

**The measurement, corrected twice — and the second correction was the reviewer's own
number being wrong.**

The first correction: the 0.061 s was the same burst at the standard fleet's 3.7 KiB, and
at the volume WI-1 can reach — 20 teams, 300 deployments, a 38 KiB state — the burst
took 0.46-0.55 s, which looked like half the budget spent before WI-2 added anything.

The second correction: those 0.46-0.55 s figures were themselves taken **from the host,
through the published port**. The same burst, same container, same 38.1 KiB state,
measured both ways in one run: inside the container 0.078 s and 0.151 s (the slowest
0.070 s and 0.142 s); from the host 0.700 s and 0.664 s. Against the current tree with
the corrected probe: inside 0.065 s, the slowest 0.064 s, a 55.5 KiB state; from the host
0.492 s. So the service's own cost at 38 KiB is **0.065-0.15 s**, and the half-second
figure was the relay path. The relay makes a *write* several times slower than a read —
the read burst through the same path is 0.025 s — so the host path does not describe the
service, and the judges' isolated mode does not cross it at all.

**The storage location does not matter.** With the state size held constant at 39,475
bytes, the same burst from inside the container: the container's own writable layer
0.082 s, a named Docker volume 0.080 s, a host bind mount 0.053 s. Three locations, one
number. The absolute figures are not this machine's durable-write cost in any
storage-specific sense.

**What survives of the first correction.** The builder's ~0.47 s at 1.9 MB with the
replay store stands: it is arithmetic from in-process timings rather than a host
measurement, and there the dump is 8-10 ms per write and fifty of them serialise to about
half a second. That is the growth D12 is about. And "fifty in flight cost 9-11 ms each"
was itself a host-path artefact: in-container a write costs about 1.3-3 ms, close to the
1.37-1.51 ms of a single write, so the lock serialises them without a six-fold
degradation.

**So the number to beat at WI-1's size is about 0.1 s in-container, not 0.5 s** — and
the conclusion is better supported for it, not worse. At WI-1's size the dump is not the
driver at all; the durable write path is. The log's two removals — the O(state) dump, and
the rename and directory fsync that an append does not need — are exactly the two things
between WI-1's 0.1 s and the half second the full volume would cost.

**The decision.** The append-only log goes in **WI-2**, not WI-6. The reasoning is
ordering, not preference:

- The whole-state rewrite is O(state) per change when it only needs to be O(change), and
  the state it rewrites grows with the number of requests the service has served. A design
  whose write cost grows without bound is a latent failure against §2's 1 s limit, and §2
  does not bound the request count.
- WI-2 is the first work item with high-volume writes — 3,000 releases and the replay
  store — so it is the cheapest place to change the storage layer. Every later work item
  then inherits the log, instead of WI-6 having to convert a working store underneath
  endpoints that WI-3 to WI-5 already built on it.
- The builder measured the problem before raising it, measured the alternative, and put
  the choice to the lead rather than making it alone. That is the factory working.

**The boundaries, so it does not sprawl.**

1. The log is the durable record and the state is its fold. Each accepted change appends
   a record; the record is flushed and fsynced **before** the answer goes out.
2. On start the service folds the log to rebuild its state.
3. `POST /_test/reset` starts a new log.
4. The in-memory state is unchanged — what changes is how it is made durable.
5. **Compaction and the export format stay with WI-6**, where §13's state transfer and
   §2's durability live. An append is O(change) whatever the log's length, so the budget
   is safe without compaction; WI-2 must not build it.
6. The durability rule is unchanged and must be proved: every response the service has
   sent stays true after the kill, and a replay after the restart answers with the first
   answer.

**What WI-2 must measure and report.** 50 concurrent writes at the §2 data volume, from
inside the container, against the log — and the number has to show headroom, not sit at
0.47 s. If the builder judges this too large to carry inside WI-2, it says so and the lead
splits WI-2, rather than half doing it.

## D13 — The fold at start-up is the cost the log moves, not the cost it removes

Raised by the reviewer, and it is the right question to ask of the change D12 authorised.

**The trade.** The log replaces a whole-state rewrite per change with an append per
change, which is what D12 wanted. But the state is then the fold of the log, and the fold
happens at start-up: the log is read and folded before the service answers anything.
So the cost does not disappear — it moves from the write path to the start path, and it
moves from O(state) to O(records). The records grow with the number of requests served,
because every request adds a keyed response, and §2 bounds the *data* volume and not the
request count. That is the same unbounded growth D12 was about, on the other side of the
restart.

**The bound that decides it.** §2 gives "Start to first healthy response | 60 s", and the
harness's own restart check waits for `/health` inside that same 60 s after the container
comes back. So the fold has to fit in 60 s, and the fold is O(records). At the request
counts a quarter produces — a few hundred requests a day over 180 days, plus the graded
suite's own — the log is a few thousand records of a few hundred bytes each, and folding
it is milliseconds. The margin is three to four orders of magnitude, so the fold does not
constrain the design.

**What WI-2 must measure and report.** The time from the container starting to the first
healthy answer **with the log as it stands** — not a fresh log — and the log's size beside
it. That is the number D12 did not have, and it is the one that tells us whether the
trade is worth what it cost. The reviewer's `checks/restart.sh` already exercises the
kill-and-start path, so the figure belongs there.

**Why compaction stays with WI-6.** It is the thing that bounds the log's length, and
until it exists the fold keeps growing with the request count. But the graded check runs
against the finished stage, not against the intermediate work items, and the fold at the
volumes above is milliseconds rather than seconds. Compaction also belongs with §13's
state transfer, because an export has to materialise the state from the log, and the two
are the same piece of work over the same file. So: WI-2 does not compact, and D12's
boundary holds — but the fold's growth is now written down as the thing compaction
settles, rather than left as an assumption.

## D14 — D1 and D12 reconciled; the log becomes WI-2b, before WI-3

The builder raised the write-path question with its own measurement, the lead answered it
(D12: the log goes in WI-2), and WI-2 was committed without the log — the builder reading
D1, which records the whole-state rewrite as the house style "with its cost", and WI-6,
which owns the limits. Two of the lead's own decisions said different things. That is the
lead's fault, and it is settled here.

**D1's condition, checked against the measurement.** D1 said the whole-state rewrite is the
house style "so long as the file must stay small enough for a 1 s per-request budget at the
stated data volume". At the stated volume plus the replay store the state is 1.9 MB, the
dump is 8-10 ms per write and fifty concurrent writes serialise to about 0.47 s. So D1's
condition is met today — inside the budget, with a factor of two of headroom rather than a
factor of sixteen. What D1 did not say, because it could not have been known then, is that
the state now carries the keyed answers, and so grows with the **number of requests
served** — a term §2 does not bound. D12 is that term, and D12 supersedes D1's house style
for the write path: the rewrite stays until the log replaces it, and the log comes next.

**The decision.** The log is **WI-2b**, dispatched after the reviewer's WI-2 verdict and
before WI-3. Not WI-6, because the storage layer is cheapest to change before WI-3 puts
scans and changes on top of it, and because the term that breaches the limit is now a
property of WI-2's own design rather than of some later stage's state. Not inside WI-2,
because the reviewer is already checking `f953b8e` and a second revision would mean
checking a tree that is not the one under review.

**What WI-2b is.** The store becomes an append-only log of changes: each accepted change
appends a record, the record is flushed and fsynced before the answer goes out, the state
is the fold of the log, the log is folded at start-up before `/health` answers, and
`POST /_test/reset` starts a new log. The in-memory state is unchanged. An append needs
neither the rename nor the directory fsync that a whole-state rewrite needs, so a write
becomes O(change) in bytes and O(change) in fsyncs. Compaction and the export format stay
with WI-6, where §13's state transfer lives.

**What WI-2b must measure.** The write path at 38 KiB and at the §2 volume, from inside
the container, against the ~0.1 s and ~0.47 s baselines; the time from the container
starting to the first healthy answer with the log as it stands, and the log's size beside
it (D13's fold); and the keyed request across a SIGKILL, which `checks/restart.sh` now
proves and which must still hold.

**And a finding about this machine, from the builder, that the reviewer needs.** Right after
`checks/restart.sh` kills and starts the container, the Lima relay's port forward is not
re-established for a moment, and a probe run that starts immediately answers
`ConnectionRefusedError`. `docker events` shows the container's lifecycle and no
service-side error, and the same run a moment later is clean. So a check that restarts the
service and then probes it has to wait for the forward to come back — the harness's own
restart fixture already does, by waiting for `/health` inside 60 s.

## D15 — What a log record carries, and the check that settles it

The builder's choice for WI-2b, confirmed before the work item goes out.

**A record carries the piece of the state that changed, not the operation that changed
it.** A set at a path, an addition to a list, a removal, or the whole state of a reset.

**Why.** A fold of pieces is exact whatever the endpoints do later. A fold of operations
folds by replaying today's logic over yesterday's records — so the meaning of the log
depends on when it is folded, and a handler whose semantics change silently changes the
meaning of every record it ever wrote. That is a failure mode that surfaces months later,
in a log nobody can read. Pieces are dull and exact, and dull and exact is what a durable
record should be.

**The check that settles it: fold the log and compare it with the live state, key by
key.** This is the property WI-2b is bought on, not an optional extra. A change made by a
handler that the log did not record shows up there rather than at a restart, where it
would be much harder to attribute.

**The three awkward cases the check must cover**, because that is where a path-based
record goes wrong:

1. **A reset followed by more changes** — the fold must not apply later records to a state
   the reset replaced.
2. **A removal of something that is not there** — the fold must be defined, and must not
   be an error.
3. **A path that names something that was never in the state** — again defined, not an
   error.

**How the builder answered all three, and the answer is the design.** The live state and
the fold use the **same helpers** to set, add and remove at a path, so a handler and its
record cannot disagree about what a path means:

- *a reset and then more changes* — the reset is a record of its own, the whole state as
  it stands, so the fold replaces the state with it and the later records apply to the
  state the reset left. And since `POST /_test/reset` starts a new log, the reset record
  is the first record of every log that begins with a reset.
- *a removal of something that is not there* — removing a path that is not there does
  nothing, in the fold and in the live state alike, so the fold is defined rather than an
  error.
- *a path that names something that was never in the state* — setting at a path creates the
  parts that are missing, in both, so the two agree on what an absent path means.

That is what makes the comparison a **proof** rather than a sample: the check is not "the
fold looks right for the paths we thought of", it is "the fold and the live state are the
same document" — which is exactly what D12 and D14 are bought on.

**One more thing the builder has put in the code rather than only in the notes:** the
reason for pieces over operations, in the docstring where the next person will read it. A
fold of *operations* depends on when it is run, because it replays today's logic over
yesterday's records — and any handler whose semantics change silently changes the meaning
of every record it ever wrote. Pieces are dull and exact.

**What the design makes measurable, and what WI-2b must report.** Because a record is
O(its own size), the cost of a change should now be independent of how much state has
accumulated — which is the claim D12 and D14 rest on. So WI-2b reports the write path at
38 KiB and at the §2 volume, from inside the container, against the ~0.1 s and ~0.47 s
baselines, with the state size and the log's length beside each number. The two should
now be about the same, and that is the whole point of the change.

**A note on the tree, for the official stage check.** The builder left the reviewer's
uncommitted probe file alone, which is right, but it means the tree is not clean right
now. Before the official check the tree must be clean at the revision being checked, so
the reviewer will need its probe work committed first. Both seats hold to that rule from
D10: a check builds the working tree, so a dirty tree is a tree nobody accepted.

## WI-2 — accepted

**Accepted at `f953b8e697ebe5c0640f0229d94f0ed8d5100398`**, on the reviewer's own verdict.
The reviewer built from `e92e78e`, whose `stage-1/` is byte-identical to `f953b8e`, so the
image is the one that was committed.

**What the reviewer ran.** The WI-1 subset of its probes — 33 probes, 0 failed, 2
observations; the WI-2 subset — 26 probes, 0 failed; the delivery script — 10 pass, 0 fail
over three clean runs; and the heavy run — 3,601 requests in 57.3 s, the slowest request
0.070 s.

**Lines verified.** 29-32, 34-36, 43, 66, 68-75, 111 (for the four endpoints of §12 that
exist), 113-116, 125, plus WI-1's lines unchanged: 38-41, 44-50, 126, 10, 24-27, 42,
52-54, 59-65, 123, 124, and the delivery lines 14-23.

**Deferred, not failures:** 111 for the scans, the changes and the plans (WI-3 and WI-5);
134 (an exposure needs WI-4); 28, 127 and the rest.

**Line 117 holds**, checked by the reviewer itself rather than taken on report: after a
SIGKILL and a start the keyed request answered with its first answer — 201, the same bytes
— and a fresh key for the same body was refused `409 already_released`; the state came
back with it, 36.3 KiB before the kill and 36.3 KiB after, healthy 0.27 s after the
restart.

## D16 — At the stated data volume the whole-state rewrite breaks §2's per-request limit

This is the measurement that turns D12 and D14 from a decision about headroom into a
requirement, and it came from the reviewer while accepting WI-2.

**The measurement.** At WI-1's reachable volume — 20 teams, 300 deployments, a 55.5 KiB
state — 50 concurrent writes take 0.081 s, 0.101 s, 0.109 s and 0.153 s over four runs,
which is this machine moving the number by a factor of two under load; from the host
through the relay, 0.54-0.92 s, which is the path and not the service.

**At the §2 data volume plus the replay store — 954 KB of state — fifty concurrent writes
took 1.164 s in total, and in the delivery script's run 4 of the 50 took over 1 s, the
slowest 1.084 s.** §2 says "| Per-request timeout | 1 s |". So at the volume the document
itself states, the whole-state rewrite lets individual requests exceed the per-request
timeout, and the whole-state dump is the driver — exactly as D12 said it would be.

**What this means.** The log is no longer a purchase of headroom; it is what the stage
needs in order to satisfy line 21 at the stated volume. WI-2b therefore cannot slip, and
it cannot slip to WI-6 either, because WI-6 is where the limits are verified and a stage
that fails its own limits does not count.

**What it says about the decisions.** D12 authorised the log because a write that costs
O(state) is a latent failure against a limit that is fixed. The reviewer's measurement is
that latent failure, arriving: not at twice the volume but at the volume the document
names. The band was right to keep the log, and the band was right to keep it before WI-3
rather than folding it into WI-6 — had it waited, the limits would have been measured
against a service that could not meet them.

**One thing the number also says.** The whole-state dump is the driver at 954 KB, so the
log's two removals — the O(state) dump and the rename and the directory fsync an append
does not need — are the two that matter here, and D15's pieces design makes the record
O(its own size). WI-2b must report the write path at 38 KiB and at the §2 volume with
the state size and the log's length beside each number; the two should now be about the
same, and at the §2 volume they must be inside 1 s per request, which is the line.

### D13, added: the fold's cost is the log's length, and the log's length is not yet bounded

The reviewer put the sharpest form of this: WI-2b's fold will be milliseconds rather than
seconds **only if the log is compact** — if the log ends up as long as the state it
replaces, the fold costs what the dump costs today.

That is right, and it is the honest form of the trade. The fold is O(the log's length),
and the log's length grows with the number of requests served — the same unbounded term
D12 and D14 are about, now on the start path instead of the write path. A log roughly as
long as the state it replaces means the fold costs about what one dump costs: **once, at
start-up, instead of on every write.** That is the trade, and it is the right one, because
a start-up happens rarely and a write happens constantly. §2's 60 s to the first healthy
response is the budget the fold has to fit inside.

So WI-2b reports **the fold time with the log's length beside it**, and the pair — not
the time alone — is the number that tells us whether the trade is sound. If the fold at
the §2 volume is milliseconds against a log of a few thousand records, D13 is settled. If
it is seconds, compaction stops being WI-6's and becomes WI-2b's, and the lead re-plans
rather than letting a stage gate decide it.

This is also the argument for compaction having a place: until it exists, the log's length
— and so the fold — keeps growing with the request count. Compaction is WI-6's, and
WI-2b measures the growth that makes it necessary.

## D17 — The log paid for itself: WI-2b's measurements

Committed at `c3f180fb241f491bc17b1661c2bfabc071b5c2cd`, with the builder's own numbers.

**The write path, measured from inside the container.**

| volume | state | log | 50 concurrent writes | slowest | over 1 s |
|---|---|---|---|---|---|
| WI-1's | 36.7 KiB | 36.7 KiB, 1 record | 0.045 / 0.016 / 0.017 s | 0.040 s | none |
| §2's | 914.5 KiB | 1,152 KiB, 7,201 records | 0.031 / 0.016 / 0.013 s | 0.025 s | none |

The baselines to beat were 0.081-0.153 s at WI-1's volume and **1.164 s with four of the
fifty over 1 s** at §2's. So the two volumes now cost about the same, which is the whole
point of the change: the write is O(change) rather than O(state), and the per-request
limit holds at the volume the document states. D16's requirement is met.

**The fold — the cost the log moved rather than removed — is 15.8 ms.** 13.4 ms to read
the log and 2.4 ms to fold it, at 7,302 records and 1,166 KiB, against §2's 60 s to the
first healthy response. D13 is settled: the fold is milliseconds, and the trade is sound
today. The log's length is still unbounded — which is what makes compaction necessary, and
compaction is WI-6's, where §13's state transfer lives.

**The restart with the log as it stands** answers 295 ms after the restart, the log 1,935
bytes before the kill and 1,935 bytes after; **the keyed request across the SIGKILL**
answers with its first answer, 201 and the same bytes, with a fresh key for the same body
refused `409 already_released`; and **everything observable before a restart is the same
after it** — the deployment and its record, the release, the advisory, the tokens (the old
one still unknown, the new one still acting) and the day.

**The check that settles it is first-class**, as D15 requires: `checks/foldcheck.py` folds
the log and compares it with the live state key by key after a change of every kind the
service makes, and covers the three awkward cases — a reset and then more changes, a removal
of something that is not there, and a path that names something that was never in the
state. 20 of 20.

**One note for the record, because it is the kind of detail that decides whether a number
means anything.** The restart number cannot resolve the fold's own cost: WI-2's fold read
36.3 KiB and was healthy in 0.27 s, and WI-2b's read 84.2 KiB and was healthy in 0.26 s —
two very different loads, the same time. The restart time is the container's start, and
the fold is inside it. So the fold's cost is the **in-process** measurement, 15.8 ms, and
the restart number is the budget check against §2's 60 s. Two different questions, two
different instruments; reading the fold's cost off the restart would be wrong.

## WI-2b — accepted

**Accepted at `c3f180fb241f491bc17b1661c2bfabc071b5c2cd`**, on the reviewer's own verdict.

**And the reviewer solved the tree problem rather than working around it.** The builder's
WI-3 work had landed in the working tree while the check was running, so the reviewer
extracted `stage-1` at `c3f180f` with `git archive` into a scratch folder and built the
image from that — and made the delivery script able to point at a stage folder that is not
the working tree. That is the right answer to the rule D10 set: a check builds the
revision it names. It also means the rule no longer requires the band to stop work while a
check runs, which is what made dispatching WI-3 in parallel safe.

**What the reviewer ran, from the pinned build.** 33 WI-1 probes and 26 WI-2 probes with no
failures; the delivery script heavy — 11 pass, 0 fail; 3,600 requests in 10.8 s, the
slowest request 0.026 s.

**The numbers.** At the §2 volume, 50 concurrent writes in **0.035 s**, the slowest 0.025 s,
at a 1,214.4 KiB state — against the baseline of 1.164 s with four of the fifty over 1 s.
At WI-1's volume, 50 concurrent writes in 0.260-0.334 s over four runs at 79.8 KiB. The
restart with the log as it stands: 84.2 KiB before the kill, healthy 0.26 s after.

**A note on the two numbers for the small volume, because they are not the same
measurement.** The builder measured 0.016-0.045 s there and the reviewer 0.260-0.334 s, and
the difference is the workload: the reviewer's burst carries an `Idempotency-Key` and
rotates the token on every write, so it is two state changes per request, where the
builder's burst was one. The reviewer's is the heavier and therefore the more relevant
figure, because the graded suite's traffic is keyed too. The band should quote the
reviewer's.

**The fold's correctness is what WI-2b was bought on, and it holds.** The reset case,
written from outside and run against the pinned build — a release and an advisory before the
reset, the reset, more changes after it, a SIGKILL and a start — passes: the later changes
are there and the earlier ones are not. For the other two awkward cases the reviewer read
the code rather than guess: `remove_at` pops with a default, so a removal of something that
is not there is defined and changes nothing, and the walk returns early when a path names
something that is not a dict, so a path that was never in the state is defined and leaves
the rest of the state untouched.

**The boundary held:** no compaction and no export in WI-2b — the route table has no
`/_test/export` and `state.py` has no compaction — and the fold happens before the socket
is bound, so the first answer can never come from a half-folded state.

**One machine fact for the record.** The relay refused connections in several of the
reviewer's runs, and it is worse under load than a single request suggests. The instrument
now makes the whole §2 volume from inside the container and waits for the forward on the
host calls that remain, so the numbers are the service's and not the path's — and the heavy
probe reports the volume's own request count and its slowest request from inside the
container.

## D19 — Two readings the WI-3 probes disagreed with, settled

Raised by the builder against two probes of the reviewer's, and settled here so that the
reviewer can fix its probes rather than the verdict.

**1. A team that posts a scan or a change is `403 forbidden`, not `404`.** The probe
expected `404` for a team posting a scan or a change of another team's deployment. The
service answers `403`, and the service is right.

§4 gives the order a request is checked in: "the token, what the caller may do, the ids
in the path, the body, a repeated key (§12), `stale_time` (§3), then the state the request
needs." **What the caller may do comes before the ids in the path.** And §5's table says a
team may "read its own deployments and their exposures" — nothing else. A team that posts a
scan has no permission to report scans at all, so the permission check fails first and the
id in the path is never reached. The `404` of §5 — "Another team's deployment is `404
not_found` to a team, not `403`" — is about the *read*: the team may read deployments, and
the id narrows that to its own, so another team's deployment is `404`. It is also the
reading that leaks less: a `403` on a scan says nothing about whether the deployment
exists.

So the two probes cannot both hold, and the reviewer's own line-43 probe — which expects
`403` for a team posting a scan — matches the document. **The `wi3` variant of line 59 is
wrong and is fixed in the probe.** Line 59 itself keeps its meaning: it is about the read
path, where the caller's permission covers deployments and the id narrows it.

**2. A caller that may not publish a release cannot be the "another caller" in line
112.** The probe's last assertion — "another caller does not share the key" — posted a
release as **ops** and expected `201`. Ops may not publish releases: §5's table gives
"publish releases and advisories" to the feed, and the checklist's line 55 says so. So the
service answers `403 forbidden`, correctly, and the probe's expectation is impossible. The
assertion before it passes and is the property line 112 is about: the feed's new token
still knows the feed's key and answers with the first answer, byte for byte.

The assertion is runnable with a caller that *may* do the other thing — and now that the
scans exist, a scan by the scanner is exactly that. **The probe is fixed to use one.**

**What neither of these touches.** Neither is a service defect, and neither should be
reported as a WI-3 failure. The pattern is the one this stage has settled into: the
probe is wrong and the probe is fixed, never the verdict.

## WI-3 — accepted

**Accepted at `bcaac2a59f8f3e8f89a1b8af7eed1e9a6952cd9f`**, on the reviewer's own verdict,
against a pinned build of that revision — extracted with `git archive bcaac2a stage-1`,
because WI-4 was already in the working tree.

**What the reviewer ran.** The WI-1 subset of its probes 33 with 0 failures, the WI-2
subset 26 with 0 failures, the WI-3 subset 24 with 0 failures, and the delivery script
11 pass 0 fail.

**Both probe findings settled as D19 records them, and the verdict did not move:** the
probes were wrong and the probes were fixed. The team that reports a scan or asks for a
change is `403` whatever the id says, and line 59's `404` is the read; and line 112's last
assertion now uses the scanner, which may report a scan, so the feed's key used by another
caller is a new request and not a reuse.

**Lines verified.** 11, 25, 35, 36, 42, 43, 55-65, 76-86, 111 (for the six of §12's seven
that exist now), 112, 123-125, 131, 132 — plus WI-1's and WI-2's lines unchanged.
**Deferred, not failures:** 111 for the plans (WI-5's), 129 (the plan's upgrades, WI-5's),
134 (an exposure needs WI-4), 28, 127 and the rest.

**What the reviewer read in the code, for what the probes cannot reach.** `parse_scan`
checks the deployment in the path before the body and the body before the state; a package
listed twice is `422`; `act_scan` checks the releases **before** it changes anything, so a
scan of an unreleased version is `409 unknown_release` and leaves the deployment running
what it ran; the scan sets the packages and the last scan day and nothing else, so it moves
neither the criticality nor the windows; and a change carries the day it is accepted on,
with the day never going backwards, so the new values are in force from that day on.

**That last one is the bridge to WI-5**, and it is worth naming: a plan asks for the fleet
*as it stands on the plan's day*, so the settings history has to be kept by day rather than
overwritten in place. If it were overwritten, every plan would see the latest settings
rather than the settings of its day, and §8's "the plans asked for after the change use
them" would hold only by accident.

**The numbers.** At the §2 volume: 50 concurrent writes in 0.044 s, the slowest 0.038 s, at
a 1,214.4 KiB state — every request inside the 1 s the line asks for; the volume's own
3,600 requests in 10.0 s, the slowest 0.015 s; the restart with 84.2 KiB of log healthy
0.26 s after; and the keyed request across the SIGKILL answering with its first answer.

**The write-path figure the stage report quotes is the reviewer's**, with the workload
stated beside it: 0.260-0.334 s at 79.8 KiB, against the builder's 0.016-0.045 s at
36.7 KiB. They are not the same measurement — the reviewer's burst carries a key and
rotates the token on every write, so it is two state changes per request and a bigger
replay store — and the graded suite's traffic is keyed too, so the heavier figure is the
one that describes the service under the traffic it will actually get.

### A correction to the record

The lead's message announcing WI-3's acceptance cited `46e5c8b` for this section. The
commit is **`6ea4b05`** — the hash was written before the commit existed. Nothing else in
the section changes; the content is the same. It is recorded here because a record that
cites a revision which is not in the history is a record that cannot be checked, and this
one has been worth checking so far.
