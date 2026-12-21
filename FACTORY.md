# FACTORY.md — a three-seat factory on one budget model

This file is enough to stand the factory up again: who the seats are, how they are
configured, why the design looks the way it does, what it cost, and how it catches and
recovers from bad work. Every number below comes from `room.json`, `usage.json`, the
Git log or the proxy log of the submitted run.

## The seats

| Seat | Owns | Never does | Mandate |
|---|---|---|---|
| **Lead** (`@lead`) | the plan, the requirement checklist, every handoff, the accept/reject decision, the stage gate, the reports | writes product code or tests | [`mandates/lead.md`](mandates/lead.md) |
| **Builder** (`@builder`) | turning one work item at a time into committed, runnable code | edits the reviewer's probes, argues a rejection away | [`mandates/builder.md`](mandates/builder.md) |
| **Reviewer** (`@reviewer`) | independent acceptance probes written from the spec before code exists; running the official check in the judges' mode; line-by-line review | edits product code, grades its own probes | [`mandates/reviewer.md`](mandates/reviewer.md) |

All three run the same harness and model:

```
Harness: Claude Code
Model: MiniMax-M3
Provider: MiniMax (hosted, Anthropic-compatible API at api.minimaxi.com)
Effort: high
```

One model for all seats was a budget decision (one Token Plan), not a claim that it is
the best split. The independence between seats comes from **what each one is given and
allowed to do**, not from different models: the reviewer writes its probes from the
requirement text before it sees code, and it may not touch product code.

## How a stage runs

1. The human dispatches the whole job once (the exact text is in
   [`factory/dispatch.md`](factory/dispatch.md)). Nothing else is sent to the room.
2. `@lead` opens only the current stage's spec, writes `notes/stage-N/checklist.md`
   (one numbered line per testable requirement, each quoting its sentence) and a work-item
   list in dependency order, and commits both.
3. For each work item `@lead` pastes the **full requirement text**, the work item and its
   checklist lines to `@builder`, and at the same time the same text to `@reviewer`, who
   writes probes before any implementation exists.
4. `@builder` commits and posts the full revision. `@reviewer` checks out that revision,
   builds it from its `RUN.md`, runs the official check and its own probes, and reports
   pass/fail per checklist line with evidence.
5. `@lead` accepts only with a named revision and the checklist lines verified; a
   rejection goes back to `@builder` with the exact command and output.
6. **Stage gate:** the next spec is not opened until the official check, in isolated mode,
   claims the current stage. The gate overrides every cycle limit: the band keeps fixing
   from the failing log. Only inside a passing stage does a work item get the
   three-cycle limit (after which `@lead` records an accepted gap in
   `notes/stage-N/decisions.md`). Then the folder is copied forward and frozen.

Everything a seat decided is in `notes/`: checklists, work items, the lead's decisions and
the builder's readings of ambiguous requirements, and the reviewer's probes.

## Setup (reproducible)

Files in [`factory/`](factory/):

- `create-seats.sh` — creates the three Band Desktop seats (Claude Code harness,
  `dontAsk` permissions, no web tools, own Git identity, instructions file linked live to
  the mandate). Each seat gets its own `--session`, otherwise Band refuses a second
  identity in the same workspace.
- `seat-claude.sh` — the runtime wrapper Band spawns. It loads **only project/local
  settings** (`--setting-sources project,local`), so no user-level `CLAUDE.md`, hooks,
  skills or memory leak into a seat — those would count as unpublished mandate text.
  It reads the provider endpoint and key from a file outside the workspace and refuses
  to start without one, so a seat can never fall back to another login.
- `seat-settings.json` — the workspace `.claude/settings.json`: an allow-list
  (read, edit inside the workspace, shell) plus a deny-list (web tools, `git push`, history
  rewriting, `gh`, `ssh`, account and agent management in the Band CLI, reading
  credential folders). The workspace must be marked trusted in Claude Code, or the
  allow-list is silently ignored and `dontAsk` denies every non-read-only command.
- `wait-proxy.py` — see below.

Machine: one Mac (Apple silicon), Docker via colima, the harness venv and Playwright
browser on an external disk.

## Design choices and what they cost

- **Checklist first, quoting the spec.** The shipped checks are 3–9% of the graded tests,
  so the lead turns every MUST, limit, error case and tie-break into a numbered line before
  any code. Cost: a slower start to each stage; benefit: the reviewer has something to
  check that is not the shipped tests.
- **Probes before code.** The reviewer cannot anchor on the implementation. Cost: probes
  sometimes encode a misreading; the mandate makes the reviewer fix the probe, not the
  verdict, and several commits in the log do exactly that.
- **Full text in every handoff.** No "see message #12". Long handoffs, but a seat that
  restarts or loses context can still act on the handoff alone.
