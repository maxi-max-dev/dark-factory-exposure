"""How long 50 requests in flight take against a running service.

    python3 checks/timing.py http://127.0.0.1:8080 [count]
"""
from __future__ import annotations

import sys
import threading
import time
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 50


def one():
    request = urllib.request.Request(BASE + "/health")
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            answer.read()
    except urllib.error.HTTPError as error:
        error.read()
    return time.monotonic() - started


def main():
    threads = [threading.Thread(target=one) for _ in range(COUNT)]
    started = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(f"{COUNT} requests in flight took {time.monotonic() - started:.3f}s in total")


if __name__ == "__main__":
    main()
