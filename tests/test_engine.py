"""Tests for the decision engine: decide(), baseline_decide(), MODEL_VERSION."""

import copy
import json
from datetime import datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from src.engine import decide as engine
from src.engine import fake_db
from src.engine.bound_db import BoundDB
from src.engine.decide import baseline_decide, decide

ROOT = Path(__file__).resolve().parent.parent
DECISION_SCHEMA = json.loads((ROOT / "contracts" / "decision.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(DECISION_SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)


def schema_errors(decision):
    return [e.message for e in VALIDATOR.iter_errors(decision)]


@pytest.fixture
def loaded_db(mock_claims):
    """Fake db with all 6 mocks inserted in (submitted_on, claim_id) order (CLM-9001 before CLM-9006)."""
    db = BoundDB(fake_db, fake_db.get_connection())
    for c in mock_claims:
        db.insert_claim(c)
    return db


def by_id(db):
    return {cid: db.get_claim(cid) for cid in db.list_claim_ids()}


# --------------------------------------------------------------------------- the 6 mocks

def test_mock_01_is_loaded_before_mock_06(mock_claims):
    ids = [c["claim_id"] for c in mock_claims]
    assert ids.index("CLM-9001") < ids.index("CLM-9006")


def test_all_six_mocks_give_expected_decisions(loaded_db, expected_decisions):
    got = {cid: decide(c, loaded_db) for cid, c in by_id(loaded_db).items()}
    assert set(got) == set(expected_decisions)
    for cid, exp in expected_decisions.items():
        assert (got[cid]["decision"], got[cid]["rule_id"]) == (exp["decision"], exp["rule_id"]), (cid, got[cid]["reason"])


def test_mock_details(loaded_db):
    claims = by_id(loaded_db)
    d2 = decide(claims["CLM-9002"], loaded_db)
    assert d2["reason"] == "Meal total on 2026-11-05 is Rs 950, above the Rs 800/day cap (R6)."
    assert d2["bill_id"] == "BILL-90002"
    d6 = decide(claims["CLM-9006"], loaded_db)
    assert d6["bill_id"] == "BILL-90007" and "BILL-90001" in d6["reason"]
    d1 = decide(claims["CLM-9001"], loaded_db)
    assert d1["bill_id"] is None and d1["all_rule_hits"] == [] and "Rs 567" in d1["reason"]


def test_accepts_a_fake_connection_too(mock_claims, expected_decisions):
    conn = fake_db.get_connection()
    for c in mock_claims:
        fake_db.insert_claim(conn, c)
    d = decide(fake_db.get_claim(conn, "CLM-9006"), conn)
    assert (d["decision"], d["rule_id"]) == ("REJECT", "R5")


def test_no_db_mode_still_sees_within_claim_rules(mock_claims):
    """conn=None: only this claim exists, so the cross-claim duplicate (9006) can't be seen, but 9002's own meals can."""
    claims = {c["claim_id"]: c for c in mock_claims}
    assert decide(claims["CLM-9002"])["rule_id"] == "R6"
    assert decide(claims["CLM-9006"])["decision"] == "APPROVE"


# --------------------------------------------------------------------------- precedence

def test_precedence_missing_employee_beats_meal_cap(loaded_db, mock_claims):
    c = copy.deepcopy(next(m for m in mock_claims if m["claim_id"] == "CLM-9002"))
    c.update(claim_id="CLM-9100", employee_id=None)
    for i, b in enumerate(c["bills"]):
        b["bill_id"] = f"BILL-91{i:03d}"
    stored = loaded_db.insert_claim(c)
    d = decide(stored, loaded_db)
    assert (d["decision"], d["rule_id"]) == ("NEEDS_INFO", "R1")


def test_precedence_missing_bill_field_beats_meal_cap_when_both_fire(mock_claims):
    """Both rules really fire here (unlike a missing employee ID, which stops R6 from running)."""
    c = copy.deepcopy(next(m for m in mock_claims if m["claim_id"] == "CLM-9002"))
    c["bills"][1]["extracted"]["vendor"] = None          # R2 (missing data); meals still 950 -> R6
    d = decide(c)
    assert (d["decision"], d["rule_id"]) == ("NEEDS_INFO", "R2")
    assert d["all_rule_hits"] == ["R2", "R6"]


@pytest.mark.parametrize("change, expected", [
    ({"has_alcohol": True}, "R7"),                      # violation (R7) beats the cap (R6): same group, R7 listed first
    ({"amount_ambiguous": True}, "R13"),                # unclear total beats the cap
])
def test_precedence_within_and_across_groups(mock_claims, change, expected):
    c = copy.deepcopy(next(m for m in mock_claims if m["claim_id"] == "CLM-9002"))
    c["bills"][1]["extracted"].update(change)
    d = decide(c)
    assert d["rule_id"] == expected and "R6" in d["all_rule_hits"]


def test_precedence_violation_beats_missing_document(mock_claims):
    hotel = copy.deepcopy(next(m for m in mock_claims if m["claim_id"] == "CLM-9004"))  # R10
    hotel["submitted_on"] = "2026-12-31"                                                # R4: 49 days
    d = decide(hotel)
    assert (d["rule_id"], d["all_rule_hits"]) == ("R4", ["R4", "R10"])


def test_all_rule_hits_lists_every_hit_in_precedence_order(mock_claims):
    c = copy.deepcopy(next(m for m in mock_claims if m["claim_id"] == "CLM-9002"))
    c["employee_id"] = None                              # R1
    c["bills"][0]["extracted"]["has_alcohol"] = True     # R7
    c["submitted_on"] = "2026-12-31"                     # R4 (56 days)
    d = decide(c)
    assert d["rule_id"] == "R1"
    assert d["all_rule_hits"] == ["R1", "R4", "R7"]      # R6 can't run without an employee ID


# --------------------------------------------------------------------------- schema + read-only

def test_every_output_validates_against_decision_schema(loaded_db):
    for c in by_id(loaded_db).values():
        for d in (decide(c, loaded_db), baseline_decide(c)):
            assert schema_errors(d) == [], d
            assert "\n" not in d["reason"] and len(d["reason"]) <= 200
            assert datetime.fromisoformat(d["decided_at"]).tzinfo is not None


def test_approve_always_cites_r0(loaded_db):
    approvals = [d for c in by_id(loaded_db).values() if (d := decide(c, loaded_db))["decision"] == "APPROVE"]
    assert approvals and all(d["rule_id"] == "R0" for d in approvals)


class SpyDB(BoundDB):
    """A BoundDB that records every function the engine asks for."""

    def __init__(self, *a):
        super().__init__(*a)
        self.asked = []

    def __getattr__(self, name):
        self.__dict__.setdefault("asked", []).append(name)
        return super().__getattr__(name)


def test_decide_never_writes(mock_claims):
    spy = SpyDB(fake_db, fake_db.get_connection())
    for c in mock_claims:
        spy.insert_claim(c)
    spy.asked.clear()
    before = copy.deepcopy(spy.conn)
    for cid in fake_db.list_claim_ids(spy.conn):
        decide(fake_db.get_claim(spy.conn, cid), spy)
    assert set(spy.asked) <= engine.READ_FUNCTIONS
    assert spy.conn == before   # database unchanged


def test_rules_cannot_call_write_functions(loaded_db):
    ro = engine.ReadOnlyDB(loaded_db)
    for name in ("insert_claim", "save_decision", "new_ids"):
        with pytest.raises(PermissionError):
            getattr(ro, name)


def test_decide_does_not_mutate_the_input(loaded_db):
    c = by_id(loaded_db)["CLM-9002"]
    before = copy.deepcopy(c)
    decide(c, loaded_db)
    assert c == before


# --------------------------------------------------------------------------- baseline

def test_baseline_uses_regex_and_skips_sql_rules(mock_claims):
    """Baseline: regex extraction from raw_text, no R5/R6. Blank 'extracted' blocks don't matter."""
    claims = {c["claim_id"]: copy.deepcopy(c) for c in mock_claims}
    for c in claims.values():
        for b in c["bills"]:
            b["extracted"] = {k: None for k in b["extracted"]}
    got = {cid: baseline_decide(c) for cid, c in claims.items()}
    assert {cid: d["rule_id"] for cid, d in got.items()} == {
        "CLM-9001": "R0",
        "CLM-9002": "R0",   # meal cap needs SQL: missed by the baseline
        "CLM-9003": "R8",
        "CLM-9004": "R10",
        "CLM-9005": "R1",
        "CLM-9006": "R0",   # duplicate needs SQL: missed by the baseline
    }
    assert all(d["model_version"] == "baseline-regex-v2" for d in got.values())
    assert not {"R5", "R6"} & {r for d in got.values() for r in d["all_rule_hits"]}


# --------------------------------------------------------------------------- model version

@pytest.mark.parametrize("env, expected", [
    ({"LLM_PROVIDER": "none"}, "rules-v2+regex"),
    ({"LLM_PROVIDER": "gemini", "LLM_MODEL": "gemini-flash-latest"}, "rules-v2+gemini-flash-latest"),
    ({"LLM_PROVIDER": "gemini", "LLM_MODEL": ""}, "rules-v2+gemini-2.5-flash"),
    ({"LLM_PROVIDER": "openai"}, "rules-v2+regex"),
])
def test_model_version(monkeypatch, env, expected):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert engine._model_version() == expected


def test_model_version_constant_is_set():
    assert engine.MODEL_VERSION.startswith("rules-v2+")
