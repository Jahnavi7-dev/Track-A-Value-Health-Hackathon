"""Request ID middleware: header in and out, log correlation, access log, crash path."""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from src.api import deps, main, storage
from src.api.logging_setup import JsonFormatter
from src.api.middleware import request_id_from

SUBMISSION = {
    "employee_id": "EMP-0101",
    "grade": "G2",
    "trip_purpose": "Client visit",
    "travel_start": "2026-11-10",
    "travel_end": "2026-11-12",
    "submitted_on": "2026-11-20",
    "prior_approval_id": None,
    "bills": [{"filename": "meal.txt", "raw_text": "Cafe Udupi\nBill No: 77\nDate: 2026-11-11\nTotal: Rs 450"}],
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    storage.reset()
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    main.app.dependency_overrides.clear()
    storage.reset()


def json_lines(caplog) -> list[dict]:
    """The captured records as our JSON formatter writes them (request_id included)."""
    formatter = JsonFormatter()
    return [json.loads(formatter.format(r)) for r in caplog.records]


# --------------------------------------------------------------------------- choosing the ID


@pytest.mark.parametrize("given", ["abc-123", "a.b_c", "x" * 64, "5f2b8c0e9d1a4b7f8e6c3a2d1b0f9e8d"])
def test_safe_caller_id_is_kept(given):
    assert request_id_from([(b"x-request-id", given.encode())]) == given


@pytest.mark.parametrize(
    "given",
    ["", "x" * 65, "has space", 'quote"injection', "new\nline", "emoji-☃"],
    ids=["empty", "too-long", "space", "quote", "newline", "non-ascii"],
)
def test_unsafe_caller_id_is_replaced(given):
    chosen = request_id_from([(b"X-Request-ID", given.encode("utf-8"))])
    assert chosen != given and len(chosen) == 32 and int(chosen, 16) >= 0


def test_missing_header_gets_new_id():
    a, b = request_id_from([]), request_id_from([])
    assert len(a) == 32 and a != b


# --------------------------------------------------------------------------- through the app


def test_every_response_has_an_id(client):
    for r in (client.get("/health"), client.get("/claims/CLM-0000"), client.post("/claims", json={})):
        assert len(r.headers["X-Request-ID"]) == 32, r.status_code


def test_caller_id_is_echoed(client):
    assert client.get("/health", headers={"X-Request-ID": "judge-check-1"}).headers["X-Request-ID"] == "judge-check-1"


def test_all_log_lines_of_a_request_share_its_id(client, caplog):
    claim_id = client.post("/claims", json=SUBMISSION).json()["claim_id"]
    caplog.clear()
    with caplog.at_level(logging.INFO):
        client.post(f"/claims/{claim_id}/decide", headers={"X-Request-ID": "decide-42"})
    lines = json_lines(caplog)
    events = {line["event"] for line in lines}
    assert {"decision", "request"} <= events
    assert {line["request_id"] for line in lines} == {"decide-42"}


def test_access_log_line(client, caplog):
    with caplog.at_level(logging.INFO, logger="src.api.access"):
        client.get("/claims/CLM-0000")
    (line,) = [entry for entry in json_lines(caplog) if entry["event"] == "request"]
    assert (line["method"], line["path"], line["status"], line["level"]) == ("GET", "/claims/CLM-0000", 404, "INFO")
    assert isinstance(line["latency_ms"], float) and line["latency_ms"] >= 0


def test_crash_is_logged_with_id_and_traceback(client, monkeypatch, caplog):
    claim_id = client.post("/claims", json=SUBMISSION).json()["claim_id"]

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    main.app.dependency_overrides[deps.get_decider] = lambda: boom
    with caplog.at_level(logging.INFO):
        r = client.post(f"/claims/{claim_id}/decide", headers={"X-Request-ID": "crash-1"})
    assert r.status_code == 500 and r.headers["X-Request-ID"] == "crash-1"
    lines = {line["event"]: line for line in json_lines(caplog)}
    assert lines["unhandled_error"]["request_id"] == "crash-1"
    assert lines["unhandled_error"]["exc_type"] == "RuntimeError" and "boom" in lines["unhandled_error"]["traceback"]
    assert lines["request"]["status"] == 500 and lines["request"]["level"] == "WARNING"
