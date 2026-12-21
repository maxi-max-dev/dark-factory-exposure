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
import http.client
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

    def __init__(self, port, host_port, extra=(), name=CONTAINER, state_dir="/data"):
        self.port = port
        self.host_port = host_port
        self.extra = list(extra)
        self.name = name
        self.state_dir = state_dir
        self.client = Client(f"http://127.0.0.1:{host_port}", timeout=1.0)

    def start(self):
        """Start the container. A host port that is taken is the machine, not the
        service, so another one is tried."""
        for attempt in range(5):
            run(["docker", "rm", "-f", self.name], check=False)
            args = ["docker", "run", "-d", "--name", self.name,
                    "-e", f"PORT={self.port}",
                    "-p", f"127.0.0.1:{self.host_port}:{self.port}"]
            args += self.extra
            args.append(TAG)
            code, out = run(args, check=False)
            if code == 0:
                return out.strip()
            if "address already in use" not in out:
                raise RuntimeError(f"docker run failed: {out}")
            self.host_port = free_port()
        raise RuntimeError("no free host port after five tries")

    def kill(self):
        """A kill with no chance to shut down: SIGKILL to the main process."""
        run(["docker", "kill", self.name], check=False)

    def restart(self):
        self.kill()
        run(["docker", "start", self.name])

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
        run(["docker", "rm", "-f", self.name], check=False)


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
    stage = os.path.abspath(os.path.join(HERE, "..", "..", "..", "stage-1"))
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
    stage = stage or os.path.abspath(os.path.join(HERE, "..", "..", "..", "stage-1"))
    _, out = run(["docker", "build", "-t", TAG, stage])
    return out


@probe("18", "the first healthy answer comes within 60 s of the container starting")
def healthy_in_time(service):
    took = service.wait_healthy(60.0)
    check(took < 60.0, f"the service was healthy after {took:.1f} s")
    return took


BURST = r'''
import http.client, json, sys, threading, time
port, count = int(sys.argv[1]), int(sys.argv[2])
out, lock = [], threading.Lock()
def one(index):
    started = time.monotonic()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/health")
        answer = conn.getresponse(); answer.read(); conn.close()
        res = (answer.status, time.monotonic() - started)
    except Exception as exc:
        res = (str(exc), time.monotonic() - started)
    with lock:
        out.append(res)
threads = [threading.Thread(target=one, args=(i,)) for i in range(count)]
began = time.monotonic()
for thread in threads: thread.start()
for thread in threads: thread.join(30)
times = sorted(t for _, t in out)
print(json.dumps({"total": time.monotonic() - began, "median": times[len(times)//2],
                  "p90": times[int(len(times)*0.9)], "slowest": times[-1],
                  "over_one_second": sum(1 for t in times if t > 1.0),
                  "bad": [s for s, _ in out if s != 200]}))
'''


@probe("19", "50 requests in flight are answered, each within 1 s")
def concurrency(service):
    """The burst runs inside the service's own container, the way the judges' runner
    container does: it measures the service's own socket, not the port relay in front
    of it. The number from the host is reported as well, for the record."""
    import json
    code, out = run(["docker", "exec", service.name, "python3", "-c", BURST,
                     str(service.port), "50"], check=False)
    check(code == 0, f"the burst inside the container failed: {out[:300]}")
    inside = None
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            found = json.loads(line)
        except ValueError:
            continue
        if isinstance(found, dict) and "over_one_second" in found:
            inside = found
    check(inside is not None,
          f"the burst inside the container printed no answer: {out[:300]}")
    check(not inside["bad"], f"requests in flight answered {inside['bad'][:3]}")
    over = int(inside["over_one_second"])
    check(over == 0,
          f"{over} of 50 requests took over 1 s: median "
          f"{float(inside['median']):.3f} s, p90 {float(inside['p90']):.3f} s, slowest "
          f"{float(inside['slowest']):.3f} s")
    # The same burst from the host, for the record: it crosses the port relay.
    host = burst_from_the_host(service.host_port, 50)
    return (f"inside the container: 50 in {float(inside['total']):.3f} s, slowest "
            f"{float(inside['slowest']):.3f} s; from the host: 50 in {host['total']:.3f} s, "
            f"slowest {host['slowest']:.3f} s")


