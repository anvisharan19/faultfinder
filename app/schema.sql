CREATE TABLE IF NOT EXISTS logs (
    id         uuid PRIMARY KEY,            -- chosen by the sender, so a resend is stored once
    service    text NOT NULL,
    method     text NOT NULL,
    route      text NOT NULL,
    status     smallint NOT NULL,
    latency_ms real NOT NULL,
    message    text NOT NULL DEFAULT '',
    at         timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS logs_service_at ON logs (service, at DESC);

CREATE TABLE IF NOT EXISTS incidents (
    id          serial PRIMARY KEY,
    service     text NOT NULL,
    rule        text NOT NULL,              -- 'error_rate' or 'slow'
    value       real NOT NULL,
    opened_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz
);
-- The database itself guarantees one open incident per problem.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_incident ON incidents (service, rule) WHERE resolved_at IS NULL;

CREATE TABLE IF NOT EXISTS diagnoses (
    incident_id integer PRIMARY KEY REFERENCES incidents (id) ON DELETE CASCADE,
    source      text NOT NULL,              -- 'ai' or 'rules'
    model       text NOT NULL DEFAULT '',   -- which AI model answered
    rules_cause text NOT NULL,              -- what the simple rules said, to compare with the AI
    cause       text NOT NULL,
    summary     text NOT NULL,
    evidence    text NOT NULL,
    next_step   text NOT NULL,
    note        text NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- The answer key: which fault was really switched on. Never shown to the AI.
CREATE TABLE IF NOT EXISTS drills (
    id         serial PRIMARY KEY,
    fault      text NOT NULL,
    cause      text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    ended_at   timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS one_running_drill ON drills ((true)) WHERE ended_at IS NULL;
