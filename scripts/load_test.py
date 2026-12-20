"""Sends as many logs as the system accepts for a fixed time, then waits until all are stored.

Usage: python scripts/load_test.py [seconds] [logs_per_request]     (simulated traffic, one computer)
"""
import json
import sys
import threading
import time
from uuid import uuid4

import httpx

SECONDS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
SIZE = int(sys.argv[2]) if len(sys.argv) > 2 else 50
SENDERS = 8
URL, HEADERS = "http://localhost:8090", {"X-API-Key": "dev-only-key", "Content-Type": "application/json"}


def sender(end: float, times: list, refused: list) -> None:
    with httpx.Client(base_url=URL, headers=HEADERS, timeout=30) as http:
        while time.perf_counter() < end:
            body = json.dumps({"logs": [{"id": str(uuid4()), "method": "GET", "route": "/load-test", "status": 200,
                                         "latency_ms": 5} for _ in range(SIZE)]})
            start = time.perf_counter()
            reply = http.post("/api/logs", content=body)
            (times if reply.status_code == 202 else refused).append(time.perf_counter() - start)


def main() -> None:
    times, refused = [], []
    start = time.perf_counter()
    threads = [threading.Thread(target=sender, args=(start + SECONDS, times, refused)) for _ in range(SENDERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    took = time.perf_counter() - start
    while httpx.get(URL + "/api/health", timeout=30).json()["waiting_batches"]:
        time.sleep(0.2)
    drained = time.perf_counter() - start
    times.sort()
    logs = len(times) * SIZE
    print(f"{SENDERS} senders, {SIZE} logs per request, {took:.0f}s: {logs:,} logs accepted ({logs / took:,.0f}/s), "
          f"{len(refused)} refused")
    median, p95 = times[len(times) // 2] * 1000, times[int(len(times) * 0.95)] * 1000
    print(f"request time: median {median:.0f} ms, p95 {p95:.0f} ms")
    print(f"all stored {drained - took:.1f}s after sending stopped ({logs / drained:,.0f} logs/s end to end)")


if __name__ == "__main__":
    main()
