import os

os.environ["INGEST_KEYS"] = "demo-shop:shop-key,billing:billing-key"
os.environ["GROQ_API_KEY"] = os.environ["GEMINI_API_KEY"] = ""  # tests never call a real AI service
os.environ.setdefault("DATABASE_URL", "postgresql://faultfinder:dev-only@localhost:5433/faultfinder_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6380/9")

import pytest
from fastapi.testclient import TestClient

from app import worker
from app.main import app


@pytest.fixture
def client():
    assert "test" in os.environ["DATABASE_URL"], "refusing to empty a database that isn't for tests"
    with TestClient(app) as c:
        with app.state.pool.connection() as conn:
            conn.execute("TRUNCATE logs, incidents, diagnoses, drills RESTART IDENTITY")
        app.state.redis.flushdb()
        worker.make_group(app.state.redis)
        yield c


@pytest.fixture
def send(client):
    def _send(*logs, key="shop-key", save=True):
        base = {"method": "GET", "route": "/products", "status": 200, "latency_ms": 20}
        reply = client.post("/api/logs", json={"logs": [{**base, **x} for x in logs]}, headers={"X-API-Key": key})
        if save:
            batches = worker.read(app.state.redis, unfinished=False, wait_ms=50)
            if batches:  # refused logs never reach the queue
                worker.save(app.state.pool, batches)
                worker.finish(app.state.redis, batches)
        return reply
    return _send


@pytest.fixture
def sql(client):
    def _sql(query, *args):
        with app.state.pool.connection() as conn:
            cur = conn.execute(query, args)
            return cur.fetchall() if cur.description else None
    return _sql
