"""Moves logs from the Redis queue into PostgreSQL and runs the health checks.

A batch is acknowledged only after PostgreSQL has saved it. If the worker dies in between, the batch
is still in Redis and is read again. Log IDs are unique, so reading it twice cannot store it twice.
"""
import json
import logging
import time

import psycopg
import psycopg_pool
import redis

from app import config
from app.db import make_pool
from app.rules import check_services

log = logging.getLogger("worker")
NAME = "worker-1"


def make_group(r: redis.Redis) -> None:
    try:
        r.xgroup_create(config.STREAM, config.GROUP, id="0", mkstream=True)
    except redis.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


def read(r: redis.Redis, unfinished: bool, wait_ms: int = 1000) -> list:
    """unfinished=True returns batches this worker took earlier but never acknowledged."""
    reply = r.xreadgroup(config.GROUP, NAME, {config.STREAM: "0" if unfinished else ">"},
                         count=20, block=None if unfinished else wait_ms)
    return reply[0][1] if reply else []


def save(pool, batches: list) -> None:
    logs = [entry for _, fields in batches for entry in json.loads(fields[b"logs"])]
    with pool.connection() as conn, conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO logs (id, service, method, route, status, latency_ms, message, at)
               VALUES (%(id)s, %(service)s, %(method)s, %(route)s, %(status)s, %(latency_ms)s, %(message)s, %(at)s)
               ON CONFLICT (id) DO NOTHING""", logs)


def finish(r: redis.Redis, batches: list) -> None:
    ids = [i for i, _ in batches]
    r.pipeline().xack(config.STREAM, config.GROUP, *ids).xdel(config.STREAM, *ids).execute()


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    r, pool = redis.Redis.from_url(config.REDIS_URL), make_pool()
    unfinished, next_check = True, 0.0
    log.info("worker started")
    while True:
        try:
            make_group(r)
            batches = read(r, unfinished)
            if batches:
                save(pool, batches)
                finish(r, batches)
            else:
                unfinished = False
            if time.monotonic() >= next_check:
                with pool.connection() as conn:
                    check_services(conn)
                next_check = time.monotonic() + config.CHECK_EVERY
        except (psycopg.Error, redis.RedisError, psycopg_pool.PoolTimeout) as e:
            log.warning("will retry in 2s: %s", e)
            unfinished = True
            time.sleep(2)


if __name__ == "__main__":
    run()
