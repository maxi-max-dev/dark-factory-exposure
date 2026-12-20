# Acceptance probes — Exposure, stage 1

Independent probes for the checklist in `../checklist.md`, written from the requirement
text alone (`challenges/exposure/spec/stage-1.md`) before any implementation of this
stage existed. They send requests and read answers; they never look inside the service.

Nothing to install: the standard library of any Python 3.11 or newer.

```
python3 run_probes.py --base-url http://127.0.0.1:8080            # every probe
python3 run_probes.py --base-url http://127.0.0.1:8080 --wi wi1    # one work item
python3 run_probes.py --base-url http://127.0.0.1:8080 --lines 38,39,40
python3 probe_delivery_limits.py                                   # the image and the limits
python3 probe_delivery_limits.py --heavy                           # and the data volume
```

Every probe resets the service to the standard fleet first (two teams `t1` and `t2`, two
deployments `d1` and `d2`), so the probes do not depend on each other. The exit code is
1 when a MUST probe fails. A probe marked `INFERRED` is an observation, not a verdict:
it prints what the service answered and never fails the run.

A response may carry more than the document names — the reference simulator in
`challenges/exposure/test/world_1.py` compares only the fields it names. The probes
follow that: they check that the named fields are there and carry the right value, not
that nothing else is.

## The files

| file | what it holds |
|---|---|
| `probe_lib.py` | the HTTP client, the standard fleet, the registry of probes and the helpers for versions, ranges, fix-by days and weights |
| `run_probes.py` | the runner |
| `probe_wi1_foundation.py` | the foundation: health, the error envelope, validation, the day rules, the callers, the reset |
| `probe_wi2_releases_advisories.py` | versions, ranges, releases, advisories |
| `probe_wi3_deployments_tokens.py` | deployments, scans, changes, new tokens, the roles |
| `probe_wi4_exposures.py` | the exposure model and `GET /exposures` |
| `probe_wi5_plans_summary.py` | plans, the summary, the risk |
| `probe_wi6_idempotency_export.py` | retries, export and import |
| `probe_delivery_limits.py` | the Dockerfile, the run, the limits, the restart (needs a docker daemon) |

The delivery probes build the image from the stage folder **in the working tree**, so
the tree has to be at the revision under review when they run. They start the container
the way the judges do (`-e PORT=<port>`, a published port, `--cpus 2 --memory 3g`) and
measure it **from inside the service's own container**, so a number describes the service
and not the port relay in front of it. The burst from the host is reported as well, for
the record: on this machine the relay path makes a *write* many times slower than a read,
so a number taken from the host is a number about the path.

### Pin the tree before any check

The harness's own `--repo` mode builds the image from the working tree as well, so a
check run against a dirty tree scores a tree nobody accepted. Before a check, in the
result repository:

```sh
git status --short          # nothing but the notes you mean to change
git rev-parse HEAD          # the revision under review
```

The same holds for the delivery probes: they build what is in the tree, not what was
committed. A review that names a revision has to build that revision.

The `wi` tag of a probe says which work item brings the endpoint it needs alive. Until
that work item lands, the probe cannot run: `--wi wi1` runs the probes of WI-1 only.

## Which checklist line each probe covers

