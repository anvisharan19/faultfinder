from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import config


def make_pool() -> ConnectionPool:
    return ConnectionPool(config.DATABASE_URL, min_size=1, max_size=10, open=True, kwargs={"row_factory": dict_row})


def create_tables(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(4201)")  # two copies starting together must not clash
        conn.execute((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
