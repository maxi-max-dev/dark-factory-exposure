"""The write path, measured: fifty concurrent writes at a given volume.

    python3 checks/writepath.py <base-url> <state-dir> [releases] [advisories]

It resets the service to a fleet of 20 teams and 300 deployments, publishes the releases
and the advisories asked for, and then fires fifty concurrent writes at it. It reports
the state size and the log's length beside every number, because a number without the
size it was taken at says very little.

Run it inside the container, so that the numbers are the service's own and not the
machine's path to it:

    docker exec -i exposure-wi1 python3 - < checks/writepath.py http://127.0.0.1:8099 /data
"""
from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from exposure.state import Store, fold  # noqa: E402

WRITES = 50


def fleet(teams=20, deployments=300):
    """The reset body: the volume of spec §2."""
    return {"teams": [{"team_id": f"t{index}", "token": f"team-token-{index}"}
                      for index in range(teams)],
            "deployments": [{"deployment_id": f"d{index}", "team_id": f"t{index % teams}",
                             "criticality": (index % 5) + 1,
                             "windows": sorted({index % 7, (index + 3) % 7})}
                            for index in range(deployments)],
            "feed_token": "feed-token", "scanner_token": "scanner-token",
            "ops_token": "ops-token"}


def post(base, path, body, token="feed-token", key=None):
    """One request: the status, or None when it did not come back."""
    parsed = urllib.parse.urlsplit(base)
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=30)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    try:
        connection.request("POST", path, body=json.dumps(body).encode("utf-8"), headers=headers)
        answer = connection.getresponse()
        answer.read()
        return answer.status
    finally:
        connection.close()


def measure(base):
    """Fifty writes at once: the total, the slowest, and how many were over a second."""
    results = []
    lock = threading.Lock()

    def one(index):
        began = time.monotonic()
        status = post(base, "/releases",
                      {"package": f"burst{index}", "version": "1.0.0", "day": 1},
                      key=f"burst-key-{index}")
        with lock:
            results.append((status, time.monotonic() - began))

    threads = [threading.Thread(target=one, args=(index,)) for index in range(WRITES)]
    began = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    total = time.monotonic() - began
    within = sorted(within for _, within in results)
    over = sum(1 for within in within if within >= 1.0)
    wrong = [status for status, _ in results if status != 201]
    return total, within[-1], over, wrong


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099"
    folder = sys.argv[2] if len(sys.argv) > 2 else "/data"
    releases = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    advisories = int(sys.argv[4]) if len(sys.argv) > 4 else 0

    print(f"reset: {post(base, '/_test/reset', fleet(), token=None)}")
    for index in range(releases):
        post(base, "/releases", {"package": f"pkg{index // 30}", "version": f"1.0.{index % 30}",
                                 "day": 0}, key=f"rel-{index}")
    for index in range(advisories):
        post(base, "/advisories",
             {"advisory_id": f"A{index}", "package": f"pkg{index % 100}",
              "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
              "severity": 50, "likelihood": 100, "day": 0}, key=f"adv-{index}")

    log_path = os.path.join(folder, "state.log")
    store = Store(log_path)
    records = store.read_records()
    state = fold(records)
    size = len(json.dumps(state, separators=(",", ":")).encode("utf-8"))
    length = os.path.getsize(log_path) if os.path.exists(log_path) else 0
    print(f"state: {size / 1024:.1f} KiB   log: {length / 1024:.1f} KiB "
          f"({len(records)} records)")

    for run in range(3):
        total, worst, over, wrong = measure(base)
        records = store.read_records()
        state = fold(records)
        size = len(json.dumps(state, separators=(",", ":")).encode("utf-8"))
        length = os.path.getsize(log_path)
        print(f"run {run}: 50 concurrent writes in {total:.3f}s, the slowest {worst:.3f}s, "
              f"over 1s: {over}, wrong answers: {len(wrong)}   "
              f"state {size / 1024:.1f} KiB, log {length / 1024:.1f} KiB")


if __name__ == "__main__":
    main()
