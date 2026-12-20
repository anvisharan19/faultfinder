"""Kills the running worker and restarts PostgreSQL while logs are arriving, then counts every log.

Usage: python scripts/crash_test.py     (needs the system running and httpx installed)
"""
import subprocess
import sys
import time
from uuid import uuid4

import httpx

BATCHES, SIZE = 600, 50


def compose(*args: str) -> str:
    return subprocess.run(["docker", "compose", *args], check=True, capture_output=True, text=True).stdout.strip()


def main() -> None:
    mark = f"crash-test-{uuid4().hex[:8]}"
    sent = 0
    with httpx.Client(base_url="http://localhost:8090", headers={"X-API-Key": "dev-only-key"}, timeout=30) as http:
        for n in range(BATCHES):
            logs = [{"id": str(uuid4()), "method": "GET", "route": "/crash-test", "status": 200, "latency_ms": 5,
                     "message": mark} for _ in range(SIZE)]
            body = {"logs": logs}
            http.post("/api/logs", json=body).raise_for_status()
            if n % 10 == 0:
                http.post("/api/logs", json=body).raise_for_status()  # a sender that retries: same IDs again
            sent += SIZE
            if n == BATCHES // 3:
                compose("kill", "-s", "KILL", "worker")
                print("worker killed")
            if n == BATCHES // 2:
                compose("start", "worker")
                compose("restart", "postgres")
                print("worker started again, PostgreSQL restarted")
    query = f"SELECT count(*) FROM logs WHERE message = '{mark}'"
    end, stored = time.monotonic() + 90, -1
    while time.monotonic() < end and stored != sent:
        time.sleep(1)
        stored = int(compose("exec", "-T", "postgres", "psql", "-U", "faultfinder", "-Atc", query))
    print(f"sent {sent}, stored {stored}, missing or repeated: {abs(sent - stored)}")
    sys.exit(stored != sent)


if __name__ == "__main__":
    main()