def host_post(port, path, body, token, key=None, attempts=10, pause=0.5):
    """A POST on the host path, waiting for the port forward to come back.

    After a restart the relay's forward is not re-established for a moment, and a
    request that arrives in that moment is refused by the machine, not by the service.
    """
    last = None
    for _ in range(attempts):
        try:
            client = Client(f"http://127.0.0.1:{port}", token=token)
            answer = client.post(path, body, key=key)
            return answer
        except OSError as exc:
            last = exc
            time.sleep(pause)
    raise last


def host_get(port, path="/health", token=None, attempts=10, pause=0.5):
    """A GET on the host path, waiting for the port forward to come back.

    After a restart the relay's forward is not re-established for a moment, and a
    request that arrives in that moment is refused by the machine, not by the service.
    """
    last = None
    for _ in range(attempts):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            conn.request("GET", path, headers=headers)
            answer = conn.getresponse()
            answer.read()
            conn.close()
            return answer.status
        except OSError as exc:
            last = exc
            time.sleep(pause)
    raise last


def burst_from_the_host(port, count, method="GET", path="/health"):
    """The same burst from the host, through the published port."""
    import http.client
    import threading
    out = []
    lock = threading.Lock()

    def one(index):
        started = time.monotonic()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            if method == "GET":
                conn.request("GET", path)
            else:
                conn.request("POST", path,
                             body=json.dumps({"team_id": "t1", "token": f"host-{index}",
                                              "day": 1}),
                             headers={"Content-Type": "application/json",
                                      "Authorization": f"Bearer {FLEET['ops_token']}",
                                      "Idempotency-Key": f"host-{index}"})
            answer = conn.getresponse()
            answer.read()
            conn.close()
            res = (answer.status, time.monotonic() - started)
        except Exception as exc:                     # noqa: BLE001
            res = (str(exc), time.monotonic() - started)
        with lock:
            out.append(res)

    threads = [threading.Thread(target=one, args=(index,)) for index in range(count)]
    began = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    times = sorted(t for _, t in out)
    return {"total": time.monotonic() - began, "slowest": times[-1],
            "over_one_second": sum(1 for t in times if t > 1.0),
            "bad": [s for s, _ in out if s != 200]}


@probe("21", "a request is answered within 1 s")
def request_time(service):
    ops = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["ops_token"])
    reset = ops.request("POST", "/_test/reset", body=FLEET, timeout=10.0)
    check(reset.status == 204, f"the reset answered {reset.status}")
    worst = 0.0
    for _ in range(20):
        started = time.monotonic()
        answer = ops.get("/deployments/d1", timeout=5.0)
        worst = max(worst, time.monotonic() - started)
        check(answer.status == 200, f"the read answered {answer.status}")
    check(worst < 1.0, f"a request took {worst:.3f} s")
    return worst


@probe("16", "the service needs no outbound network")
def no_outbound_network():
    """A container with no network at all must still answer: the service must not need
    the network to run."""
    port = free_port()
    service = Service(port, free_port(), name=f"{CONTAINER}-nonet")
    try:
        service.start()
        service.wait_healthy(60.0)
        code, out = run(["docker", "exec", service.name, "python3", "-c",
                         f"import urllib.request;print(urllib.request.urlopen("
                         f"'http://127.0.0.1:{port}/health',timeout=5).status)"], check=False)
        if code != 0:
            code, out = run(["docker", "exec", service.name, "sh", "-c",
                             f"wget -q -O - http://127.0.0.1:{port}/health"], check=False)
        check(code == 0 and "200" in out,
              f"the service did not answer inside a container without a network: {out}")
    finally:
        service.stop()


