"""Decides whether a service is unhealthy. Plain arithmetic, no AI."""
from app import config


def find_problems(total: int, errors: int, p95_ms: float | None, scale: float = 1) -> dict[str, float]:
    """Returns the broken rules and the value that broke each one. scale=0.5 means half the usual limits."""
    if total < config.MIN_REQUESTS:
        return {}
    problems = {}
    if errors / total > config.MAX_ERROR_RATE * scale:
        problems["error_rate"] = errors / total
    if p95_ms is not None and p95_ms > config.MAX_P95_MS * scale:
        problems["slow"] = p95_ms
    return problems


def check_services(conn) -> None:
    """Opens an incident for each new problem and closes the ones that are over."""
    rows = conn.execute(
        """SELECT service, count(*) AS total, count(*) FILTER (WHERE status >= 500) AS errors,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
           FROM logs WHERE at > now() - make_interval(secs => %s) AND at <= now() GROUP BY service""",
        (config.WINDOW_SECONDS,),
    ).fetchall()
    for r in rows:
        problems = find_problems(r["total"], r["errors"], r["p95"])
        for rule, value in problems.items():
            conn.execute(
                """INSERT INTO incidents (service, rule, value) VALUES (%s, %s, %s)
                   ON CONFLICT (service, rule) WHERE resolved_at IS NULL
                   DO UPDATE SET value = GREATEST(incidents.value, EXCLUDED.value)""",
                (r["service"], rule, value),
            )
        not_over = find_problems(r["total"], r["errors"], r["p95"], config.CLOSE_AT)
        if r["total"] >= config.MIN_REQUESTS:  # silence is not recovery, so a quiet service stays open
            conn.execute(
                "UPDATE incidents SET resolved_at = now() "
                "WHERE service = %s AND resolved_at IS NULL AND NOT rule = ANY(%s)",
                (r["service"], list(not_over)),
            )