| line | probe | work item |
|---|---|---|
| 1 | `wi4:exposure_follows_the_version` | wi4 |
| 2 | `wi4:only_the_scan_changes_what_runs` | wi4 |
| 3 | `wi5:plan_follows_the_windows` | wi5 |
| 4 | `wi5:plan_follows_the_packages` | wi5 |
| 5, 130 | `wi5:plan_upgrades_to_a_newer_release` | wi5 |
| 6 | `wi5:plan_respects_the_slots` | wi5 |
| 7 | `wi5:plan_one_upgrade_per_deployment_and_package` | wi5 |
| 8 | `wi5:plan_fills_the_slots` | wi5 |
| 9 | `wi4:fix_by_never_moves` | wi4 |
| 10 | `wi1:days_are_integers` | wi2 |
| 11 | `wi3:deployment_must_exist` | wi3 |
| 12 | `wi4:exposure_opens_and_closes` | wi4 |
| 13 | `wi4:exposure_reopens` | wi4 |
| 14 | `delivery:delivery_files` | — |
| 15 | `delivery:build_and_start` and the container start | — |
| 16 | `delivery:no_outbound_network` | — |
| 17 | `delivery:` the whole workload runs inside `--cpus 2 --memory 3g` | — |
| 18 | `delivery:healthy_in_time` | — |
| 19 | `delivery:concurrency` | — |
| 20 | `delivery:data_volume` | — |
| 21 | `delivery:request_time` | — |
| 22 | `delivery:survives_a_kill` (the disk is kept) | — |
| 23 | `delivery:survives_a_kill` | — |
| 24 | `wi1:state_changes_need_a_day` | wi2 |
| 25 | `wi1:day_comes_from_the_request`, `wi3:days_come_from_the_request` | wi2, wi3 |
| 26 | `wi1:stale_day_is_refused` | wi2 |
| 27 | `wi1:only_success_raises_the_day` | wi2 |
| 28 | `wi5:windows_are_a_mod_seven` | wi5 |
| 29 | `wi2:version_shape` | wi2 |
| 30 | `wi2:versions_compare_numerically`, `wi2:newer_version_is_newer` | wi2, wi5 |
| 31 | `wi2:other_text_is_422` | wi2 |
| 32 | `wi2:range_shape` | wi2 |
| 33 | `wi2:range_predicate` | wi4 |
| 34 | `wi2:introduced_must_be_older` | wi2 |
| 35 | `wi3:package_names` | wi2 |
| 36 | `wi3:ids` | wi2 |
| 37 | `wi4:ids_compare_as_strings` | wi4 |
| 38 | `wi1:health_is_200` | wi1 |
| 39 | `wi1:error_envelope` | wi1 |
| 40 | `wi1:bad_bodies_are_422` | wi1 |
| 41 | `wi1:unknown_fields_are_422` | wi1 |
| 42 | `wi1:unknown_id_in_path` | wi3 |
| 43 | `wi1:checks_happen_in_order`, `wi6:key_before_day_and_state` | wi3, wi6 |
| 44 | `wi1:reset_answers_204` | wi1 |
| 45 | `wi1:invalid_reset_changes_nothing` | wi3 |
| 46 | `wi1:reset_body_shape` | wi1 |
| 47 | `wi1:ids_and_tokens_are_unique` (+ one `INFERRED`) | wi1 |
| 48 | `wi1:criticality_range` | wi1 |
| 49 | `wi1:windows_shape` | wi1 |
| 50 | `wi1:deployment_team_must_exist` | wi1 |
| 51 | `wi1:reset_clears_everything` | wi5 |
| 52 | `wi1:endpoints_need_a_token` | wi3 |
| 53 | `wi1:missing_or_unknown_token` | wi3 |
| 54 | `wi1:known_token_wrong_role` | wi3 |
| 55 | `wi3:feed_may`, `wi3:feed_may_not_plan_or_summarise` | wi3, wi5 |
| 56 | `wi3:scanner_may`, `wi3:scanner_may_not_plan_or_summarise` | wi3, wi5 |
| 57 | `wi3:team_may`, `wi3:team_may_not_summarise_or_plan` | wi4, wi5 |
| 58 | `wi3:ops_may` | wi5 |
| 59 | `wi3:other_team_is_not_found` | wi3 |
| 60 | `wi3:new_token` | wi3 |
| 61 | `wi3:token_body_names_one_target` (+ one `INFERRED`) | wi3 |
| 62 | `wi3:unknown_team` | wi3 |
| 63 | `wi3:token_taken` | wi3 |
| 64 | `wi3:token_rotates` | wi3 |
| 65 | `wi3:token_is_not_repeated` | wi3 |
| 66 | `wi2:release_is_echoed` | wi2 |
| 67 | `wi2:package_exists_after_a_release` | wi3 |
| 68 | `wi2:release_twice` | wi2 |
| 69 | `wi2:advisory_ranges_and_numbers` | wi2 |
| 70 | `wi2:advisory_without_a_release` | wi2 |
| 71 | `wi2:advisory_twice` | wi2 |
| 72 | `wi2:advisory_shape` | wi2 |
| 73 | `wi2:flag_exploited` | wi2 |
| 74 | `wi2:flag_exploited_twice` | wi2 |
| 75 | `wi2:read_advisory` | wi2 |
| 76 | `wi3:scan_answers_200` | wi3 |
| 77 | `wi3:scan_replaces` | wi3 |
| 78 | `wi3:package_twice_in_a_scan` | wi3 |
| 79 | `wi3:unknown_release` | wi3 |
| 80 | `wi3:read_deployment` | wi3 |
| 81 | `wi3:packages_are_ordered` | wi3 |
| 82 | `wi3:last_scan_day` | wi3 |
| 83 | `wi3:change_answers_200` | wi3 |
| 84 | `wi3:change_shape` | wi3 |
| 85 | `wi3:change_takes_effect` | wi4 |
| 86 | `wi3:change_does_not_move_fix_by` | wi4 |
| 87 | `wi4:exposure_shape` | wi4 |
| 88 | `wi4:exposure_version` | wi4 |
| 89 | `wi4:fix_by_table`, `wi5:fix_by_of_an_open_exposure` | wi4, wi5 |
| 90 | `wi4:exposure_exploited` | wi4 |
| 91 | `wi4:exposure_overdue` | wi4 |
| 92 | `wi4:exposures_envelope` | wi4 |
| 93 | `wi4:exposures_are_ordered` | wi4 |
| 94 | `wi4:team_sees_its_own` | wi4 |
| 95 | `wi4:exposures_query` | wi4 |
| 96 | `wi4:after_continues` | wi4 |
| 97 | `wi4:exposures_unknown_deployment` | wi4 |
| 98 | `wi4:exposures_bad_parameters` | wi4 |
| 99, 129 | `wi5:plan_shape` | wi5 |
| 100 | `wi5:slots_range` | wi5 |
| 101 | `wi5:plan_follows_the_rules` | wi5 |
| 102 | `wi5:one_plan_per_day` | wi5 |
| 103 | `wi5:upgrade_closes_the_exposure` | wi5 |
| 104 | `wi5:plan_changes_nothing` | wi5 |
| 105 | `wi5:weight_formula` | wi5 |
| 106 | `wi5:weight_uses_the_criticality` | wi5 |
| 107 | `wi5:summary_shape` | wi5 |
| 108 | `wi5:exploited_open` | wi5 |
| 109 | `wi5:risk_is_the_sum` | wi5 |
| 111 | `wi6:idempotency_key_required` | wi6 |
| 112 | `wi6:keys_belong_to_the_caller` | wi6 |
| 113 | `wi6:same_key_same_body` | wi6 |
| 114 | `wi6:a_refusal_is_remembered` | wi6 |
| 115 | `wi6:key_reuse` | wi6 |
| 116 | `wi6:repeat_before_stale` | wi6 |
| 117 | `delivery:survives_a_kill` (the remembered key after the restart) | wi6 |
| 118 | `wi6:export_holds_the_state` | wi6 |
| 119 | `wi6:import_answers_204` | wi6 |
| 120 | `wi6:import_restores_the_service` | wi6 |
| 121 | `wi6:import_of_a_foreign_document` | wi6 |
| 123 | `wi1:equal_day_is_accepted` | wi2 |
| 124 | `wi1:refusals_do_not_raise_the_day` | wi2 |
| 125 | `wi1:no_key_needed_outside_the_seven` | wi3 |
| 126 | `wi1:health_and_test_endpoints_ignore_tokens` | wi1 |
| 127 | `wi1:error_codes_are_exact` | wi6 |
| 128 | `wi4:has_more_is_exact` | wi4 |
| 131 | `wi3:scan_and_change_are_separate` | wi3 |
| 132 | `wi3:scan_order_does_not_matter` | wi3 |
| 133 | `wi1:unscanned_deployment_is_exposed_to_nothing` | wi4 |
| 134 | `wi2:advisory_for_an_unused_package` | wi4 |
| 135 | `wi5:weight_factors` | wi5 |
| 136 | `wi5:overdue_uses_the_same_comparison` | wi5 |