- **Hard stage gate.** Later stages only count if earlier ones do, so the band never
  trades a passing stage 1 for a half-built stage 2.
- **One cheap model, rate-limited.** See the next section; it is the dominant cost of
  this factory, measured in wall-clock time rather than money.

## Running on a quota-limited provider: the wait-proxy

The seats ran on a MiniMax Token Plan, which allows a fixed amount of use per 5-hour
window. Three seats exhausted a window in 10–25 minutes and then got HTTP 429 until the
window reset. Out of the box this breaks a dark-factory run: Claude Code ends the turn
on that error, the seat goes silent, and only a human message could wake it — which the
rules forbid.

`factory/wait-proxy.py` is a local pass-through proxy between every seat and the provider.
When the provider answers 429 (or a transient 5xx), the proxy holds the request and
retries with back-off until the window resets; for streaming requests it answers at once
and sends SSE `ping` events while it waits, so no client idle timeout fires. The seat sees
one slow model response, not an error, and carries on by itself. `seat-claude.sh` starts
the proxy if it is not running and points the seat at it.

What it cost: delivery time includes every wait. Measured in this run: about **1 h 26 min
of seat working time, in 10 quota windows, inside 43 h of wall-clock time**. The windows
lasted 4–23 minutes each; the factory never lost a turn to a quota error, but it spent
97% of the run waiting. This is the factory's main weakness and the first thing to
change: a provider plan sized for three concurrent seats, or one seat fewer on the cheap
plan, would have the same mandates finish far more of the job.

What we tried first and why it failed:

1. Raising `CLAUDE_CODE_MAX_RETRIES` — the quota error ended the turn anyway.
2. A proxy that held requests silently — Claude Code abandons a stream after 5 minutes
   without data. Fixed by SSE pings plus `CLAUDE_STREAM_IDLE_TIMEOUT_MS` /
   `API_FORCE_IDLE_TIMEOUT=0`.
3. In practice runs, an untrusted workspace made `dontAsk` deny `python3`, `git` and
   `docker`; the seats burned turns reasoning about denials. Fixed by trusting the
   workspace folder.

## How the factory catches and recovers from bad work

- The reviewer rejects with the failing checklist line, the command and its output; the
  builder fixes exactly that and hands off a new revision. **Example from this run:**
  WI-1 passed every shipped sample check, and the reviewer still rejected it
  (2026-12-19 16:10 UTC, revision `2a47eeb`) on checklist line 19, *"The service must
  answer up to 50 requests in flight at once"*: inside the service's own container, 9 of
  50 concurrent requests took over 1 s. The reviewer traced it to one line — the listen
  backlog was set after the socket was bound, so it stayed at 5 — proved the fix on a
  scratch copy outside the repository, and disagreed in the open with the lead's earlier
  reading that blamed the Docker relay. The builder committed the fix (`6cab8ef`), the
  reviewer re-ran the burst and accepted at 21:03 UTC.
- Measured limits change the plan, not just the code. The reviewer's write-path
  probe showed that rewriting the whole state on every request would break the
  per-request time limit at the volume the spec states (decision D16); the lead split a
  new work item, WI-2b, which turned the store into an append-only log, and the reviewer
  accepted it only after a SIGKILL-and-restart probe returned the same bytes for a keyed
  replay.
- Probes that were themselves wrong are corrected in the open (commits titled
  "Stage 1 probes: …"), so a wrong probe does not turn into a wrong rejection.
- The stage gate stops the band from opening a later spec on top of a failing stage.
- If the band cannot proceed, the lead records the blocker and the evidence as the stage
  outcome instead of waiting for a human.

## Measured time and spend

| | Value |
|---|---|
| Dispatch → last seat message | 2026-12-19 12:01 → 2026-12-21 07:05 UTC (43 h 04 min) |
| Seat working time (excluding quota waits) | ≈ 1 h 26 min, in 10 windows |
| Room | 1 human message; 92 seat messages, 1,172 tool calls |
| Work items | stage 1 split into 7 (WI-1, WI-2, WI-2b, WI-3 … WI-6); 4 accepted (WI-1, WI-2, WI-2b, WI-3), 1 rejection caught and fixed |
| Stages claimed (isolated, shipped checks) | stage 1 claimed on the shipped checks, 4 of 8 pass (`harness run --all --mode isolated` on a fresh clone); the 4 failures are the endpoints of the work items not yet built (exposures, plans, summary) |
| Tokens (MiniMax-M3, 3 seats) | 2.73 M input, 361 M cache read, 1.07 M output — `usage.json` |
| Spend | MiniMax Token Plan (flat subscription); no per-token charges |

## Reusing it

Point the dispatch at a different spec folder and result repository. Nothing in the
mandates names this track; they describe roles, handoffs, evidence and the stage gate.
