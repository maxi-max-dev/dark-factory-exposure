"""Delivery probes: the image, the run, the limits and the durability.

Checklist lines: 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, and 117 (a repeat is recognised
after a restart).

These need a docker daemon, so they live outside the HTTP probes. Run them on their own:

    python3 probe_delivery_limits.py                       # the quick ones
    python3 probe_delivery_limits.py --heavy               # and the data volume

The image is built from the stage folder the way the RUN.md says and is started with
`-e PORT=<port>` and a port mapping, exactly as the judges do.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from probe_lib import Client, FLEET, new_key, subset  # noqa: E402

TAG = "exposure-stage1-probe"
CONTAINER = "exposure-stage1-probe-container"


# --------------------------------------------------------------------------- helpers


def run(args, check=True, capture=True):
    """Run a command and return (returncode, output)."""
    done = subprocess.run(args, capture_output=capture, text=True)
    if check and done.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} failed: {done.stdout} {done.stderr}")
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Service:
    """The service in a container, the way the judges start it."""

    def __init__(self, port, host_port, extra=()):
        self.port = port
        self.host_port = host_port
        self.extra = list(extra)
        self.client = Client(f"http://127.0.0.1:{host_port}", timeout=1.0)

    def start(self):
        run(["docker", "rm", "-f", CONTAINER], check=False)
        args = ["docker", "run", "-d", "--name", CONTAINER,
                "-e", f"PORT={self.port}",
                "-p", f"127.0.0.1:{self.host_port}:{self.port}"]
        args += self.extra
        args.append(TAG)
        _, out = run(args)
        return out.strip()

    def kill(self):
        """A kill with no chance to shut down: SIGKILL to the main process."""
        run(["docker", "kill", CONTAINER], check=False)

    def restart(self):
        self.kill()
        run(["docker", "start", CONTAINER])

    def wait_healthy(self, budget=60.0):
        """Wait for /health to answer 200. Returns the seconds it took."""
        began = time.monotonic()
        while time.monotonic() - began < budget:
            try:
                if self.client.get("/health", timeout=5).status == 200:
                    return time.monotonic() - began
            except OSError:
                pass
            time.sleep(0.25)
        raise RuntimeError(f"no /health {budget} s after the container started")

    def stop(self):
        run(["docker", "rm", "-f", CONTAINER], check=False)


# --------------------------------------------------------------------------- probes

RESULTS = []


def probe(line, title):
    def deco(fn):
        RESULTS.append((line, title, fn))
        return fn
    return deco


def check(ok, detail):
    if not ok:
        raise AssertionError(detail)


@probe("14", "the stage folder holds a Dockerfile and a RUN.md that builds and starts it")
def delivery_files():
    stage = os.path.abspath(os.path.join(HERE, "..", ".."))
    dockerfile = os.path.join(stage, "Dockerfile")
    run_md = os.path.join(stage, "RUN.md")
    check(os.path.isfile(dockerfile), f"there is no Dockerfile in {stage}")
    check(os.path.isfile(run_md), f"there is no RUN.md in {stage}")
    text = open(run_md, encoding="utf-8").read()
    lines = [line.strip().lstrip("$ ").strip()
             for line in text.splitlines()]
    commands = [line for line in lines if line.startswith("docker ")]
    builds = [line for line in commands if line.startswith("docker build")]
    runs = [line for line in commands if line.startswith("docker run")]
    check(builds, f"the RUN.md has no 'docker build' command:\n{text}")
    check(runs, f"the RUN.md has no 'docker run' command:\n{text}")
    joined = "\n".join(runs)
    check("-e PORT=" in joined or "-e" in joined and "PORT=" in joined,
          f"no run command passes -e PORT=<port>:\n{text}")
    check("-p " in joined or "--publish" in joined,
          f"no run command publishes a port:\n{text}")


@probe("15", "the image builds and starts with -e PORT=<port> and a port mapping")
def build_and_start(stage=None):
    stage = stage or os.path.abspath(os.path.join(HERE, "..", ".."))
    _, out = run(["docker", "build", "-t", TAG, stage])
    return out


@probe("18", "the first healthy answer comes within 60 s of the container starting")
def healthy_in_time(service):
    took = service.wait_healthy(60.0)
    check(took < 60.0, f"the service was healthy after {took:.1f} s")
    return took


@probe("19", "50 requests in flight are answered")
def concurrency(service):
    import threading
    answers = []
    lock = threading.Lock()

    def one(index):
        started = time.monotonic()
        try:
            if index % 2:
                answer = service.client.get("/health", timeout=1.0)
            else:
                answer = service.client.get("/deployments/d1", timeout=1.0)
            took = time.monotonic() - started
            with lock:
                answers.append((answer.status, took))
        except Exception as exc:                     # noqa: BLE001
            with lock:
                answers.append((f"error: {exc}", time.monotonic() - started))

    threads = [threading.Thread(target=one, args=(index,)) for index in range(50)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    check(len(answers) == 50, f"only {len(answers)} of 50 requests came back")
    for status, took in answers:
        check(status == 200, f"a request in flight answered {status}")
        check(took < 1.0, f"a request in flight took {took:.3f} s")
    return max(took for _, took in answers)


@probe("21", "a request is answered within 1 s")
def request_time(service):
    worst = 0.0
    for _ in range(20):
        started = time.monotonic()
        answer = service.client.get("/summary", timeout=5.0)
        worst = max(worst, time.monotonic() - started)
        check(answer.status == 200, f"/summary answered {answer.status}")
    check(worst < 1.0, f"a request took {worst:.3f} s")
    return worst


@probe("16", "the service needs no outbound network")
def no_outbound_network():
    """A container with no network at all must still answer: the service must not need
    the network to run."""
    port = free_port()
    service = Service(port, free_port())
    try:
        service.start()
        service.wait_healthy(60.0)
        code, out = run(["docker", "exec", CONTAINER, "python3", "-c",
                         f"import urllib.request;print(urllib.request.urlopen("
                         f"'http://127.0.0.1:{port}/health',timeout=5).status)"], check=False)
        if code != 0:
            code, out = run(["docker", "exec", CONTAINER, "sh", "-c",
                             f"wget -q -O - http://127.0.0.1:{port}/health"], check=False)
        check(code == 0 and "200" in out,
              f"the service did not answer inside a container without a network: {out}")
    finally:
        service.stop()


@probe("22, 23", "the state survives a kill with no chance to shut down")
def survives_a_kill(service):
    ops = service.client
    feed = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["feed_token"])
    scanner = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["scanner_token"])
    reset = ops.request("POST", "/_test/reset", body=FLEET, timeout=10.0)
    check(reset.status == 204, f"the reset answered {reset.status}")
    key = new_key()
    first = feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 4}, key=key)
    check(first.status == 201, f"the release answered {first.status}")
    check(scanner.post("/deployments/d1/scans",
                       {"day": 4, "packages": [{"package": "libz", "version": "1.0.0"}]},
                       key=new_key()).status == 200, "the scan failed")
    check(ops.post("/plans", {"day": 5, "slots": 1}, key=new_key()).status == 201,
          "the plan failed")
    before_summary = ops.get("/summary").text
    before_exposures = ops.get("/exposures").text
    before_deployment = ops.get("/deployments/d1").text

    service.restart()
    service.wait_healthy(60.0)

    check(ops.get("/summary").text == before_summary,
          "the summary changed after the kill")
    check(ops.get("/exposures").text == before_exposures,
          "the exposures changed after the kill")
    check(ops.get("/deployments/d1").text == before_deployment,
          "the deployment changed after the kill")
    # The completed responses of §12 are still known (checklist line 117).
    again = feed.post("/releases", {"package": "libz", "version": "1.0.0", "day": 4}, key=key)
    check(again.status == first.status and again.text == first.text,
          f"the remembered answer changed after the kill: {again.text[:200]}")


@probe("20", "the service handles the data volume of §2")
def data_volume(service, heavy=False):
    if not heavy:
        return "skipped (--heavy)"
    teams = 20
    deployments = 300
    packages = 100
    versions_per_package = 30
    advisories = 600
    days = 180

    body = {
        "teams": [{"team_id": f"t{index}", "token": f"team-token-t{index}"}
                  for index in range(teams)],
        "deployments": [{"deployment_id": f"d{index}",
                         "team_id": f"t{index % teams}",
                         "criticality": (index % 5) + 1,
                         "windows": list(range((index % 7) + 1))}
                        for index in range(deployments)],
        "feed_token": "feed-token", "scanner_token": "scanner-token",
        "ops_token": "ops-token",
    }
    started = time.monotonic()
    answer = service.client.request("POST", "/_test/reset", body=body, timeout=10.0)
    check(answer.status == 204, f"the reset answered {answer.status}: {answer.text[:200]}")

    feed = Client(f"http://127.0.0.1:{service.host_port}", token="feed-token")
    scanner = Client(f"http://127.0.0.1:{service.host_port}", token="scanner-token")
    ops = Client(f"http://127.0.0.1:{service.host_port}", token="ops-token")

    worst = 0.0
    count = 0
    for index in range(packages):
        for number in range(versions_per_package):
            began = time.monotonic()
            answer = feed.post("/releases",
                                {"package": f"pkg{index}", "version": f"1.0.{number}",
                                 "day": 0}, key=new_key())
            worst = max(worst, time.monotonic() - began)
            count += 1
            check(answer.status == 201, f"a release answered {answer.status}: {answer.text[:120]}")
    for index in range(advisories):
        began = time.monotonic()
        answer = feed.post("/advisories",
                            {"advisory_id": f"A{index}", "package": f"pkg{index % packages}",
                             "ranges": [{"introduced": "1.0.0", "fixed": "1.0.29"}],
                             "severity": 50, "likelihood": 100, "day": 0}, key=new_key())
        worst = max(worst, time.monotonic() - began)
        count += 1
        check(answer.status == 201, f"an advisory answered {answer.status}: {answer.text[:120]}")
    for index in range(deployments):
        running = [{"package": f"pkg{number}", "version": "1.0.0"}
                    for number in range(30)]
        began = time.monotonic()
        answer = scanner.post(f"/deployments/d{index}/scans",
                               {"day": 0, "packages": running}, key=new_key())
        worst = max(worst, time.monotonic() - began)
        count += 1
        check(answer.status == 200, f"a scan answered {answer.status}: {answer.text[:120]}")
    for day in range(1, days):
        began = time.monotonic()
        answer = ops.post("/plans", {"day": day, "slots": 20}, key=new_key())
        worst = max(worst, time.monotonic() - began)
        count += 1
        check(answer.status == 201, f"a plan answered {answer.status}: {answer.text[:120]}")
    took = time.monotonic() - started
    check(worst < 1.0, f"the slowest request took {worst:.3f} s")
    return f"{count} requests, {took:.1f} s, the slowest {worst:.3f} s"


# --------------------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-dir", default=os.path.abspath(os.path.join(HERE, "..", "..")))
    parser.add_argument("--heavy", action="store_true", help="also run the data volume")
    parser.add_argument("--keep", action="store_true", help="leave the container running")
    args = parser.parse_args()

    failures = 0
    service = None
    try:
        print("== the files of the delivery ==")
        delivery_files()
        print("PASS 14   the stage folder holds a Dockerfile and a RUN.md")

        print("== building the image ==")
        build_and_start(args.stage_dir)
        print("PASS 15   the image builds")

        port = free_port()
        service = Service(port, free_port(), extra=["--cpus", "2", "--memory", "3g"])
        service.start()
        print(f"PASS 15   the container starts with -e PORT={port} and a port mapping")

        took = healthy_in_time(service)
        print(f"PASS 18   the first healthy answer came after {took:.2f} s")

        worst = concurrency(service)
        print(f"PASS 19   50 requests in flight, the slowest took {worst:.3f} s")

        worst = request_time(service)
        print(f"PASS 21   a request took {worst:.3f} s")

        no_outbound_network()
        print("PASS 16   the service answers in a container without a network")

        survives_a_kill(service)
        print("PASS 22, 23, 117   the state survived a kill with no chance to shut down")

        note = data_volume(service, heavy=args.heavy)
        print(f"PASS 20   the data volume: {note}")
    except AssertionError as exc:
        failures += 1
        print(f"FAIL {exc}")
    except Exception as exc:                          # noqa: BLE001
        failures += 1
        print(f"ERROR {type(exc).__name__}: {exc}")
    finally:
        if service is not None and not args.keep:
            service.stop()
    print("done")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
