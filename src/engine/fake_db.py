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
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone

_lock = threading.Lock()  # module-level (not on the connection, so connections stay deep-copyable)
ACTORS = ("api", "batch")  # audit_log.actor CHECK constraint


@dataclass
class FakeConnection:
    """The 'database': stored claims (claim.schema.json) and claims_history rows."""

    claims: list[dict] = field(default_factory=list)
    history: list[dict] = field(
        default_factory=list
    )  # history_id, employee_id, claim_date, vendor, bill_number, amount, category
    decisions: list[dict] = field(default_factory=list)  # decisions rows (decision_id + decision.schema.json)
    audit_log: list[dict] = field(
        default_factory=list
    )  # audit_id, decision_id, claim_id, rule_hits, input_hash, actor, created_at
    next_claim_no: int = 1
    next_bill_no: int = 1


def get_connection(history: list[dict] | None = None) -> FakeConnection:
    return FakeConnection(history=list(history or []))


# --------------------------------------------------------------------------- helpers


def _key(vendor, bill_number, bill_date, amount):
    """The duplicate key, or None if any part is NULL (the index never matches NULLs)."""
    if vendor is None or bill_number is None or bill_date is None or amount is None:
        return None
    return (vendor, bill_number, str(bill_date), round(float(amount), 2))


def _bill_key(extracted: dict):
    return _key(
        extracted.get("vendor"), extracted.get("bill_number"), extracted.get("bill_date"), extracted.get("amount")
    )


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
                return {
                    "source": "bills",
                    "id": bill["bill_id"],
                    "claim_id": claim["claim_id"],
                    **(bill.get("extracted") or {}),
                }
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


def find_duplicate_bill(
    conn: FakeConnection,
    vendor: str,
    bill_number: str,
    bill_date: str,
    amount: float,
    exclude_bill_id: str | None = None,
) -> dict | None:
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
                if (
                    not bill.get("is_duplicate")
                    and ex.get("category") == "meal"
                    and str(ex.get("bill_date")) == str(day)
                    and ex.get("amount") is not None
                ):
                    total += float(ex["amount"])
    for row in conn.history:
        if (
            row.get("employee_id") == employee_id
            and row.get("category") == "meal"
            and str(row.get("claim_date")) == str(day)
            and row.get("amount") is not None
        ):
            total += float(row["amount"])
    return total


def get_claim(conn: FakeConnection, claim_id: str) -> dict | None:
    claim = next((c for c in conn.claims if c["claim_id"] == claim_id), None)
    return copy.deepcopy(claim) if claim else None


def list_claim_ids(conn: FakeConnection) -> list[str]:
    return [c["claim_id"] for c in sorted(conn.claims, key=_order)]


# ID space (contracts/claim.schema.json): CLM-NNNN and BILL-NNNNN.
MAX_CLAIM_NO = 9000  # CLM-9001..CLM-9999 are reserved for the contract mocks (interfaces.md §3)
MAX_BILL_NO = 99999


class IdSpaceExhausted(RuntimeError):
    """No valid ID is left; the message says which kind and why."""


def _next_free(start: int, used: set[str], fmt: str, maximum: int, kind: str) -> int:
    n = start
    while n <= maximum and fmt.format(n) in used:
        n += 1
    if n > maximum:
        raise IdSpaceExhausted(
            f"no free {kind} ID: {fmt.format(maximum)} is the last one the contract allows"
            + (" (CLM-9001..CLM-9999 are reserved for the mock claims)" if kind == "claim" else "")
        )
    return n


def new_ids(conn: FakeConnection, n_bills: int) -> tuple[str, list[str]]:
    """Next free claim_id and n bill_ids (Postgres: sequences). Skips IDs already stored.

    Never returns CLM-9001..CLM-9999 (reserved for the mocks) and never goes past CLM-9000 or
    BILL-99999 (the four- and five-digit patterns): raises IdSpaceExhausted instead. Nothing is
    consumed when it raises.
    """
    with _lock:
        used_claims = {c["claim_id"] for c in conn.claims}
        used_bills = {b.get("bill_id") for c in conn.claims for b in c.get("bills") or []}
        claim_no = _next_free(conn.next_claim_no, used_claims, "CLM-{:04d}", MAX_CLAIM_NO, "claim")
        bill_nos, n = [], conn.next_bill_no
        for _ in range(n_bills):
            n = _next_free(n, used_bills, "BILL-{:05d}", MAX_BILL_NO, "bill")
            bill_nos.append(n)
            n += 1
        conn.next_claim_no = claim_no + 1  # only now: a failed call leaves the counters as they were
        conn.next_bill_no = n
        return f"CLM-{claim_no:04d}", [f"BILL-{b:05d}" for b in bill_nos]


def save_decision(conn: FakeConnection, decision: dict, rule_hits: list[str], input_hash: str, actor: str) -> int:
    """decisions row + audit_log row together (Postgres: one transaction). Returns decision_id."""
    if actor not in ACTORS:
        raise ValueError(f"actor must be one of {ACTORS}, got {actor!r}")
    if not any(c["claim_id"] == decision.get("claim_id") for c in conn.claims):
        raise ValueError(f"unknown claim_id {decision.get('claim_id')!r}")  # FK decisions.claim_id -> claims
    with _lock:
        decision_id = len(conn.decisions) + 1
        conn.decisions.append({"decision_id": decision_id, **copy.deepcopy(decision)})
        conn.audit_log.append(
            {
                "audit_id": len(conn.audit_log) + 1,
                "decision_id": decision_id,
                "claim_id": decision["claim_id"],
                "rule_hits": list(rule_hits),
                "input_hash": input_hash,
                "actor": actor,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
        )
        return decision_id


def latest_decision(conn: FakeConnection, claim_id: str) -> dict | None:
    rows = [d for d in conn.decisions if d.get("claim_id") == claim_id]
    if not rows:
        return None
    row = copy.deepcopy(rows[-1])
    row.pop("decision_id", None)  # decision.schema.json shape
    return row


def claims_by_employee(conn: FakeConnection, employee_id: str, start: str, end: str) -> list[dict]:
    """Current claims with a bill dated in [start, end], plus claims_history rows in that range."""
    out = []
    for claim in sorted(conn.claims, key=_order):
        if claim.get("employee_id") != employee_id:
            continue
        dates = [
            str((b.get("extracted") or {}).get("bill_date"))
            for b in claim.get("bills") or []
            if (b.get("extracted") or {}).get("bill_date")
        ]
        in_range = [d for d in dates if start <= d <= end]
        if in_range:
            out.append(
                {
                    "source": "claim",
                    "claim_id": claim["claim_id"],
                    "submitted_on": claim.get("submitted_on"),
                    "bill_dates": sorted(in_range),
                    "amount": sum(
                        float((b.get("extracted") or {}).get("amount") or 0) for b in claim.get("bills") or []
                    ),
                }
            )
    for row in conn.history:
        if row.get("employee_id") == employee_id and start <= str(row.get("claim_date")) <= end:
            out.append({"source": "history", **row})
    return out
