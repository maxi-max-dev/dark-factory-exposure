# Dark Factory — Exposure, built by a three-seat Band factory

**Team:** Max Huang (solo) · **Track:** `exposure` · **Event:** Starfield Labs Dark Factory

A software factory of three Claude Code seats running MiniMax-M3 in one Band Desktop
room — a lead, a builder and a reviewer — given the Exposure job once and left to build
it stage by stage without human input.

## How to read this repository

| Path | What it is |
|---|---|
| [`FACTORY.md`](FACTORY.md) | The factory: seats, setup, design choices, the quota wait-proxy, costs, how bad work is caught |
| [`mandates/`](mandates/) | One mandate per seat (`lead.md`, `builder.md`, `reviewer.md`), each naming harness, model and effort |
| [`factory/`](factory/) | The scripts and settings that stand the seats up, and the exact dispatch text |
| [`room.json`](room.json) | The whole room, downloaded unchanged from Band (Download full session) |
| [`usage.json`](usage.json) | Tokens per model, from `harness usage` |
| `stage-1/` … | One complete service per stage the band finished: source, `Dockerfile`, `RUN.md` |
| [`notes/`](notes/) | The band's working record: per-stage checklists, work items, decisions, reviewer probes |

## Result

- **Stage reached: stage 1.** `stage-1/` builds from its `Dockerfile` in a clean
  container, serves `/health`, and claims stage 1 on the shipped checks in isolated mode
  (4 of 8 pass on a fresh clone). Stages 2–4 were not started: the lead's stage gate keeps
  the next spec closed until stage 1 passes.
- **Built and accepted by the reviewer (4 of 7 work items):** the service foundation
  (validation, callers, tokens, days, retries with idempotency keys), versions, ranges,
  releases and advisories, a crash-safe append-only store that survives `SIGKILL`, and
  deployments, scans and changes. **Not built:** exposures, plans, summary and risk,
  export/import — the four failing shipped checks are exactly these endpoints.
- **Why it stopped there:** the seats ran on a quota-limited plan; a local wait-proxy kept
  them alive across every quota reset, but that left about 1 h 26 min of working time in
  43 h. See [`FACTORY.md`](FACTORY.md).

## The one human input

The run was dispatched once, at 2026-12-19 22:01 (UTC+10), with the text in
[`factory/dispatch.md`](factory/dispatch.md). No other human message was sent to the
room. Every commit under `stage-*/` and `notes/` was made by a seat.