## The lines with no probe

- **110 — the quarter's loss.** The service exposes no loss: §11 defines it as a measure
  over a quarter, and nothing in the API answers it. It can be computed outside the
  service from the plans and the exposures, but there is nothing to compare it against,
  so a probe would only measure my own arithmetic. It is the judge's number, and the
  review compares it with the harness.
- **122 — the policy of §14.** It is "a starting point, not a requirement". A plan is
  never refused for departing from it, so there is nothing to probe.
- **17 (2 vCPU, 3 GiB) and 16 (no outbound network) are only partly probeable.** The
  delivery probes run the whole workload inside a container limited to `--cpus 2
  --memory 3g`, and they run the service in a container with no network at all to show
  it needs none. From outside the container one cannot measure the memory of the
  process to the byte, nor prove that no packet ever leaves it.

## The lines of WI-1 that cannot be exercised before WI-2 and WI-3

WI-1 brings the foundation but no endpoint that carries a `day` and no endpoint that
needs a token. These lines of the WI-1 list therefore have a probe that cannot run
until a later work item lands:

- 24, 25, 26, 27, 28, 123, 124 — the day rules need a request that changes state
  (`POST /releases` arrives with WI-2, `POST /plans` with WI-5).
- 42, 52, 53, 54, 125, 127 — the token and the roles need an endpoint that is not
  `/health` and not `/_test/` (`POST /deployments/{id}/scans` arrives with WI-3).
