"""The API on a real PostgreSQL: claims, decisions and audit rows stored through src/db/queries.py.

Runs when DATABASE_URL reaches a server (CI has a postgres service); skipped otherwise. Each test session
works in its own new schema (db/schema.sql + migrations applied there) and drops it afterwards, so no
existing data is read or changed.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from src.api import main, storage
from src.config import get_settings

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "contracts" / "samples"
psycopg = pytest.importorskip("psycopg")


def _server_url() -> str | None:
    url = get_settings().database_url
    if not url:
        return None
    try:
        with psycopg.connect(url, connect_timeout=3):
            return url
    except psycopg.Error:
        return None


@pytest.fixture(scope="module")
def schema_url():
    """DATABASE_URL pointing at a new schema with our tables; dropped after the module."""
    url = _server_url()
    if url is None:
        pytest.skip("no PostgreSQL at DATABASE_URL")
    schema = f"it_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')  # generated name, not user input
        conn.execute(f'SET search_path TO "{schema}"')
        for path in [ROOT / "db" / "schema.sql", *sorted((ROOT / "db" / "migrations").glob("*.sql"))]:
            conn.execute(path.read_text(encoding="utf-8"))
    sep = "&" if "?" in url else "?"
    yield f"{url}{sep}options={quote(f'-csearch_path={schema}')}"
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA "{schema}" CASCADE')


@pytest.fixture
def client(schema_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", schema_url)
    monkeypatch.setattr(storage, "BACKEND", None)  # let the API choose, as in production
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    main.app.dependency_overrides.clear()


def _rows(schema_url: str, sql: str, params=()) -> list[tuple]:
    with psycopg.connect(schema_url) as conn:
        return conn.execute(sql, params).fetchall()


def test_the_api_chooses_postgres_and_health_says_so(client):
    body = client.get("/health").json()
    assert body == {"status": "ok", "db": "ok", "storage": "postgres"}


def test_submit_decide_read_back_stores_decision_and_audit_together(client, schema_url):
    submission = json.loads((SAMPLES / "submission_example.json").read_text(encoding="utf-8"))
    created = client.post("/claims", json=submission)
    assert created.status_code == 201, created.text
    claim_id, bill_ids = created.json()["claim_id"], created.json()["bill_ids"]

    stored = _rows(schema_url, "SELECT bill_id FROM bills WHERE claim_id = %s ORDER BY bill_id", (claim_id,))
    assert [r[0] for r in stored] == bill_ids

    decision = client.post(f"/claims/{claim_id}/decide").json()
    audit = _rows(
        schema_url,
        "SELECT d.decision, d.rule_id, a.actor, a.input_hash FROM decisions d "
        "JOIN audit_log a USING (decision_id) WHERE d.claim_id = %s",
        (claim_id,),
    )
    assert audit == [(decision["decision"], decision["rule_id"], "api", audit[0][3])]
    assert len(audit[0][3]) == 64  # sha256 of the claim

    got = client.get(f"/claims/{claim_id}").json()
    assert got["claim"]["claim_id"] == claim_id
    assert {k: got["decision"][k] for k in ("decision", "rule_id", "reason")} == {
        k: decision[k] for k in ("decision", "rule_id", "reason")
    }
    assert got["decision"]["all_rule_hits"] == decision["all_rule_hits"]


def test_ids_continue_after_loaded_rows_and_skip_the_mock_range(client, schema_url):
    """Rows loaded by scripts/load.py (not through new_ids) are never handed out again; CLM-9001..9999 are ignored."""
    with psycopg.connect(schema_url, autocommit=True) as conn:
        for claim_id in ("CLM-0500", "CLM-9005"):  # a loaded claim, and one in the reserved mock range
            conn.execute(
                "INSERT INTO claims (claim_id, employee_id, grade, trip_purpose, travel_start, travel_end,"
                " submitted_on) VALUES (%s, 'EMP-0001', 'G1', 'x', '2026-11-01', '2026-11-02', '2026-11-03')",
                (claim_id,),
            )
        conn.execute(
            "INSERT INTO bills (bill_id, claim_id, source_file, raw_text) VALUES ('BILL-00500', 'CLM-0500', 'x.txt', 'x')"
        )
    submission = json.loads((SAMPLES / "submission_example.json").read_text(encoding="utf-8"))
    created = client.post("/claims", json=submission).json()
    assert created["claim_id"] == "CLM-0501"
    assert all(int(b[5:]) > 500 for b in created["bill_ids"])


def test_the_same_bill_twice_is_stored_as_a_duplicate_and_rejected(client, schema_url):
    submission = json.loads((SAMPLES / "submission_example.json").read_text(encoding="utf-8"))
    client.post("/claims", json=submission)
    second = client.post("/claims", json=submission).json()
    dup = _rows(schema_url, "SELECT is_duplicate, duplicate_of FROM bills WHERE bill_id = %s", (second["bill_ids"][0],))
    assert dup[0][0] is True and dup[0][1].startswith("BILL-")
    decision = client.post(f"/claims/{second['claim_id']}/decide").json()
    assert (decision["decision"], decision["rule_id"]) == ("REJECT", "R5")


def test_employee_claims_come_from_the_database(client):
    submission = json.loads((SAMPLES / "submission_example.json").read_text(encoding="utf-8"))
    claim_id = client.post("/claims", json=submission).json()["claim_id"]
    day = submission["submitted_on"]
    rows = client.get(f"/employees/{submission['employee_id']}/claims", params={"start": day, "end": day}).json()
    assert claim_id in {r["claim_id"] for r in rows if r["source"] == "claim"}


def test_employee_claims_include_history_rows(client, schema_url):
    with psycopg.connect(schema_url, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO claims_history (employee_id, claim_date, vendor, bill_number, amount, category)"
            " VALUES ('EMP-0777', '2025-03-04', 'Vendor-001', 'HIST-1', 250.50, 'meal')"
        )
    rows = client.get("/employees/EMP-0777/claims", params={"start": "2025-03-01", "end": "2025-03-31"}).json()
    assert rows == [
        {
            "source": "history",
            "history_id": rows[0]["history_id"],
            "employee_id": "EMP-0777",
            "claim_date": "2025-03-04",
            "vendor": "Vendor-001",
            "bill_number": "HIST-1",
            "amount": 250.5,
            "category": "meal",
        }
    ]
