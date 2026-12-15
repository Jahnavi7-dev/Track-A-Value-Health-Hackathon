"""A real PDF bill end to end: pdf_to_text() and POST /claims with pdf_base64.

tests/fixtures/sample_bill.pdf is committed (generated once by tests/fixtures/make_sample_pdf.py).
"""

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api import main, storage
from src.extract.pdf_text import pdf_to_text

PDF = Path(__file__).parent / "fixtures" / "sample_bill.pdf"
EXPECTED_TEXT = "\n".join(
    [
        "Saravana Bhavan",
        "Bill No: SB-5120",
        "Date: 03/11/2026 20:15",
        "Meals x2 450.00",
        "GST 5% 22.50",
        "TOTAL 472.50",
        "GSTIN 29ABCDE1234F1Z5",
    ]
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    storage.reset()
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c
    storage.reset()


def test_fixture_is_a_small_committed_pdf():
    data = PDF.read_bytes()
    assert data.startswith(b"%PDF") and len(data) < 10_000


def test_pdf_to_text_reads_the_sample_bill():
    assert pdf_to_text(PDF.read_bytes()) == EXPECTED_TEXT


def test_post_claims_accepts_a_pdf_bill_and_it_is_decided(client):
    body = {
        "employee_id": "EMP-0207",
        "grade": "G1",
        "trip_purpose": "Client visit, Bengaluru",
        "travel_start": "2026-11-02",
        "travel_end": "2026-11-04",
        "submitted_on": "2026-11-10",
        "prior_approval_id": None,
        "bills": [{"filename": "sample_bill.pdf", "pdf_base64": base64.b64encode(PDF.read_bytes()).decode()}],
    }
    r = client.post("/claims", json=body)
    assert r.status_code == 201, r.json()
    claim_id = r.json()["claim_id"]

    bill = client.get(f"/claims/{claim_id}").json()["claim"]["bills"][0]
    assert bill["source_file"] == "sample_bill.pdf"
    assert bill["raw_text"] == EXPECTED_TEXT  # text from the PDF is what's stored
    ex = bill["extracted"]  # LLM_PROVIDER=none in tests: regex
    assert (
        ex["vendor"],
        ex["bill_number"],
        ex["bill_date"],
        ex["bill_time"],
        ex["amount"],
        ex["category"],
        ex["gst_number"],
    ) == ("Saravana Bhavan", "SB-5120", "2026-11-03", "20:15", 472.5, "meal", "29ABCDE1234F1Z5")

    d = client.post(f"/claims/{claim_id}/decide").json()
    assert (d["decision"], d["rule_id"]) == ("APPROVE", "R0") and "Rs 472.50" in d["reason"]
