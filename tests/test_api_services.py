"""Unit tests for src/api/services.py: the API's behaviour without HTTP, with fake collaborators."""

import hashlib
import json

import pytest

from src.api import services
from src.api.errors import ApiError


class FakeDb:
    """Records calls; implements only what the services use (Member 1's signatures, conn already bound)."""

    def __init__(self, claims=None):
        self.claims = dict(claims or {})
        self.saved = []
        self.issued = 0

    def new_ids(self, n_bills):
        self.issued += 1
        return f"CLM-{self.issued:04d}", [f"BILL-{self.issued:03d}{i:02d}" for i in range(n_bills)]

    def insert_claim(self, claim):
        stored = {**claim, "bills": [{**b, "is_duplicate": b["raw_text"] == "dup"} for b in claim["bills"]]}
        self.claims[claim["claim_id"]] = stored
        return stored

    def get_claim(self, claim_id):
        return self.claims.get(claim_id)

    def save_decision(self, decision, rule_hits, input_hash, actor):
        self.saved.append((decision, rule_hits, input_hash, actor))
        return len(self.saved)


def no_extract(claim):
    return claim


BODY = {"submitted_on": "2026-11-10", "employee_id": "EMP-0101", "bills": [{"filename": "a.txt", "raw_text": "x"}]}


# --------------------------------------------------------------------------- create_claim


def test_create_claim_assigns_ids_and_stores_form_and_bills():
    db = FakeDb()
    body = {**BODY, "bills": [{"filename": "a.txt", "raw_text": "one"}, {"filename": "b.txt", "raw_text": "two"}]}
    assert services.create_claim(body, db, no_extract) == {
        "claim_id": "CLM-0001",
        "bill_ids": ["BILL-00100", "BILL-00101"],
    }
    stored = db.claims["CLM-0001"]
    assert stored["employee_id"] == "EMP-0101" and stored["grade"] is None  # missing form field -> None (R1)
    assert [(b["source_file"], b["raw_text"]) for b in stored["bills"]] == [("a.txt", "one"), ("b.txt", "two")]


def test_manager_note_is_stored_with_the_claim():
    """v1.1: R14 needs the claim form's manager_note, so the API must keep it."""
    db = FakeDb()
    services.create_claim({**BODY, "manager_note": "Client workshop on Saturday"}, db, no_extract)
    assert db.claims["CLM-0001"]["manager_note"] == "Client workshop on Saturday"


def test_create_claim_runs_the_extractor_before_storing():
    db = FakeDb()

    def extract(claim):
        return {**claim, "bills": [{**b, "extracted": {"amount": 42.0}} for b in claim["bills"]]}

    services.create_claim(BODY, db, extract)
    assert db.claims["CLM-0001"]["bills"][0]["extracted"] == {"amount": 42.0}


def test_unreadable_pdf_is_422_before_any_id_or_insert():
    db = FakeDb()
    body = {**BODY, "bills": [{"filename": "a.txt", "raw_text": "ok"}, {"filename": "b.pdf", "pdf_base64": "%%%"}]}
    with pytest.raises(ApiError) as err:
        services.create_claim(body, db, no_extract)
    assert (err.value.status, err.value.detail[0]["loc"]) == (422, "bills/1/pdf_base64")
    assert db.issued == 0 and db.claims == {}  # nothing half-stored


# --------------------------------------------------------------------------- decide_and_store


def test_decide_and_store_saves_with_actor_api_and_input_hash():
    claim = {"claim_id": "CLM-0007", "bills": [], "submitted_on": "2026-11-10"}
    db = FakeDb({"CLM-0007": claim})
    decision = {"claim_id": "CLM-0007", "decision": "REJECT", "rule_id": "R6", "all_rule_hits": ["R6", "R10"],
                "reason": "x", "model_version": "rules-v1+regex"}  # fmt: skip
    seen = []

    def decide(c, d):
        seen.append((c, d))
        return decision

    assert services.decide_and_store("CLM-0007", db, decide) is decision
    assert seen == [(claim, db)]  # the engine gets the stored claim and the db to read from
    expected_hash = hashlib.sha256(json.dumps(claim, sort_keys=True).encode()).hexdigest()
    assert db.saved == [(decision, ["R6", "R10"], expected_hash, "api")]


def test_input_hash_ignores_key_order():
    assert services.input_hash({"a": 1, "b": [2]}) == services.input_hash({"b": [2], "a": 1})
    assert services.input_hash({"a": 1}) != services.input_hash({"a": 2})


def test_unknown_claim_is_404_and_engine_not_called():
    def decide(c, d):
        raise AssertionError("must not be called")

    with pytest.raises(ApiError) as err:
        services.decide_and_store("CLM-0404", FakeDb(), decide)
    assert (err.value.status, err.value.error) == (404, "not_found")


# --------------------------------------------------------------------------- health


@pytest.mark.parametrize(
    "url, uses_db, answers, expected",
    [
        ("", False, None, (200, "ok", "not_configured")),
        ("", True, None, (503, "error", "not_configured")),
        ("pg://x", False, True, (200, "ok", "ok")),
        ("pg://x", False, False, (200, "ok", "down")),
        ("pg://x", True, True, (200, "ok", "ok")),
        ("pg://x", True, False, (503, "error", "down")),
    ],
)
def test_health_rules(url, uses_db, answers, expected):
    pinged = []

    def ping(u):
        pinged.append(u)
        return answers

    status, body = services.health(url, uses_db, "memory", ping)
    assert (status, body["status"], body["db"]) == expected
    assert pinged == ([url] if url else [])  # only pings a configured database


def test_git_sha_from_repo_is_short_sha_or_unknown():
    sha = services.git_sha_from_repo()
    assert sha == "unknown" or (7 <= len(sha) <= 12 and int(sha, 16) >= 0)
