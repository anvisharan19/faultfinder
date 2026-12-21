"""Compares the simple rules and one AI service on log lines worded differently from the demo shop's.

Usage: python -m scripts.compare_ai rules|Groq|Gemini     (run from the project folder)
"""
import json
import sys
import time
from pathlib import Path

import httpx

from app.diagnose import ai_services, ask_ai, by_rules, check_answer


def ask(service, lines, rule) -> str:
    for _ in range(8):
        try:
            return check_answer(ask_ai(service, lines, rule), lines).cause
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (429, 500, 503):
                sys.exit(f"{service[0]} refused: {e.response.status_code} {e.response.text[:300]}")
            wait = float(e.response.headers.get("retry-after") or 8)
            if wait > 90:
                sys.exit(f"{service[0]}: daily limit reached")
            time.sleep(wait)
        except httpx.TransportError:  # a dropped connection says nothing about the answer, so ask again
            time.sleep(1)
        except ValueError as e:
            return f"rejected ({type(e).__name__})"
    return "no answer"


def main(name: str) -> None:
    service = next((s for s in ai_services() if s[0] == name), None)
    if name != "rules" and not service:
        sys.exit(f"No key for {name}")
    cases = json.loads((Path(__file__).parent / "ai_cases.json").read_text(encoding="utf-8"))
    right, start = 0, time.monotonic()
    for cause, rule, line in cases:
        said = ask(service, [line], rule) if service else by_rules([line], rule).cause
        right += said == cause
        if said != cause:
            print(f"  {name}: expected {cause}, got {said} | {line[:110]}", flush=True)
    label = service[3] if service else "Simple rules"
    print(f"{label}: {right} of {len(cases)} correct ({time.monotonic() - start:.0f}s)")


if __name__ == "__main__":
    main(sys.argv[1])
