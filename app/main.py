"""The web API: receives logs, and serves the dashboard."""
import hmac
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
import psycopg
import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from app import config
from app.db import create_tables, make_pool
from app.diagnose import by_rules, collect_evidence, diagnose

# Each planned fault and the cause a good diagnosis should name.
FAULTS = {"database_down": "database", "slow_payments": "slow_dependency",
          "bad_release": "code_bug", "expired_key": "bad_credentials"}


class LogEntry(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    method: str = Field(min_length=1, max_length=10)
    route: str = Field(min_length=1, max_length=200)
    status: int = Field(ge=100, le=599)
    latency_ms: float = Field(ge=0, le=600_000, allow_inf_nan=False)
    message: str = Field(default="", max_length=500)
    at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("method", "route", "message")
    @classmethod
    def no_null_characters(cls, v: str) -> str:
        return v.replace("\x00", "")  # PostgreSQL can't store them, and one would block the queue

    @field_validator("at")
    @classmethod
    def recent(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("needs a time zone")
        if abs(datetime.now(timezone.utc) - v) > timedelta(hours=1):
            raise ValueError("must be within an hour of now")
        return v


class LogBatch(BaseModel):
    logs: list[LogEntry] = Field(min_length=1, max_length=500)


class DrillRequest(BaseModel):
    fault: Literal["database_down", "slow_payments", "bad_release", "expired_key"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.keys = config.ingest_keys()
    if not app.state.keys:
        raise RuntimeError("Set INGEST_KEYS, for example demo-shop:some-long-random-key")
    app.state.pool, app.state.redis = make_pool(), redis.Redis.from_url(config.REDIS_URL)
    create_tables(app.state.pool)
    yield
    app.state.pool.close()
    app.state.redis.close()


app = FastAPI(title="FaultFinder", lifespan=lifespan)


def db(request: Request):
    with request.app.state.pool.connection() as conn:
        yield conn


Db = Annotated[psycopg.Connection, Depends(db)]


def sender(request: Request, x_api_key: Annotated[str, Header()] = "") -> str:
    """The key decides the service name, so one service can't send logs as another."""
    found = None
    for service, key in request.app.state.keys.items():
        if hmac.compare_digest(key.encode(), x_api_key.encode()):
            found = service
    if not found:
        raise HTTPException(401, "Unknown API key")
    return found


@app.post("/api/logs", status_code=202)
def receive_logs(batch: LogBatch, request: Request, service: Annotated[str, Depends(sender)]):
    r = request.app.state.redis
    try:
        if r.xlen(config.STREAM) >= config.MAX_QUEUED_BATCHES:
            raise HTTPException(503, "The queue is full. Try again soon.", {"Retry-After": "5"})
        entries = [{**entry.model_dump(mode="json"), "service": service} for entry in batch.logs]
        r.xadd(config.STREAM, {"logs": json.dumps(entries)})
    except redis.RedisError as e:
        raise HTTPException(503, "The queue is unavailable. Try again soon.", {"Retry-After": "5"}) from e
    return {"accepted": len(entries)}


@app.get("/api/health")
def health(request: Request, conn: Db):
    conn.execute("SELECT 1")
    return {"ok": True, "waiting_batches": request.app.state.redis.xlen(config.STREAM)}


@app.get("/api/services")
def services(conn: Db):
    return conn.execute(
        """SELECT service, count(*) AS requests, count(*) FILTER (WHERE status >= 500) AS errors,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
           FROM logs WHERE at > now() - make_interval(secs => %s) AND at <= now() GROUP BY service ORDER BY service""",
        (config.WINDOW_SECONDS,)).fetchall()


@app.get("/api/series")
def series(conn: Db, service: str, minutes: Annotated[int, Query(ge=1, le=60)] = 10):
    """Ten-second steps for the charts. Steps without requests are returned as gaps, not zeros."""
    return conn.execute(
        """WITH steps AS (SELECT generate_series(
                  date_bin('10 seconds', now() - make_interval(mins => %(m)s), 'epoch'),
                  date_bin('10 seconds', now() - interval '10 seconds', 'epoch'), interval '10 seconds') AS t)
           SELECT steps.t, count(logs.id) AS requests,
                  count(logs.id) FILTER (WHERE status >= 500)::float / nullif(count(logs.id), 0) AS error_rate,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
           FROM steps LEFT JOIN logs ON service = %(s)s AND at >= steps.t AND at < steps.t + interval '10 seconds'
           GROUP BY steps.t ORDER BY steps.t""", {"m": minutes, "s": service}).fetchall()


INCIDENTS = """SELECT i.*, d.source, d.model, d.rules_cause, d.cause, d.summary, d.evidence, d.next_step, d.note,
                      k.fault AS real_fault, k.cause AS real_cause
               FROM incidents i LEFT JOIN diagnoses d ON d.incident_id = i.id
               LEFT JOIN LATERAL (SELECT fault, cause FROM drills
                   WHERE i.opened_at BETWEEN started_at AND coalesce(ended_at, now()) + interval '10 seconds'
                   ORDER BY started_at DESC LIMIT 1) k ON i.service = 'demo-shop' """


def show(incident: dict) -> dict:
    """Keeps the real answer hidden until a diagnosis exists, so nobody can peek."""
    if not incident["cause"]:
        incident["real_fault"] = incident["real_cause"] = None
    return incident


@app.get("/api/incidents")
def incidents(conn: Db):
    return [show(i) for i in conn.execute(INCIDENTS + "ORDER BY i.opened_at DESC, i.id DESC LIMIT 20").fetchall()]


@app.post("/api/incidents/{incident_id}/diagnosis")
def explain(incident_id: int, request: Request):
    pool = request.app.state.pool
    with pool.connection() as conn:
        incident = conn.execute(INCIDENTS + "WHERE i.id = %s", (incident_id,)).fetchone()
        if not incident:
            raise HTTPException(404, "No such incident")
        if incident["cause"]:
            return show(incident)
        lines = collect_evidence(conn, incident)
    source, model, d, note = diagnose(lines, incident["rule"])  # no database connection is held during the AI call
    with pool.connection() as conn:
        conn.execute("""INSERT INTO diagnoses (incident_id, source, model, rules_cause, cause, summary, evidence,
                                               next_step, note)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                     (incident_id, source, model, by_rules(lines, incident["rule"]).cause, d.cause,
                      d.summary, d.evidence, d.next_step, note))
        return show(conn.execute(INCIDENTS + "WHERE i.id = %s", (incident_id,)).fetchone())


@app.get("/api/score")
def score(conn: Db):
    """How often the diagnosis named the fault that was really switched on."""
    return conn.execute("SELECT source, count(*) AS total, count(*) FILTER (WHERE cause = real_cause) AS correct FROM ("
                        + INCIDENTS + ") x WHERE cause IS NOT NULL AND real_cause IS NOT NULL "
                        "GROUP BY source ORDER BY source").fetchall()


def set_shop_fault(fault: str) -> None:
    if not config.SHOP_URL:
        raise HTTPException(404, "Drills are switched off")
    try:
        httpx.post(f"{config.SHOP_URL}/_fault", json={"fault": fault}, timeout=5).raise_for_status()
    except httpx.HTTPError as e:
        raise HTTPException(502, "The demo shop didn't answer") from e


@app.get("/api/drill")
def current_drill(conn: Db):
    """Says that a drill is running, but not which one."""
    row = conn.execute("SELECT started_at FROM drills WHERE ended_at IS NULL").fetchone()
    return {"enabled": bool(config.SHOP_URL), "started_at": row and row["started_at"], "recovering": recovering(conn)}


def recovering(conn) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM incidents WHERE service = 'demo-shop' AND resolved_at IS NULL LIMIT 1").fetchone())


@app.post("/api/drill", status_code=201)
def start_drill(body: DrillRequest, conn: Db):
    if recovering(conn):  # otherwise the new fault would join the old incident and inherit its diagnosis
        raise HTTPException(409, "Wait until the shop has recovered")
    try:
        conn.execute("INSERT INTO drills (fault, cause) VALUES (%s, %s)", (body.fault, FAULTS[body.fault]))
    except psycopg.errors.UniqueViolation as e:
        raise HTTPException(409, "A drill is already running") from e
    set_shop_fault(body.fault)  # if this fails, the new row is rolled back
    return {"started": True}


@app.delete("/api/drill", status_code=204)
def stop_drill(conn: Db):
    set_shop_fault("none")
    conn.execute("UPDATE drills SET ended_at = now() WHERE ended_at IS NULL")


site = Path(__file__).parent.parent / "web" / "dist"
if site.exists():
    app.mount("/", StaticFiles(directory=site, html=True))
