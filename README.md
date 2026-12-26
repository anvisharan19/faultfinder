# FaultFinder

[![CI](https://github.com/anvisharan19/faultfinder/actions/workflows/ci.yml/badge.svg)](https://github.com/anvisharan19/faultfinder/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Watches an API, spots when it breaks and finds out why.**

When an API starts failing, most monitors only say *that* it broke. A developer still has to read through the logs to
find the reason. FaultFinder does that first look. It names the likely cause and shows the log line that proves it.

![A surprise fault is switched on, an incident opens, and the AI names the cause and quotes the matching log line](docs/demo.gif)

*A real run on the demo shop, with the waiting shortened. The pink circles mark the clicks.*

## Does it get the cause right? Break something and see

The project includes a small demo shop that **can be broken on purpose**. Press **Surprise me** and one of four real
faults is switched on, without saying which:

| Fault | What really happens in the shop |
|---|---|
| Database down | Its database connection is refused |
| Slow payments | The payment step takes about a second |
| Bad release | A missing price crashes the product page |
| Expired key | The payment service rejects the shop's key |

FaultFinder sees only the logs. After it gives its answer, the dashboard reveals the real fault and keeps score.

## Features

- Collects logs over a REST API, with a separate key for each service
- Opens an incident when over 5% of requests fail, or when the 95th percentile response time passes 500 ms
- Closes the incident by itself once the numbers fall below half those limits
- Explains the cause with an AI model, tries a second one if the first fails, and falls back to simple rules
- **Rejects the AI's answer if the log line it quotes doesn't exist**
- Hides emails, keys and long numbers before any log line is sent to the AI

## Run it

You need [Docker](https://www.docker.com/).

```bash
git clone https://github.com/anvisharan19/faultfinder.git
cd faultfinder
docker compose up -d --build --wait api worker shop customers
```

Open http://localhost:8090. Simulated customers start visiting the shop straight away.

To use the AI, copy `.env.example` to `.env`, add a free [Groq](https://console.groq.com) or
[Gemini](https://aistudio.google.com) key and run the last command again. To stop, run `docker compose down`, and add `-v` to delete the stored data too.

## How it works

```mermaid
flowchart LR
    C[Simulated customers] --> S[Demo shop]
    S -- logs --> A[FastAPI]
    A --> Q[(Redis queue)]
    Q --> W[Worker]
    W --> P[(PostgreSQL)]
    W -- every 5 s --> R{Too many errors<br>or too slow?}
    R -- yes --> I[Incident]
    I -- on request --> D[AI or simple rules]
    D --> B[React dashboard]
    P --> B
```

The API only checks the logs and puts them in a queue, so senders don't wait for the database. A worker saves them in
batches. If it crashes, unfinished batches stay in Redis and are read again. Each log has its own ID, so nothing is
stored twice. More in [docs/architecture.md](docs/architecture.md) and [docs/decisions.md](docs/decisions.md).

**Built with** Python, FastAPI, PostgreSQL, Redis, React, Docker and GitHub Actions.

## Results

Measured on 21 December 2026 on one laptop (Ryzen 7 7435HS, 16 GB memory), with everything running in Docker.

| Test | Result |
|---|---|
| **Crash test:** worker killed and PostgreSQL restarted while logs arrive, with some batches sent twice | 30,000 sent, 30,000 stored, none missing or repeated |
| **Load test:** 8 senders, 50 logs per request, three runs of 20 seconds | About 9,000 logs a second, all the way into PostgreSQL |
| **Request time** during the load test | 46 to 51 ms at the 95th percentile |
| **Planned faults:** each of the four, twice | The AI named the right cause for 8 of 8, and incidents opened in 6 to 21 seconds |
| **Automated tests** | 46, using a real PostgreSQL and Redis |

The harder question is whether the AI helps when a message looks unfamiliar. These 20 log lines were written by hand to
**avoid** the words that the simple rules look for:

| Method | Right cause |
|---|---|
| Simple rules | 4 of 20 |
| Gemini 3.5 Flash Lite (backup) | 18 of 20 |
| **GPT-OSS 120B on Groq (first choice)** | **19 of 20** |

All three AI mistakes were the same kind: the log didn't say what was wrong, and the AI guessed instead of answering
"unknown". The lines are in [scripts/ai_cases.json](scripts/ai_cases.json).

The traffic is simulated. You can repeat every test:

```bash
docker compose run --rm --build tests

pip install httpx
python scripts/crash_test.py
python scripts/load_test.py
python scripts/run_drills.py
docker compose exec api python -m scripts.compare_ai Groq    # or Gemini, or rules
```

## Limits

- The faults and the rules were written for the same demo shop, so the fault score says little about other systems.
- The AI scores come from 8 planned faults and 20 short examples, so they are a first check and not a benchmark.
- The AI sometimes guesses a cause when the logs don't show one.
- The dashboard has no login. It is open only to your own computer by default, and should stay that way.
- There is one worker. Running several would need a different name for each.
- Old logs are never deleted.
- If a second problem starts while an incident is open, it doesn't get its own explanation.

## Author

[Ahana Sharan](https://github.com/anvisharan19)
