"""Breaks the demo shop in every way, asks for the cause each time and prints how many were right.

Usage: python scripts/run_drills.py [fault ...]     (needs the system running and httpx installed)
Set PORT to use a copy of the system that runs on another port.
"""
import os
import sys
import time

import httpx

FAULTS = ["database_down", "slow_payments", "bad_release", "expired_key"]
api = httpx.Client(base_url=f"http://localhost:{os.getenv('PORT', '8090')}/api", timeout=60)


def get(path: str):
    return api.get(path).raise_for_status().json()


def wait_for(check, seconds: int, what: str):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.5)
    sys.exit(f"Gave up waiting for {what}")


def open_incidents() -> list:
    return [i for i in get("/incidents") if i["service"] == "demo-shop" and not i["resolved_at"]]


def main(faults: list[str]) -> None:
    right = rules_right = 0
    for fault in faults:
        wait_for(lambda: not open_incidents() and get("/services"), 180, "a healthy shop")
        start = time.monotonic()
        api.post("/drill", json={"fault": fault}).raise_for_status()
        try:
            [incident, *_] = wait_for(open_incidents, 120, "an incident")
            found_after = time.monotonic() - start
            d = api.post(f"/incidents/{incident['id']}/diagnosis").raise_for_status().json()
        finally:
            api.delete("/drill").raise_for_status()
        ok = d["cause"] == d["real_cause"]
        right += ok
        rules_right += d["rules_cause"] == d["real_cause"]
        print(f"{fault:14} noticed in {found_after:4.0f}s  {d['model'] or 'rules'} said {d['cause']:16} "
              f"{'correct' if ok else 'WRONG'}  | {d['evidence'][:90]} {d['note']}", flush=True)
    print(f"Correct causes: {right} of {len(faults)}. Simple rules alone: {rules_right} of {len(faults)}")


if __name__ == "__main__":
    main(sys.argv[1:] or FAULTS)
