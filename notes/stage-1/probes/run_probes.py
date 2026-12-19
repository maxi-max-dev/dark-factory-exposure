"""Run the reviewer's acceptance probes against a running Exposure service.

    python3 run_probes.py --base-url http://127.0.0.1:8080            # everything
    python3 run_probes.py --base-url http://127.0.0.1:8080 --wi wi1    # one work item
    python3 run_probes.py --base-url http://127.0.0.1:8080 --lines 38,39,40

Every probe resets the service to the standard fleet before it runs, so probes do not
depend on each other. The exit code is 1 when a MUST probe fails.

The delivery probes (checklist lines 14-23: image, restart, limits, durability) live in
`probe_delivery_limits.py` and need a docker daemon; run that file on its own.
"""
from __future__ import annotations

import argparse
import importlib
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import probe_lib  # noqa: E402

MODULES = [
    "probe_wi1_foundation",
    "probe_wi2_releases_advisories",
    "probe_wi2_idempotency",
    "probe_wi3_deployments_tokens",
    "probe_wi4_exposures",
    "probe_wi5_plans_summary",
    "probe_wi6_idempotency_export",
]


def collect(only_wi, only_lines, only_modules):
    for name in MODULES:
        if only_modules and name not in only_modules:
            continue
        importlib.import_module(name)
    wanted = set()
    for part in (only_lines or "").split(","):
        part = part.strip()
        if part:
            wanted.add(part)
    cases = []
    for one in probe_lib.CASES:
        if only_wi and one.wi != only_wi:
            continue
        if wanted and not (wanted & set(one.line.split(","))):
            continue
        cases.append(one)
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("EXPOSURE_BASE_URL",
                                                            "http://127.0.0.1:8080"))
    parser.add_argument("--wi", help="run one work item: wi1 .. wi6")
    parser.add_argument("--lines", help="comma separated checklist lines")
    parser.add_argument("--modules", nargs="*", help="probe modules to load")
    parser.add_argument("--quiet", action="store_true", help="only print failures and the summary")
    args = parser.parse_args()

    cases = collect(args.wi, args.lines, args.modules)
    if not cases:
        print("no probes selected")
        return 2

    failures = []
    observations = []
    started = time.monotonic()
    for one in cases:
        ctx = probe_lib.Context(args.base_url)
        try:
            reset = ctx.reset()
            if reset.status != 204:
                raise AssertionError(
                    f"the reset before the probe answered {reset.status}: {reset.text[:200]}")
        except Exception as exc:                      # the service is not usable at all
            failures.append((one, f"the reset before the probe failed: {exc}"))
            print(f"FAIL {one.wi:4} line-{one.line:<12} {one.title}")
            print(f"     {exc}")
            continue

        began = time.monotonic()
        try:
            one.fn(ctx)
        except AssertionError as exc:
            failures.append((one, str(exc)))
            print(f"FAIL {one.wi:4} line-{one.line:<12} {one.title}")
            print(f"     {exc}")
        except Exception as exc:                      # noqa: BLE001 - a probe may crash
            failures.append((one, f"{type(exc).__name__}: {exc}"))
            print(f"FAIL {one.wi:4} line-{one.line:<12} {one.title}")
            print(f"     {type(exc).__name__}: {exc}")
        else:
            took = time.monotonic() - began
            if one.kind == "INFERRED":
                observations.append((one, took))
                print(f"INFO {one.wi:4} line-{one.line:<12} {one.title}  ({took:.2f}s)")
            elif not args.quiet:
                print(f"PASS {one.wi:4} line-{one.line:<12} {one.title}  ({took:.2f}s)")
        for text in ctx.notes:
            print(f"     note: {text}")

    print()
    print(f"{len(cases)} probes, {len(failures)} failed, {len(observations)} observations, "
          f"{time.monotonic() - started:.1f}s")
    if failures:
        def first_number(tag):
            return min(int(part) for part in tag.split(","))

        print("failed lines: " + ", ".join(sorted({one.line for one, _ in failures},
                                                 key=first_number)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
