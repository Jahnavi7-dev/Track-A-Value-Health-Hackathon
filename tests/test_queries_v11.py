"""v1.1 columns in src/db/queries.py without a database: a fake cursor records SQL and parameters.

- insert_claim writes claims.manager_note and bills.currency (null/blank -> 'INR', upper-cased) in all
  three bills INSERTs (normal, duplicate of history, duplicate caught by the unique index), and every
  INSERT has as many placeholders as parameters.
- get_claim returns the contracts/claim.schema.json shape with manager_note and currency.
"""

import datetime
import decimal
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator
from psycopg import errors

from src.db import queries

ROOT = Path(__file__).resolve().parent.parent
CLAIM_SCHEMA = json.loads((ROOT / "contracts" / "claim.schema.json").read_text(encoding="utf-8"))


class UniqueViolationOnDupIndex(errors.UniqueViolation):
    """What Postgres raises when the partial unique index ux_bills_dup rejects an insert."""

    diag = SimpleNamespace(constraint_name="ux_bills_dup")


class FakeCursor:
    def __init__(self, db):
        self.db = db
        self.last = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        sql = " ".join(sql.split())
        self.db.calls.append((sql, params))
        self.last = sql
        if sql.startswith("INSERT INTO bills") and self.db.raise_on_bill_insert:
            self.db.raise_on_bill_insert = False
            raise UniqueViolationOnDupIndex()

    def fetchone(self):
        if "FROM claims_history" in self.last:
            return self.db.history_match
        if "FROM claims" in self.last:
            return self.db.claim_row
        if "FROM bills" in self.last and "bill_id <>" in self.last:
            return None  # find_duplicate_bill's lookup: no earlier bill matches
        if "FROM bills" in self.last:
            return self.db.original_bill  # insert_claim's recovery after the unique index fired
        return None

    def fetchall(self):
        return self.db.bill_rows if "FROM bills" in self.last else []


class FakeConn:
    def __init__(self, history_match=None, original_bill=None, raise_on_bill_insert=False):
        self.calls = []
        self.history_match = history_match
        self.original_bill = original_bill
        self.raise_on_bill_insert = raise_on_bill_insert
        self.claim_row = None
        self.bill_rows = []

    def cursor(self, row_factory=None):
        return FakeCursor(self)

    def inserts(self, table):
        return [(sql, params) for sql, params in self.calls if sql.startswith(f"INSERT INTO {table}")]


def claim(currency=None, manager_note="Client workshop on Sunday"):
    return {
        "claim_id": "CLM-0101",
        "employee_id": "EMP-0001",
        "grade": "G1",
        "trip_purpose": "Client visit",
        "travel_start": "2026-11-07",
        "travel_end": "2026-11-09",
        "submitted_on": "2026-11-12",
        "prior_approval_id": None,
        "manager_note": manager_note,
        "bills": [
            {
                "bill_id": "BILL-01001",
                "source_file": "data/bills/BILL-01001.txt",
                "raw_text": "Cafe\nTotal $12.50",
                "extracted": {
                    "vendor": "Cafe",
                    "bill_number": "C-1",
                    "bill_date": "2026-11-08",
                    "bill_time": "13:00",
                    "amount": 12.5,
                    "amount_ambiguous": False,
                    "category": "meal",
                    "gst_number": None,
                    "nights": None,
                    "train_class": None,
                    "cab_route_tag": None,
                    "has_alcohol": False,
                    "currency": currency,
                },
            }
        ],
    }


def columns_and_values(sql):
    cols = [c.strip() for c in re.search(r"INSERT INTO \w+ \((.*?)\) VALUES", sql).group(1).split(",")]
    vals = [v.strip() for v in re.search(r"VALUES \((.*)\)", sql).group(1).split(",")]
    return cols, vals


def bound(sql, params):
    """{column: bound value} for an INSERT, checking placeholders and parameters line up."""
    cols, vals = columns_and_values(sql)
    assert len(cols) == len(vals), sql
    assert vals.count("%s") == len(params), (vals.count("%s"), len(params), sql)
    it = iter(params)
    return {c: (next(it) if v == "%s" else v) for c, v in zip(cols, vals, strict=True)}


