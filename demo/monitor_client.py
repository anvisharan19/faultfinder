"""What a service adds to send its logs to FaultFinder.

Sending happens on a background thread. If FaultFinder is slow or down, the shop keeps working:
batches are retried with the same IDs, and new logs are dropped once the small buffer is full.
"""
import os
import queue
import threading
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx

waiting: queue.Queue = queue.Queue(maxsize=5000)


def record(method: str, route: str, status: int, latency_ms: float, message: str = "") -> None:
    try:
        waiting.put_nowait({"id": str(uuid4()), "method": method, "route": route, "status": status,
                            "latency_ms": round(latency_ms, 1), "message": message[:500],
                            "at": datetime.now(timezone.utc).isoformat()})
    except queue.Full:
        pass


def send_forever() -> None:
    url, headers = os.environ["MONITOR_URL"] + "/api/logs", {"X-API-Key": os.environ["MONITOR_KEY"]}
    with httpx.Client(timeout=5) as http:
        while True:
            batch = [waiting.get()]
            while len(batch) < 500 and not waiting.empty():
                batch.append(waiting.get())
            for attempt in range(5):
                try:
                    if http.post(url, json={"logs": batch}, headers=headers).status_code < 500:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(2 ** attempt)
            time.sleep(0.5)


def start() -> None:
    threading.Thread(target=send_forever, daemon=True).start()