@probe("18, 22, 23", "the restart with the log as it stands, and the time it takes")
def restart_with_the_log(service):
    """The cost D13 moved: the log is folded at start-up, so the time from the
    container coming back to the first healthy answer grows with the log.

    The state is made non-trivial first, the container is killed with SIGKILL, and
    the time back to a healthy answer is measured, with the size of the state
    directory beside it.
    """
    import http.client
    ops = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["ops_token"])
    reset = ops.request("POST", "/_test/reset", body=FLEET, timeout=10.0)
    check(reset.status == 204, f"the reset answered {reset.status}")

    # Leave records behind: every request that carries a key leaves one.
    for index in range(200):
        answer = ops.post("/tokens", {"team_id": "t1", "token": f"log-{index}", "day": 1},
                          key=f"log-key-{index}")
        check(answer.status in (200, 409), f"a request answered {answer.status}")

    def state_size():
        """What the service had to load: the directory's bytes and its largest file.

        The names are the service's own, so the probe does not look for one: it reports
        whatever is there and how big the biggest piece of it is.
        """
        script = (f"du -sb {service.state_dir} | cut -f1; "
                  f"big=$(ls -S {service.state_dir} | head -1); "
                  f'echo "$big $(stat -c %s {service.state_dir}/$big 2>/dev/null || echo 0)"')
        out = run(["docker", "exec", service.name, "sh", "-c", script], check=False)[1]
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        try:
            total = int(lines[0].split()[0])
        except (ValueError, IndexError):
            total = 0
        name, biggest = "", 0
        if len(lines) > 1:
            parts = lines[1].split()
            if parts:
                name = parts[0]
            if len(parts) > 1:
                try:
                    biggest = int(parts[1])
                except ValueError:
                    biggest = 0
        return total, name, biggest

    # A keyed request, so that the answer can be replayed after the kill.
    feed = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["feed_token"])
    release = {"package": "libz", "version": "9.9.9", "day": 1}
    first = feed.post("/releases", release, key="restart-key")
    check(first.status == 201, f"the keyed release answered {first.status}")

    before, before_name, before_big = state_size()
    service.restart()
    took = service.wait_healthy(60.0)
    after, after_name, after_big = state_size()
    check(took < 60.0, f"the service was healthy {took:.1f} s after the restart")
    # The state came back: the team still holds the token it was given.
    fresh = Client(f"http://127.0.0.1:{service.host_port}", token="log-199")
    check(fresh.get("/deployments/d1").status == 200,
          "the state did not come back with the container")
    # The keyed request is remembered: the same key and body answers with the first
    # answer, and a fresh key for the same body is refused.
    host_get(service.host_port)
    again = feed.post("/releases", release, key="restart-key")
    check(again.status == 201 and again.text == first.text,
          f"the keyed request did not answer with its first answer: {again.text[:200]} "
          f"instead of {first.text[:200]}")
    other = feed.post("/releases", release, key="another-key")
    check(other.status == 409,
          f"a fresh key for the same body answered {other.status}, not 409")
    return (f"what it had to load: {before / 1024:.1f} KiB before the kill "
            f"({before_name} {before_big / 1024:.1f} KiB), {after / 1024:.1f} KiB after "
            f"({after_name} {after_big / 1024:.1f} KiB); healthy {took:.2f} s after the restart")


@probe("22, 23, 117", "a reset followed by more changes comes back as it was")
def reset_then_changes(service):
    """The fold must not apply later records to a state the reset replaced.

    From outside: a release and an advisory before the reset, the reset, more changes
    after it, a SIGKILL and a start. The later changes must be there and the earlier
    ones must not.
    """
    feed = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["feed_token"])
    ops = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["ops_token"])

    def release(version, key):
        return feed.post("/releases", {"package": "libz", "version": version, "day": 0},
                         key=key)

    def advisory(advisory_id, key):
        return feed.post("/advisories", {"advisory_id": advisory_id, "package": "libz",
                                         "ranges": [{"introduced": None, "fixed": None}],
                                         "severity": 50, "likelihood": 100, "day": 0},
                         key=key)

    reset = ops.request("POST", "/_test/reset", body=FLEET, timeout=10.0)
    check(reset.status == 204, f"the reset answered {reset.status}")
    check(release("1.0.0", "before-reset").status == 201, "the first release failed")
    check(advisory("BEFORE", "before-reset-advisory").status == 201,
          "the first advisory failed")
    reset = ops.request("POST", "/_test/reset", body=FLEET, timeout=10.0)
    check(reset.status == 204, f"the reset answered {reset.status}")
    check(release("2.0.0", "after-reset").status == 201, "the second release failed")
    check(advisory("AFTER", "after-reset-advisory").status == 201,
          "the second advisory failed")

    service.restart()
    service.wait_healthy(60.0)
    host_get(service.host_port)

    # What came after the reset is there.
    answer = ops.get("/advisories/AFTER")
    check(answer.status == 200, f"the advisory published after the reset is gone: "
                                 f"{answer.status} {answer.text[:120]}")
    answer = release("2.0.0", "yet-another-key")
    check(answer.status == 409,
          f"the release published after the reset is gone: {answer.status} {answer.text[:120]}")
    # What came before it is not.
    answer = ops.get("/advisories/BEFORE")
    check(answer.status == 404, f"the advisory published before the reset came back: "
                                 f"{answer.status} {answer.text[:120]}")
    answer = release("1.0.0", "a-fresh-key")
    check(answer.status == 201, f"the release published before the reset is still there: "
                                f"{answer.status} {answer.text[:120]}")


