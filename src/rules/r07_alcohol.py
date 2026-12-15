"""R7. No alcohol. has_alcohol = null is treated as false."""

from src.rules._common import bills, hit

RULE_ID = "R7"


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        if ex.get("has_alcohol") is True:
            return hit(RULE_ID, "REJECT", f"Bill {bill.get('bill_id')} includes alcohol ({RULE_ID}).", bill.get("bill_id"))
    return None
