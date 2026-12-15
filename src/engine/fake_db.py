"""In-memory stand-in for Member 1's src/db/queries.py, for use before PR #1 is merged.

Same function names and signatures as contracts/interfaces.md §3 (conn first), so the engine
swaps to the real module by changing only which module it wraps in BoundDB. It mirrors the
SQL semantics on purpose:
- duplicates: the partial unique index (vendor, bill_number, bill_date, amount) WHERE
  is_duplicate = false AND vendor/bill_number not null. NULL never equals NULL, so a bill
  missing any of the four is never a duplicate. History is checked first, as in insert_claim.
- meal total: this claim + the employee's EARLIER claims by (submitted_on, claim_id) +
  claims_history meals, excluding duplicates; NULL amounts are ignored (as SUM does). If the
  claim isn't stored, only history counts (the SQL join to the current claim finds no row).

Python loops are fine HERE: this is the fake database. Rules never loop over claims.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field


@dataclass
class FakeConnection:
    """The 'database': stored claims (claim.schema.json) and claims_history rows."""

    claims: list[dict] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)  # history_id, employee_id, claim_date, vendor, bill_number, amount, category


def get_connection(history: list[dict] | None = None) -> FakeConnection:
    return FakeConnection(history=list(history or []))


# --------------------------------------------------------------------------- helpers

def _key(vendor, bill_number, bill_date, amount):
    """The duplicate key, or None if any part is NULL (the index never matches NULLs)."""
    if vendor is None or bill_number is None or bill_date is None or amount is None:
        return None
    return (vendor, bill_number, str(bill_date), round(float(amount), 2))


def _bill_key(extracted: dict):
    return _key(extracted.get("vendor"), extracted.get("bill_number"), extracted.get("bill_date"), extracted.get("amount"))


def _order(claim: dict) -> tuple:
    return (claim.get("submitted_on") or "", claim["claim_id"])


def _find(conn: FakeConnection, key, exclude_bill_id: str | None = None) -> dict | None:
    if key is None:
        return None
    for row in conn.history:
        if _key(row.get("vendor"), row.get("bill_number"), row.get("claim_date"), row.get("amount")) == key:
            return {"source": "history", "id": f"HIST-{row['history_id']}", **row}
    for claim in conn.claims:
        for bill in claim.get("bills") or []:
            if bill.get("is_duplicate") or bill.get("bill_id") == exclude_bill_id:
                continue
            if _bill_key(bill.get("extracted") or {}) == key:
                return {"source": "bills", "id": bill["bill_id"], "claim_id": claim["claim_id"],
                        **(bill.get("extracted") or {})}
    return None


# --------------------------------------------------------------------------- contract functions

def insert_claim(conn: FakeConnection, claim: dict) -> dict:
    """Store a copy of the claim; flag duplicates (history first, then earlier bills, incl. this claim)."""
    stored = copy.deepcopy(claim)
    stored["bills"] = []
    conn.claims.append(stored)  # appended first so a 2nd copy inside this claim finds the 1st
    for bill in copy.deepcopy(claim.get("bills") or []):
        original = _find(conn, _bill_key(bill.get("extracted") or {}))
        bill["is_duplicate"] = original is not None
        bill["duplicate_of"] = original["id"] if original else None
        stored["bills"].append(bill)
    return copy.deepcopy(stored)


def find_duplicate_bill(conn: FakeConnection, vendor: str, bill_number: str, bill_date: str, amount: float,
                        exclude_bill_id: str | None = None) -> dict | None:
    """Matching original in claims_history or bills (is_duplicate = false), or None."""
    return _find(conn, _key(vendor, bill_number, bill_date, amount), exclude_bill_id)


def meal_total_for_day(conn: FakeConnection, employee_id: str, day: str, claim_id: str) -> float:
    """This claim + earlier claims of the employee + history meals on that day, no duplicates."""
    current = next((c for c in conn.claims if c["claim_id"] == claim_id), None)
    total = 0.0
    if current is not None:
        for claim in conn.claims:
            if claim.get("employee_id") != employee_id or _order(claim) > _order(current):
                continue
            for bill in claim.get("bills") or []:
                ex = bill.get("extracted") or {}
                if (not bill.get("is_duplicate") and ex.get("category") == "meal"
                        and str(ex.get("bill_date")) == str(day) and ex.get("amount") is not None):
                    total += float(ex["amount"])
    for row in conn.history:
        if (row.get("employee_id") == employee_id and row.get("category") == "meal"
                and str(row.get("claim_date")) == str(day) and row.get("amount") is not None):
            total += float(row["amount"])
    return total


def get_claim(conn: FakeConnection, claim_id: str) -> dict | None:
    claim = next((c for c in conn.claims if c["claim_id"] == claim_id), None)
    return copy.deepcopy(claim) if claim else None


def list_claim_ids(conn: FakeConnection) -> list[str]:
    return [c["claim_id"] for c in sorted(conn.claims, key=_order)]