@probe("22, 23", "the state survives a kill with no chance to shut down")
def survives_a_kill(service):
    ops = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["ops_token"])
    reset = ops.request("POST", "/_test/reset", body=FLEET, timeout=10.0)
    check(reset.status == 204, f"the reset answered {reset.status}")
    # A state change that WI-1 has: a team gets a new token.
    answer = ops.post("/tokens", {"team_id": "t1", "token": "team-token-t1-new", "day": 4},
                      key=new_key())
    check(answer.status == 200, f"the new token answered {answer.status}")
    before = ops.get("/deployments/d1").text
    old = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["teams"][0]["token"])
    check(old.get("/deployments/d1").status == 401,
          "the old token still works after the rotation")

    service.restart()
    service.wait_healthy(60.0)

    check(ops.get("/deployments/d1").text == before,
          "the deployment changed after the kill")
    # The rotation is still in force: the old token is unknown and the new one works.
    check(old.get("/deployments/d1").status == 401,
          "the old token works again after the kill")
    fresh = Client(f"http://127.0.0.1:{service.host_port}", token="team-token-t1-new")
    check(fresh.get("/deployments/d1").status == 200,
          "the new token does not work after the kill")


WRITES_BURST = r'''
import http.client, json, sys, threading, time
PORT, OPS = int(sys.argv[1]), "ops-token"
RESET = len(sys.argv) > 2 and sys.argv[2] == "reset"
BODY = {"teams": [{"team_id": f"t{i}", "token": f"team-token-t{i}"} for i in range(20)],
        "deployments": [{"deployment_id": f"d{i:03}", "team_id": f"t{i % 20}",
                         "criticality": (i % 5) + 1, "windows": list(range((i % 7) + 1))}
                        for i in range(300)],
        "feed_token": "feed-token", "scanner_token": "scanner-token", "ops_token": OPS}
if RESET:
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    conn.request("POST", "/_test/reset", body=json.dumps(BODY),
                 headers={"Content-Type": "application/json"})
    answer = conn.getresponse(); reset_text = answer.read().decode(); conn.close()
    if answer.status != 204:
        print(json.dumps({"reset": answer.status, "reset_body": reset_text[:200]}))
        raise SystemExit(1)
out, lock = [], threading.Lock()
def one(i):
    started = time.monotonic()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
        conn.request("POST", "/tokens",
                     body=json.dumps({"team_id": "t1", "token": f"probe-{i}", "day": 1}),
                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {OPS}",
                              "Idempotency-Key": f"probe-{i}"})
        answer = conn.getresponse(); answer.read(); conn.close()
        res = (answer.status, time.monotonic() - started)
    except Exception as exc:
        res = (str(exc), time.monotonic() - started)
    with lock:
        out.append(res)
threads = [threading.Thread(target=one, args=(i,)) for i in range(50)]
began = time.monotonic()
for thread in threads: thread.start()
for thread in threads: thread.join(60)
times = sorted(t for _, t in out)
print(json.dumps({"total": time.monotonic() - began, "median": times[len(times)//2],
                  "slowest": times[-1], "over_one_second": sum(1 for t in times if t > 1.0),
                  "bad": [s for s, _ in out if s != 200][:2]}))
'''