# --------------------------------------------------------------------------- insert_claim


def test_claims_insert_writes_manager_note():
    conn = FakeConn()
    queries.insert_claim(conn, claim())
    ((sql, params),) = conn.inserts("claims")
    assert bound(sql, params)["manager_note"] == "Client workshop on Sunday"


@pytest.mark.parametrize(
    "currency, stored",
    [(None, "INR"), ("", "INR"), ("  ", "INR"), ("INR", "INR"), ("USD", "USD"), ("eur", "EUR")],
)
def test_normal_bill_insert_writes_currency(currency, stored):
    conn = FakeConn()
    queries.insert_claim(conn, claim(currency=currency))
    ((sql, params),) = conn.inserts("bills")
    row = bound(sql, params)
    assert row["currency"] == stored
    assert row["is_duplicate"] == "FALSE" and row["duplicate_of"] == "NULL"
    assert row["amount_ambiguous"] is False and row["raw_extracted"].obj["currency"] == currency


def test_duplicate_of_history_insert_writes_currency():
    conn = FakeConn(history_match=(7,))
    queries.insert_claim(conn, claim(currency="USD"))
    ((sql, params),) = conn.inserts("bills")
    row = bound(sql, params)
    assert (row["currency"], row["is_duplicate"], row["duplicate_of"]) == ("USD", "TRUE", "HIST-7")


def test_duplicate_caught_by_unique_index_insert_writes_currency():
    conn = FakeConn(original_bill=("BILL-00042",), raise_on_bill_insert=True)
    queries.insert_claim(conn, claim(currency=None))
    first, retry = conn.inserts("bills")
    assert bound(*first)["is_duplicate"] == "FALSE"  # the attempt the index rejected
    row = bound(*retry)
    assert (row["currency"], row["is_duplicate"], row["duplicate_of"]) == ("INR", "TRUE", "BILL-00042")


# --------------------------------------------------------------------------- get_claim


def test_get_claim_returns_the_contract_shape_with_v11_fields():
    conn = FakeConn()
    conn.claim_row = {
        "claim_id": "CLM-0101",
        "employee_id": "EMP-0001",
        "grade": "G1",
        "trip_purpose": "Client visit",
        "travel_start": datetime.date(2026, 11, 7),
        "travel_end": datetime.date(2026, 11, 9),
        "submitted_on": datetime.date(2026, 11, 12),
        "prior_approval_id": None,
        "manager_note": "Client workshop on Sunday",
    }
    conn.bill_rows = [
        {
            "bill_id": "BILL-01001",
            "claim_id": "CLM-0101",
            "source_file": "data/bills/BILL-01001.txt",
            "raw_text": "Cafe\nTotal $12.50",
            "vendor": "Cafe",
            "bill_number": "C-1",
            "bill_date": datetime.date(2026, 11, 8),
            "bill_time": datetime.time(13, 0),
            "amount": decimal.Decimal("12.50"),
            "category": "meal",
            "gst_number": None,
            "nights": None,
            "train_class": None,
            "cab_route_tag": None,
            "has_alcohol": False,
            "amount_ambiguous": None,
            "currency": "USD",
            "is_duplicate": False,
            "duplicate_of": None,
            "raw_extracted": {},
        }
    ]
    got = queries.get_claim(conn, "CLM-0101")
    validator = Draft202012Validator(CLAIM_SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
    assert [e.message for e in validator.iter_errors(got)] == []
    assert got["manager_note"] == "Client workshop on Sunday"
    ex = got["bills"][0]["extracted"]
    assert (ex["currency"], ex["bill_date"], ex["bill_time"], ex["amount"], ex["amount_ambiguous"]) == (
        "USD",
        "2026-11-08",
        "13:00",
        12.5,
        False,
    )
    assert got["bills"][0]["is_duplicate"] is False and "raw_extracted" not in got["bills"][0]


def test_get_claim_unknown_is_none():
    assert queries.get_claim(FakeConn(), "CLM-9999") is None
