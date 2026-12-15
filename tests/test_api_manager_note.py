"""POST /claims keeps manager_note (v1.1, R14): a weekend claim with a note is approved, without one it's NEEDS_INFO."""

import pytest
from fastapi.testclient import TestClient

from src.api import main, storage

SUNDAY_MEAL = "Annapoorna\nBill No: A-2201\nDate: 08/11/2026 13:05\nTOTAL 420.00"  # 2026-11-08 is a Sunday


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    storage.reset()
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    main.app.dependency_overrides.clear()
    storage.reset()


def body(**form):
    return {
        "employee_id": "EMP-0311",
        "grade": "G1",
        "trip_purpose": "Weekend client workshop, Chennai",
        "travel_start": "2026-11-07",
        "travel_end": "2026-11-09",
        "submitted_on": "2026-11-12",
        "prior_approval_id": None,
        "bills": [{"filename": "sunday_lunch.txt", "raw_text": SUNDAY_MEAL}],
        **form,
    }


def test_manager_note_is_stored_and_satisfies_r14(client):
    claim_id = client.post("/claims", json=body(manager_note="Client workshop ran on Sunday")).json()["claim_id"]
    stored = client.get(f"/claims/{claim_id}").json()["claim"]
    assert stored["manager_note"] == "Client workshop ran on Sunday"
    d = client.post(f"/claims/{claim_id}/decide").json()
    assert (d["decision"], d["rule_id"]) == ("APPROVE", "R0")


@pytest.mark.parametrize("form", [{}, {"manager_note": None}, {"manager_note": "   "}])
def test_weekend_claim_without_a_note_is_needs_info_r14(client, form):
    claim_id = client.post("/claims", json=body(**form)).json()["claim_id"]
    d = client.post(f"/claims/{claim_id}/decide").json()
    assert (d["decision"], d["rule_id"]) == ("NEEDS_INFO", "R14")
    assert "Sunday 2026-11-08" in d["reason"]
