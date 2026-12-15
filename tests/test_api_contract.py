"""Contract tests: the API, checked against the JSON Schemas in contracts/ (the single source of truth).

Unlike the smoke tests, nothing here restates a field list: every response is validated
against contracts/*.schema.json, so a drift between code and contract fails a test.

The end-to-end test replays the six contract samples through HTTP only (POST /claims ->
POST /claims/{id}/decide -> GET /claims/{id}) and compares the result with
contracts/samples/expected_decisions.csv: extraction (regex, no LLM), duplicate detection
across claims, the rules and the precedence, all through the public API.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from src.api import main, storage

CONTRACTS = Path(__file__).resolve().parent.parent / "contracts"
FORM_FIELDS = (
    "employee_id",
    "grade",
    "trip_purpose",
    "travel_start",
    "travel_end",
    "submitted_on",
    "prior_approval_id",
)


def validator(name: str) -> Draft202012Validator:
    schema = json.loads((CONTRACTS / name).read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


CLAIM = validator("claim.schema.json")
DECISION = validator("decision.schema.json")
SUBMISSION = validator("claim_submission.schema.json")
# The error body every non-2xx JSON response uses (CLAUDE.md, docs/api.md).
ERROR = Draft202012Validator(
    {
        "type": "object",
        "required": ["error", "detail"],
        "additionalProperties": False,
        "properties": {"error": {"type": "string", "minLength": 1}, "detail": {}},
    }
)


def problems(v: Draft202012Validator, instance) -> list[str]:
    """Readable schema violations: '<json path>: <message>'."""
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in v.iter_errors(instance)]


def as_submission(claim: dict) -> dict:
    """A claim.schema.json sample -> the POST /claims body a client would send (text only; the server extracts)."""
    body = {f: claim.get(f) for f in FORM_FIELDS}
    body["bills"] = [{"filename": Path(b["source_file"]).name, "raw_text": b["raw_text"]} for b in claim["bills"]]
    return body


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    storage.reset()
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    main.app.dependency_overrides.clear()
    storage.reset()


# --------------------------------------------------------------------------- the samples themselves


def test_samples_follow_the_contracts(mock_claims, submission_example):
    assert problems(SUBMISSION, submission_example) == []
    for claim in mock_claims:
        assert problems(CLAIM, claim) == [], claim["claim_id"]
        assert problems(SUBMISSION, as_submission(claim)) == [], claim["claim_id"]


def test_openapi_request_body_is_the_contract():
    """/docs shows exactly contracts/claim_submission.schema.json for POST /claims (no hand-copied variant)."""
    contract = json.loads((CONTRACTS / "claim_submission.schema.json").read_text(encoding="utf-8"))
    contract.pop("$schema")
    body = main.app.openapi()["paths"]["/claims"]["post"]["requestBody"]["content"]["application/json"]
    assert body["schema"] == contract
    assert problems(SUBMISSION, body["example"]) == []


# --------------------------------------------------------------------------- end to end through HTTP


def test_samples_end_to_end_match_expected_decisions(client, mock_claims, expected_decisions):
    # Submit in (submitted_on, claim_id) order, as the batch pipeline does: the earlier claim keeps the
    # original bill, so CLM-9006's copy of CLM-9001's bill is the duplicate.
    new_id = {}
    for claim in mock_claims:
        r = client.post("/claims", json=as_submission(claim))
        assert r.status_code == 201, (claim["claim_id"], r.json())
        created = r.json()
        assert len(created["bill_ids"]) == len(claim["bills"])
        new_id[claim["claim_id"]] = created["claim_id"]

    got, want = {}, {}
    for sample_id, claim_id in new_id.items():
        stored = client.get(f"/claims/{claim_id}").json()
        assert problems(CLAIM, stored["claim"]) == [], sample_id
        assert stored["decision"] is None  # not decided yet

        r = client.post(f"/claims/{claim_id}/decide")
        assert r.status_code == 200, (sample_id, r.json())
        decision = r.json()
        assert problems(DECISION, decision) == [], sample_id
        assert decision["claim_id"] == claim_id
        assert decision["rule_id"] == (decision["all_rule_hits"] or ["R0"])[0], "rule_id is the top hit"

        assert client.get(f"/claims/{claim_id}").json()["decision"] == decision  # GET shows what was stored
        got[sample_id] = (decision["decision"], decision["rule_id"])
        want[sample_id] = (expected_decisions[sample_id]["decision"], expected_decisions[sample_id]["rule_id"])

    assert got == want


def test_deciding_again_stores_a_new_latest_decision(client, submission_example):
    claim_id = client.post("/claims", json=submission_example).json()["claim_id"]
    first = client.post(f"/claims/{claim_id}/decide").json()
    second = client.post(f"/claims/{claim_id}/decide").json()
    assert problems(DECISION, second) == []
    assert (first["decision"], first["rule_id"]) == (second["decision"], second["rule_id"])  # deterministic
    assert client.get(f"/claims/{claim_id}").json()["decision"] == second


def test_employee_claims_returns_stored_claims(client, submission_example):
    claim_id = client.post("/claims", json=submission_example).json()["claim_id"]
    r = client.get(
        f"/employees/{submission_example['employee_id']}/claims", params={"start": "2026-01-01", "end": "2026-12-31"}
    )
    assert r.status_code == 200
    assert claim_id in [c["claim_id"] for c in r.json()]


# --------------------------------------------------------------------------- errors keep one shape


def _bill(**fields):
    return {"filename": "b.txt", **fields}


BAD_REQUESTS = {
    "unknown-claim": ("GET", "/claims/CLM-0999", None, 404),
    "decide-unknown-claim": ("POST", "/claims/CLM-0999/decide", None, 404),
    "unknown-path": ("GET", "/nope", None, 404),
    "wrong-method": ("DELETE", "/claims/CLM-0001", None, 405),
    "empty-body": ("POST", "/claims", {}, 422),
    "not-an-object": ("POST", "/claims", [1, 2], 422),
    "no-bills": ("POST", "/claims", {"submitted_on": "2026-11-10", "bills": []}, 422),
    "bad-date": ("POST", "/claims", {"submitted_on": "10/11/2026", "bills": [_bill(raw_text="x")]}, 422),
    "bad-employee-id": (
        "POST",
        "/claims",
        {"employee_id": "E1", "submitted_on": "2026-11-10", "bills": [_bill(raw_text="x")]},
        422,
    ),
    "unknown-field": ("POST", "/claims", {"submitted_on": "2026-11-10", "bills": [_bill(raw_text="x")], "x": 1}, 422),
    "bill-without-text": ("POST", "/claims", {"submitted_on": "2026-11-10", "bills": [_bill()]}, 422),
    "bill-with-both": (
        "POST",
        "/claims",
        {"submitted_on": "2026-11-10", "bills": [_bill(raw_text="x", pdf_base64="eA==")]},
        422,
    ),
    "bad-base64": ("POST", "/claims", {"submitted_on": "2026-11-10", "bills": [_bill(pdf_base64="***")]}, 422),
    "employee-bad-dates": ("GET", "/employees/EMP-0101/claims?start=2026-12-01&end=2026-11-01", None, 422),
    "employee-missing-dates": ("GET", "/employees/EMP-0101/claims", None, 422),
    "employee-bad-id": ("GET", "/employees/bob/claims?start=2026-11-01&end=2026-11-30", None, 422),
}


@pytest.mark.parametrize("method, path, body, status", BAD_REQUESTS.values(), ids=BAD_REQUESTS.keys())
def test_errors_use_one_json_shape(client, method, path, body, status):
    r = client.request(method, path, json=body)
    assert r.status_code == status, r.text
    assert problems(ERROR, r.json()) == []
    assert "Traceback" not in r.text


def test_405_lists_allowed_methods(client):
    r = client.delete("/claims/CLM-0001")
    assert r.status_code == 405 and r.headers["Allow"] == "GET"


def test_invalid_json_body_is_422(client):
    r = client.post("/claims", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and problems(ERROR, r.json()) == []


def test_manager_note_round_trips_through_the_api(client, submission_example):
    body = {**submission_example, "manager_note": "Saturday client workshop"}
    claim_id = client.post("/claims", json=body).json()["claim_id"]
    stored = client.get(f"/claims/{claim_id}").json()["claim"]
    assert stored["manager_note"] == "Saturday client workshop"
    assert problems(CLAIM, stored) == []


def test_missing_form_fields_are_stored_and_need_info(client):
    """Missing claim-form fields are not a 422: the claim is stored and R1 returns NEEDS_INFO (interfaces.md)."""
    body = {"submitted_on": "2026-11-10", "bills": [_bill(raw_text="Cafe\nBill No: 1\nDate: 2026-11-09\nTotal: 100")]}
    r = client.post("/claims", json=body)
    assert r.status_code == 201
    decision = client.post(f"/claims/{r.json()['claim_id']}/decide").json()
    assert problems(DECISION, decision) == []
    assert (decision["decision"], decision["rule_id"]) == ("NEEDS_INFO", "R1")
