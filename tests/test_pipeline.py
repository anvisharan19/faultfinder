"""Tests against a real PostgreSQL and Redis."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app import config, main, worker
from app.main import app
from app.rules import check_services


def check():
    with app.state.pool.connection() as conn:
        check_services(conn)


def test_logs_reach_the_database(send, sql):
    assert send({"message": "hello"}, {}).status_code == 202
    assert [r["message"] for r in sql("SELECT message FROM logs ORDER BY message DESC")] == ["hello", ""]


def test_key_is_required_and_decides_the_service(send, sql):
    assert send({}, key="wrong").status_code == 401
    assert send({"service": "demo-shop"}, key="billing-key").status_code == 202
    assert [r["service"] for r in sql("SELECT service FROM logs")] == ["billing"]


@pytest.mark.parametrize("bad", [{"status": 999}, {"latency_ms": -1}, {"route": ""}, {"message": "x" * 501},
                                 {"at": "2020-01-01T00:00:00Z"}])
def test_bad_logs_are_refused(send, bad):
    assert send(bad).status_code == 422


def test_null_character_cannot_block_the_queue(send, sql):
    assert send({"message": "a\x00b"}).status_code == 202
    assert sql("SELECT message FROM logs")[0]["message"] == "ab"


def test_sending_twice_stores_once(send, sql):
    log = {"id": str(uuid4())}
    send(log)
    send(log)
    assert sql("SELECT count(*) AS n FROM logs")[0]["n"] == 1


@pytest.mark.parametrize("saved_before_crash", [False, True])
def test_worker_crash_loses_and_repeats_nothing(send, sql, saved_before_crash):
    send({}, {}, {}, save=False)
    taken = worker.read(app.state.redis, unfinished=False, wait_ms=50)
    if saved_before_crash:
        worker.save(app.state.pool, taken)
    # ...the worker dies here, before it acknowledges the batch, and then restarts
    again = worker.read(app.state.redis, unfinished=True)
    worker.save(app.state.pool, again)
    worker.finish(app.state.redis, again)
    assert sql("SELECT count(*) AS n FROM logs")[0]["n"] == 3
    assert worker.read(app.state.redis, unfinished=True) == [] and app.state.redis.xlen(config.STREAM) == 0


def test_full_queue_says_so(send, monkeypatch):
    monkeypatch.setattr(config, "MAX_QUEUED_BATCHES", 1)
    assert send({}, save=False).status_code == 202
    reply = send({}, save=False)
    assert reply.status_code == 503 and reply.headers["retry-after"] == "5"


def test_incident_opens_once_and_closes_after_recovery(client, send, sql):
    send(*[{"status": 500}] * 10, *[{}] * 20)
    check()
    check()
    [incident] = client.get("/api/incidents").json()
    assert incident["rule"] == "error_rate" and incident["resolved_at"] is None
    sql("UPDATE logs SET at = at - interval '5 minutes'")
    check()     # silence: no data is not the same as healthy
    assert client.get("/api/incidents").json()[0]["resolved_at"] is None
    send(*[{}] * 30)
    check()
    assert client.get("/api/incidents").json()[0]["resolved_at"]


def test_incident_does_not_flicker_around_the_limit(client, send):
    send(*[{"status": 500}] * 6, *[{}] * 94)
    check()
    send(*[{}] * 50)    # now 4%: below the 5% limit, but not clearly healthy yet
    check()
    assert client.get("/api/incidents").json()[0]["resolved_at"] is None
    send(*[{}] * 100)   # now 2.4%
    check()
    assert client.get("/api/incidents").json()[0]["resolved_at"]


def test_diagnosis_is_scored_and_the_answer_stays_hidden(client, send, monkeypatch):
    monkeypatch.setattr(main, "set_shop_fault", lambda fault: None)
    assert client.post("/api/drill", json={"fault": "database_down"}).status_code == 201
    assert client.post("/api/drill", json={"fault": "bad_release"}).status_code == 409
    assert "fault" not in client.get("/api/drill").json()
    send(*[{"status": 500, "message": "OperationalError: connection refused"}] * 30)
    check()
    [before] = client.get("/api/incidents").json()
    assert before["real_fault"] is None
    after = client.post(f"/api/incidents/{before['id']}/diagnosis").json()
    assert (after["cause"], after["real_fault"]) == ("database", "database_down")
    assert client.get("/api/score").json() == [{"source": "rules", "total": 1, "correct": 1}]
    assert client.delete("/api/drill").status_code == 204


def test_old_errors_are_not_blamed_for_a_new_incident(client, send, sql):
    recent = (datetime.now(timezone.utc) - timedelta(seconds=20)).isoformat()
    send(*[{"status": 500, "message": "TypeError: old bug", "at": recent}] * 40)
    sql("INSERT INTO incidents (service, rule, value, opened_at, resolved_at) VALUES "
        "('demo-shop', 'error_rate', 1, now() - interval '20 seconds', now() - interval '10 seconds')")
    send(*[{"status": 500, "message": "OperationalError: database refused"}] * 30)
    check()
    newest = client.get("/api/incidents").json()[0]
    assert client.post(f"/api/incidents/{newest['id']}/diagnosis").json()["cause"] == "database"


def test_new_drill_waits_for_recovery(client, send, monkeypatch):
    monkeypatch.setattr(main, "set_shop_fault", lambda fault: None)
    send(*[{"status": 500}] * 30)
    check()
    assert client.get("/api/drill").json()["recovering"] is True
    assert client.post("/api/drill", json={"fault": "bad_release"}).status_code == 409


def test_drill_is_not_recorded_if_the_shop_is_down(client, sql, monkeypatch):
    monkeypatch.setattr(config, "SHOP_URL", "http://127.0.0.1:9")
    assert client.post("/api/drill", json={"fault": "bad_release"}).status_code == 502
    assert sql("SELECT * FROM drills") == []


def test_chart_shows_gaps_instead_of_zeros(client, send):
    send({"status": 500, "at": (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()})
    points = client.get("/api/series", params={"service": "demo-shop", "minutes": 2}).json()
    assert [p["error_rate"] for p in points if p["requests"]] == [1.0]
    assert all(p["error_rate"] is None and p["p95"] is None for p in points if not p["requests"])


def test_unknown_incident(client):
    assert client.post("/api/incidents/999/diagnosis").status_code == 404