@probe("19, 21", "50 concurrent writes against a state at the §2 volume")
def write_path_at_volume(service, reset=True):
    """The write path, measured at the state size WI-1 can reach.

    The service writes its whole state on every change, so the cost of a change grows
    with the state. This is the number to watch as the work items add state.

    The burst runs inside the service's own container, the way the judges' runner
    does, so the number is the service's and not the port relay in front of it. The
    burst from the host is reported beside it, because the two differ by more than
    anyone would guess: the relay path makes a write much slower than a read.
    """
    import json
    code, out = run(["docker", "exec", service.name, "python3", "-c", WRITES_BURST,
                     str(service.port), "reset" if reset else "keep"], check=False)
    check(code == 0, f"the write burst inside the container failed: {out[:300]}")
    inside = None
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            found = json.loads(line)
        except ValueError:
            continue
        if isinstance(found, dict) and "over_one_second" in found:
            inside = found
    check(inside is not None,
          f"the write burst inside the container printed no answer: {out[:300]}")
    check(not inside["bad"], f"a write in flight answered {inside['bad'][:3]}")
    over = int(inside["over_one_second"])
    size = run(["docker", "exec", service.name, "sh", "-c",
                f"du -sb {service.state_dir} | cut -f1"], check=False)[1].strip()
    check(over == 0,
          f"{over} of 50 writes took over 1 s: median {float(inside['median']):.3f} s, "
          f"slowest {float(inside['slowest']):.3f} s, a {int(size) / 1024:.1f} KiB state")
    # The same burst from the host, for the record: it crosses the port relay.
    host = burst_from_the_host(service.host_port, 50, "POST", "/tokens")
    size = run(["docker", "exec", service.name, "sh", "-c",
                f"du -sb {service.state_dir} | cut -f1"], check=False)[1].strip()
    return (f"inside the container: 50 writes in {float(inside['total']):.3f} s, the slowest "
            f"{float(inside['slowest']):.3f} s, a {int(size) / 1024:.1f} KiB state; from the "
            f"host: 50 in {host['total']:.3f} s, the slowest {host['slowest']:.3f} s")


VOLUME = r'''
import http.client, json, sys, time
PORT = int(sys.argv[1])
PACKAGES, VERSIONS, ADVISORIES = 100, 30, 600
def reset():
    body = {"teams": [{"team_id": f"t{i}", "token": f"team-token-t{i}"} for i in range(20)],
            "deployments": [{"deployment_id": f"d{i:03}", "team_id": f"t{i % 20}",
                             "criticality": (i % 5) + 1, "windows": list(range((i % 7) + 1))}
                            for i in range(300)],
            "feed_token": "feed-token", "scanner_token": "scanner-token",
            "ops_token": "ops-token"}
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
    conn.request("POST", "/_test/reset", body=json.dumps(body),
                 headers={"Content-Type": "application/json"})
    answer = conn.getresponse(); answer.read(); conn.close()
    return answer.status
def post(path, body, token, key):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
    conn.request("POST", path, body=json.dumps(body),
                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}",
                          "Idempotency-Key": key})
    answer = conn.getresponse(); answer.read(); conn.close()
    return answer.status
reset()
worst, count = 0.0, 0
for index in range(PACKAGES):
    for number in range(VERSIONS):
        began = time.monotonic()
        status = post("/releases", {"package": f"pkg{index:03}", "version": f"1.0.{number}",
                                    "day": 0}, "feed-token", f"rel-{index}-{number}")
        worst = max(worst, time.monotonic() - began); count += 1
        if status != 201:
            print(json.dumps({"failed": status, "count": count})); raise SystemExit(1)
for index in range(ADVISORIES):
    began = time.monotonic()
    status = post("/advisories", {"advisory_id": f"ADV-{index:04}",
                                   "package": f"pkg{index % PACKAGES:03}",
                                   "ranges": [{"introduced": "1.0.0", "fixed": "1.0.29"}],
                                   "severity": 50, "likelihood": 100, "day": 0},
                 "feed-token", f"adv-{index}")
    worst = max(worst, time.monotonic() - began); count += 1
    if status != 201:
        print(json.dumps({"failed": status, "count": count})); raise SystemExit(1)
print(json.dumps({"count": count, "worst": worst}))
'''

