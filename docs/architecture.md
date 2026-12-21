# Architecture

## What happens to one log

1. The shop handles a request and puts a log in a small memory buffer. A background thread sends it, so a slow monitor
   never slows the shop.
2. `POST /api/logs` checks the key and the format, adds the batch to a Redis stream and answers `202 Accepted`. The
   key decides the service name, so one service can't write logs as another.
3. The worker reads up to 20 batches, saves them to PostgreSQL in one transaction, and only then acknowledges them.
4. Every 5 seconds the worker looks at the last minute of logs for each service and opens or closes incidents.
5. When someone presses **Find the cause**, the API collects the most common failing requests and asks the AI or the rules.

## If something stops

| What stops | What happens |
|---|---|
| Worker, before saving | The batch is still unacknowledged in Redis and is read again |
| Worker, after saving but before acknowledging | The batch is read again, and PostgreSQL skips the IDs it already has |
| PostgreSQL | Logs wait in Redis, and the worker retries every 2 seconds |
| Redis | The API answers `503`, and the shop's client retries with the same IDs |
| FaultFinder itself | The shop keeps working. Logs are dropped once its buffer is full or five tries have failed |
| First AI service (Groq) | The second one (Gemini) is asked |
| Both AI services | The simple rules answer, and the dashboard says so |

Redis writes to disk about once a second, so a power cut can lose up to around a second of queued logs.

## Tables

- `logs`: one row per request
- `incidents`: one row per problem. A unique index allows only one open incident per service and rule
- `diagnoses`: the cause, the quoted log line and whether AI or rules found it
- `drills`: which fault was really switched on. It is never sent to the AI

## Where to look in the code

| File | Job |
|---|---|
| `app/main.py` | Web API |
| `app/worker.py` | Queue to database |
| `app/rules.py` | When to open and close an incident |
| `app/diagnose.py` | Finding and checking the cause |
| `demo/` | The shop, its customers and the log sender |
| `web/src/` | Dashboard |