- 43 — the order of the checks needs both a path id and a body (WI-3 for the path,
  WI-6 for the repeated key).
- 45 — "an invalid reset changes nothing" needs a readable endpoint (WI-3).
- 51 — "after a reset nothing is left" needs the endpoints of WI-2 to WI-5.
- 133 — a deployment that was never scanned is exposed to nothing needs
  `GET /exposures` (WI-4).

The other WI-1 lines (38-41, 44, 46-50, 126) run against `/health` and
`POST /_test/reset` alone.

## The readings the probes take where the document leaves room

- **Line 50 — a deployment whose `team_id` is not a listed team is `422`, not `404`.**
  §4 lists the rule inside the reset body and says that an invalid body is
  `422 validation_failed` and changes nothing.
- **Line 61 — the body of `POST /tokens` names exactly one target.** The target is one
  of `role`, `feed`, `scanner` or `team_id`; two targets or none is `422`. The example
  of §5 (`team_id`, `token`, `day`) is the team, and `role` with the value `feed` or
  `scanner` is the two other callers: any other value of `role` is `422`, since a
  token for a caller that does not exist has no meaning. The document does not say what
  the `feed` and `scanner` fields may hold, so the probe for them is an observation,
  not a verdict.
- **Line 47 — the ids are unique per kind.** A deployment id that repeats a team id is
  allowed by this reading; two teams or two deployments with the same id are not. The
  probe for the first is an observation.
- **Line 34 — `introduced` must be older than `fixed`.** Both the newer and the equal
  case are `422 validation_failed`.
- **Line 8 — a plan may make fewer upgrades than slots whenever no allowed upgrade
  would close an open exposure.** The probe does not require the plan to be empty in
  that case: upgrading to a newer release that does not close the exposure is allowed
  by rule 3. What the probe requires is the other direction: when an allowed upgrade
  would close an open exposure, the plan may not leave it out.
- **The version a plan aims at is the service's choice.** Rule 3 only asks for a
  released version newer than the one the deployment runs, and the policy of §14 asks
  for the *oldest* qualifying one, which the document does not make a requirement. The
  probes therefore never require a particular target. One observation prints what a
  plan aimed at and whether carrying it out would open an exposure to another advisory
  on the same package: a target outside every range of that package closes every open
  exposure on it at once, and opens nothing new.

## What the probes do not cover

They cannot see how the service stores its state, how fast it writes it to disk, or
whether it is the kind of code that special-cases a test input. Those are read in the
change when a handoff arrives, and the delivery probes give the hard evidence: a
container that is killed with `SIGKILL` must come back with every answer it ever gave
still true.