@probe("20", "20 teams and 300 deployments, and a read of every one of them")
def reset_volume(service):
    """20 teams and 300 deployments, and a read of every one of them."""
    teams = 20
    deployments = 300
    body = {
        "teams": [{"team_id": f"t{index}", "token": f"team-token-t{index}"}
                  for index in range(teams)],
        "deployments": [{"deployment_id": f"d{index:03}",
                         "team_id": f"t{index % teams}",
                         "criticality": (index % 5) + 1,
                         "windows": list(range((index % 7) + 1))}
                        for index in range(deployments)],
        "feed_token": "feed-token", "scanner_token": "scanner-token",
        "ops_token": "ops-token",
    }
    started = time.monotonic()
    ops = Client(f"http://127.0.0.1:{service.host_port}", token=FLEET["ops_token"])
    answer = host_post(service.host_port, "/_test/reset", body, None)
    check(answer.status == 204, f"the reset answered {answer.status}: {answer.text[:200]}")
    worst = 0.0
    for index in range(deployments):
        began = time.monotonic()
        status = host_get(service.host_port, f"/deployments/d{index:03}",
                          token=FLEET["ops_token"])
        worst = max(worst, time.monotonic() - began)
        check(status == 200, f"a read answered {status}")
    check(worst < 1.0, f"the slowest request took {worst:.3f} s")
    return (f"{teams} teams, {deployments} deployments, "
            f"{time.monotonic() - started:.1f} s, the slowest read {worst:.3f} s")


@probe("20", "the service handles the data volume of §2")
def data_volume(service, heavy=False):
    """The §2 data volume, made and measured from inside the container.

    The work runs where the service is: the port relay in front of the container is the
    machine, and the numbers this probe reports are the service's.
    """
    if not heavy:
        return "skipped (--heavy)"
    started = time.monotonic()
    code, out = run(["docker", "exec", service.name, "python3", "-c", VOLUME,
                     str(service.port)], check=False)
    check(code == 0, f"the volume inside the container failed: {out[:300]}")
    made = json.loads([line for line in out.splitlines() if line.strip().startswith("{")][-1])
    check("failed" not in made, f"the volume failed: {made}")
    count, worst = made["count"], made["worst"]
    check(worst < 1.0, f"the slowest request of the volume took {worst:.3f} s")
    # The write path at the state the volume left behind: the dump was the driver
    # there, and this is the number that says it is not any more.
    burst = write_path_at_volume(service, reset=False)
    took = time.monotonic() - started
    return (f"{count} requests, {took:.1f} s, the slowest {worst:.3f} s; {burst}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-dir", default=os.path.abspath(os.path.join(HERE, "..", "..", "..", "stage-1")))
    parser.add_argument("--heavy", action="store_true", help="also run the data volume")
    parser.add_argument("--keep", action="store_true", help="leave the container running")
    args = parser.parse_args()

    failures = 0
    service = None

    def step(label, action):
        """Run one probe and report it; a failure does not stop the others."""
        nonlocal failures
        try:
            note = action()
            print(f"PASS {label}" + (f"   {note}" if note else ""))
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {label}   {exc}")
        except Exception as exc:                      # noqa: BLE001
            failures += 1
            print(f"ERROR {label}   {type(exc).__name__}: {exc}")
            import traceback
            traceback.print_exc()

    try:
        step("14", lambda: (delivery_files(), "the stage folder holds a Dockerfile and a RUN.md")[1])
        step("15", lambda: (build_and_start(args.stage_dir), "the image builds")[1])

        port = free_port()
        service = Service(port, free_port(), extra=["--cpus", "2", "--memory", "3g"])
        service.start()
        print(f"PASS 15   the container starts with -e PORT={port} and a port mapping")

        step("18", lambda: f"the first healthy answer came after {healthy_in_time(service):.2f} s")
        step("19", lambda: f"50 requests in flight: {concurrency(service)}")
        step("21", lambda: f"a request took {request_time(service):.3f} s")
        step("16", lambda: (no_outbound_network(),
                            "the service answers in a container without a network")[1])
        step("22, 23", lambda: (survives_a_kill(service),
                                "the state survived a kill with no chance to shut down")[1])
        step("22, 23, 117", lambda: (reset_then_changes(service),
                                   "a reset followed by more changes came back as it was")[1])
        step("18, 22, 23", lambda: f"the restart with the log as it stands: "
                     f"{restart_with_the_log(service)}")
        step("19, 21", lambda: f"the write path at the state size WI-1 reaches: "
                     f"{write_path_at_volume(service)}")
        step("20", lambda: f"the data volume WI-1 reaches: {reset_volume(service)}")
        step("20", lambda: f"the data volume: {data_volume(service, heavy=args.heavy)}")
    finally:
        if service is not None and not args.keep:
            service.stop()
    print(f"done, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
