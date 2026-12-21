"""Fast tests that need no database."""
import json

import httpx
import pytest

from app import config, diagnose
from app.rules import find_problems

DB_LINE = '40x GET /orders -> 500 in 12 ms: OperationalError: connection to "db" refused'


@pytest.mark.parametrize("total, errors, p95, expected", [
    (100, 0, 80, set()),
    (100, 5, 80, set()),                      # exactly 5% is still allowed
    (100, 6, 80, {"error_rate"}),
    (100, 0, 501, {"slow"}),
    (100, 50, 900, {"error_rate", "slow"}),
    (19, 19, 900, set()),                     # too few requests to judge
    (0, 0, None, set()),
])
def test_find_problems(total, errors, p95, expected):
    assert set(find_problems(total, errors, p95)) == expected


@pytest.mark.parametrize("secret", ["asha@example.com", "9876543210", "gsk_abcdefgh12345678", "password=hunter2",
                                    "api_key: abc123", "Bearer eyJ0eXAi1"])
def test_secrets_never_leave(secret):
    assert secret.split()[-1].split("=")[-1] not in diagnose.redact(f"login failed for {secret} today")


def test_redact_keeps_useful_text():
    line = "payment provider returned 401 invalid api key"
    assert diagnose.redact(line) == line


def answer(**changes):
    return json.dumps({"cause": "database", "summary": "The database is down.", "next_step": "Check it.",
                       "evidence": 'connection to "db" refused', **changes})


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "test")

    def _ai(reply):
        def fake(*_):
            if isinstance(reply, Exception):
                raise reply
            return reply
        monkeypatch.setattr(diagnose, "ask_ai", fake)
        return diagnose.diagnose([DB_LINE], "error_rate")
    return _ai


def test_good_ai_answer_is_used(ai):
    source, model, d, note = ai(answer())
    assert (source, model, d.cause, note) == ("ai", config.GROQ_MODEL, "database", "")


def test_second_ai_is_asked_when_the_first_fails(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "one")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "two")

    def fake(service, *_):
        if service[0] == "Groq":
            raise httpx.ConnectError("offline")
        return answer()
    monkeypatch.setattr(diagnose, "ask_ai", fake)
    source, model, d, note = diagnose.diagnose([DB_LINE], "error_rate")
    assert (source, model, d.cause) == ("ai", config.GEMINI_MODEL, "database") and "Groq" in note


@pytest.mark.parametrize("reply", [
    answer(evidence="disk is completely full"),     # made-up evidence
    answer(evidence="to"),                          # too short to prove anything
    answer(cause="aliens"),
    "not json",
    httpx.ConnectError("offline"),
])
def test_bad_ai_answer_falls_back_to_rules(ai, reply):
    source, _, d, note = ai(reply)
    assert source == "rules" and d.cause == "database" and note


@pytest.mark.parametrize("line, cause", [
    (DB_LINE, "database"),
    ("9x POST /checkout -> 502 in 30 ms: payment provider returned 401 invalid api key", "bad_credentials"),
    ("9x GET /products -> 500 in 5 ms: TypeError: can't multiply None", "code_bug"),
    ("9x POST /checkout -> 200 in 1100 ms: payment provider took 1080 ms", "slow_dependency"),
    ("9x GET /x -> 500 in 401 ms: (no message)", "unknown"),    # 401 here is a duration
])
def test_rules(line, cause):
    assert diagnose.by_rules([line], "error_rate").cause == cause
