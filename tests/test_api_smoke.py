"""API smoke tests with FastAPI's TestClient. No network: LLM_PROVIDER=none (conftest), in-memory storage."""

import base64
import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from src.api import deps, main, storage
from src.api.logging_setup import JsonFormatter

ROOT = Path(__file__).resolve().parent.parent
DECISION_SCHEMA = json.loads((ROOT / "contracts" / "decision.schema.json").read_text(encoding="utf-8"))
DECISION_VALIDATOR = Draft202012Validator(DECISION_SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
SUBMISSION = json.loads((ROOT / "contracts" / "samples" / "submission_example.json").read_text(encoding="utf-8"))
FORM = ("employee_id", "grade", "trip_purpose", "travel_start", "travel_end", "submitted_on", "prior_approval_id")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("GIT_SHA", raising=False)
    storage.reset()
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    main.app.dependency_overrides.clear()
    storage.reset()


def submit(client, body):
    return client.post("/claims", json=body)


def as_submission(mock_claim):
    """A contracts/samples mock claim -> a POST /claims body (bill text only; the server extracts)."""
    body = {f: mock_claim.get(f) for f in FORM}
    body["bills"] = [{"filename": Path(b["source_file"]).name, "raw_text": b["raw_text"]} for b in mock_claim["bills"]]
    return body


# --------------------------------------------------------------------------- service endpoints


def test_health_without_a_database(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "not_configured", "storage": "memory"}


def test_health_with_a_database_that_answers(client, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:secret@db.example:5432/claims")
    main.app.dependency_overrides[deps.get_db_ping] = lambda: lambda url: True
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["db"] == "ok"


@pytest.mark.parametrize(
    "backend, url, answers, status, body",
    [
        ("memory", None, None, 200, {"status": "ok", "db": "not_configured", "storage": "memory"}),
        ("memory", "postgresql://u:p@db:5432/c", True, 200, {"status": "ok", "db": "ok", "storage": "memory"}),
        # memory storage doesn't need the database: report it as down, but the API is healthy
        ("memory", "postgresql://u:p@db:5432/c", False, 200, {"status": "ok", "db": "down", "storage": "memory"}),
        ("postgres", "postgresql://u:p@db:5432/c", True, 200, {"status": "ok", "db": "ok", "storage": "postgres"}),
        (
            "postgres",
            "postgresql://u:p@db:5432/c",
            False,
            503,
            {"status": "error", "db": "down", "storage": "postgres"},
        ),
        ("postgres", None, None, 503, {"status": "error", "db": "not_configured", "storage": "postgres"}),
    ],
    ids=["mem-no-db", "mem-db-up", "mem-db-down", "pg-up", "pg-down", "pg-not-configured"],
)
def test_health_matrix(client, monkeypatch, backend, url, answers, status, body):
    monkeypatch.setattr(storage, "BACKEND", backend)
    if url:
        monkeypatch.setenv("DATABASE_URL", url)
        main.app.dependency_overrides[deps.get_db_ping] = lambda: lambda _url: answers
    r = client.get("/health")
    assert (r.status_code, r.json()) == (status, body)


def test_health_real_ping_never_logs_the_url(client, monkeypatch, caplog):
    monkeypatch.setattr(storage, "BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:secret-pw@127.0.0.1:1/claims")  # nothing listens on port 1
    with caplog.at_level(logging.WARNING):
        r = client.get("/health")
    assert r.status_code == 503 and r.json()["db"] == "down"
    formatter = JsonFormatter()
    lines = [formatter.format(rec) for rec in caplog.records]
    assert any('"db_ping_failed"' in line for line in lines)
    assert all("secret-pw" not in line for line in lines)  # not in the message, the fields or a traceback


def test_version_has_both_keys(client):
    body = client.get("/version").json()
    assert set(body) == {"commit_sha", "model_version"}
    assert body["commit_sha"] and body["model_version"].startswith("rules-v1+")


def test_version_prefers_git_sha_env(client, monkeypatch):
    monkeypatch.setenv("GIT_SHA", "abc1234")
    assert client.get("/version").json()["commit_sha"] == "abc1234"


# --------------------------------------------------------------------------- claim flow


def test_submit_decide_get_roundtrip(client, caplog):
    r = submit(client, SUBMISSION)
    assert r.status_code == 201
    created = r.json()
    assert created["claim_id"].startswith("CLM-") and len(created["bill_ids"]) == 1

    with caplog.at_level(logging.INFO, logger="src.api"):
        d = client.post(f"/claims/{created['claim_id']}/decide")
    assert d.status_code == 200
    decision = d.json()
    assert [e.message for e in DECISION_VALIDATOR.iter_errors(decision)] == []
    assert (decision["decision"], decision["rule_id"]) == ("APPROVE", "R0")
    logged = [r for r in caplog.records if r.getMessage() == "decision"]  # structured: fields are attributes
    assert len(logged) == 1
    assert (logged[0].claim_id, logged[0].decision, logged[0].rule_id, logged[0].model_version) == (
        created["claim_id"],
        "APPROVE",
        "R0",
        decision["model_version"],
    )

    g = client.get(f"/claims/{created['claim_id']}").json()
    assert g["decision"] == decision
    assert g["claim"]["bills"][0]["extracted"]["amount"] == 567.0
    assert g["claim"]["bills"][0]["source_file"] == "lunch_receipt.txt"


def test_all_six_sample_claims_through_the_api(client, mock_claims, expected_decisions):
    """Submitted in processing order (CLM-9001 before CLM-9006), regex extraction, decided via the API."""
    ids = {}
    for m in mock_claims:
        r = submit(client, as_submission(m))
        assert r.status_code == 201, r.json()
        ids[m["claim_id"]] = r.json()["claim_id"]
    for mock_id, exp in expected_decisions.items():
        d = client.post(f"/claims/{ids[mock_id]}/decide").json()
        assert (d["decision"], d["rule_id"]) == (exp["decision"], exp["rule_id"]), (mock_id, d["reason"])


def test_missing_form_fields_are_allowed_and_give_needs_info(client):
    body = {"submitted_on": "2026-11-10", "bills": SUBMISSION["bills"]}
    claim_id = submit(client, body).json()["claim_id"]
    d = client.post(f"/claims/{claim_id}/decide").json()
    assert (d["decision"], d["rule_id"]) == ("NEEDS_INFO", "R1")


def test_deciding_twice_keeps_the_latest(client):
    claim_id = submit(client, SUBMISSION).json()["claim_id"]
    client.post(f"/claims/{claim_id}/decide")
    second = client.post(f"/claims/{claim_id}/decide").json()
    assert client.get(f"/claims/{claim_id}").json()["decision"] == second
    assert len(storage.get_db().conn.audit_log) == 2
    assert {a["actor"] for a in storage.get_db().conn.audit_log} == {"api"}


# --------------------------------------------------------------------------- errors


@pytest.mark.parametrize(
    "body, loc",
    [
        ({"submitted_on": "2026-11-10"}, "body"),  # bills missing
        ({**SUBMISSION, "bills": []}, "bills"),  # no bills
        ({**SUBMISSION, "grade": "G9"}, "grade"),  # not in the enum
        ({**SUBMISSION, "employee_id": 101}, "employee_id"),  # wrong type
        ({**SUBMISSION, "submitted_on": "10/11/2026"}, "submitted_on"),  # not a date
        ({**SUBMISSION, "claim_id": "CLM-0001"}, "body"),  # client may not send IDs
        ({**SUBMISSION, "bills": [{"filename": "a.txt"}]}, "bills/0"),  # no text
        ({**SUBMISSION, "bills": [{"filename": "a.txt", "raw_text": "x", "pdf_base64": "eA=="}]}, "bills/0"),  # both
        ({**SUBMISSION, "bills": [{"filename": "a.pdf", "pdf_base64": "%%%"}]}, "bills/0/pdf_base64"),  # bad base64
        (
            {**SUBMISSION, "bills": [{"filename": "a.pdf", "pdf_base64": base64.b64encode(b"just text").decode()}]},
            "bills/0/pdf_base64",
        ),  # not a PDF
    ],
)
def test_bad_input_is_422_with_clear_detail(client, body, loc):
    r = submit(client, body)
    assert r.status_code == 422
    out = r.json()
    assert out["error"] == "validation_error"
    assert any(p["loc"] == loc for p in out["detail"]), out["detail"]
    assert storage.get_db().conn.claims == []  # nothing stored


def test_body_that_is_not_json_is_422(client):
    r = client.post("/claims", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"][0]["message"] == "request body is not valid JSON"


@pytest.mark.parametrize("method, path", [("post", "/claims/CLM-0042/decide"), ("get", "/claims/CLM-0042")])
def test_unknown_claim_is_404(client, method, path):
    r = getattr(client, method)(path)
    assert r.status_code == 404
    assert r.json() == {"error": "not_found", "detail": "Claim CLM-0042 not found"}


def test_unknown_route_is_json_404(client):
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["error"] == "not_found"


def test_unexpected_error_is_500_json_without_traceback(client, monkeypatch):
    claim_id = submit(client, SUBMISSION).json()["claim_id"]

    def boom(claim, db):
        raise RuntimeError("boom secret")

    main.app.dependency_overrides[deps.get_decider] = lambda: boom
    r = client.post(f"/claims/{claim_id}/decide", headers={"X-Request-ID": "trace-500"})
    assert r.status_code == 500
    assert r.json() == {
        "error": "internal_error",
        "detail": "Unexpected error (request ID trace-500). The details are in the server log.",
    }
    assert r.headers["X-Request-ID"] == "trace-500"  # the client can quote it in a bug report
    assert "Traceback" not in r.text and "boom" not in r.text


# --------------------------------------------------------------------------- employees + docs


def test_employee_claims(client):
    claim_id = submit(client, SUBMISSION).json()["claim_id"]
    r = client.get("/employees/EMP-0101/claims", params={"start": "2026-11-01", "end": "2026-11-30"})
    assert r.status_code == 200 and [c["claim_id"] for c in r.json()] == [claim_id]
    assert client.get("/employees/EMP-0101/claims", params={"start": "2026-12-01", "end": "2026-12-31"}).json() == []


@pytest.mark.parametrize(
    "path, params",
    [
        ("/employees/BAD/claims", {"start": "2026-11-01", "end": "2026-11-30"}),
        ("/employees/EMP-0101/claims", {"start": "2026-11-30", "end": "2026-11-01"}),
        ("/employees/EMP-0101/claims", {"start": "yesterday", "end": "2026-11-01"}),
        ("/employees/EMP-0101/claims", {"start": "2026-11-01"}),
    ],
)
def test_employee_claims_bad_params_are_422(client, path, params):
    r = client.get(path, params=params)
    assert r.status_code == 422 and r.json()["error"] == "validation_error"


def test_every_endpoint_is_documented(client):
    spec = client.get("/openapi.json").json()
    ops = [(p, m, op) for p, item in spec["paths"].items() for m, op in item.items()]
    assert len(ops) == 6
    for path, method, op in ops:
        assert op.get("summary") and op.get("description"), (method, path)
    body = spec["paths"]["/claims"]["post"]["requestBody"]["content"]["application/json"]
    # FastAPI drops null values when it writes the OpenAPI spec; the example is otherwise the contract sample
    assert body["example"] == {k: v for k, v in SUBMISSION.items() if v is not None}
    assert "bills" in body["schema"]["properties"]
