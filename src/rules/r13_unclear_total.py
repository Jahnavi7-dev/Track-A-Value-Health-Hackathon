"""R13. Unclear total: more than one possible total and the payable amount can't be determined -> NEEDS_INFO."""

from src.rules._common import bills, hit

RULE_ID = "R13"


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        if ex.get("amount_ambiguous") is True:
            return hit(RULE_ID, "NEEDS_INFO",
                       f"Bill {bill.get('bill_id')} shows more than one possible total, so the payable amount "
                       f"is unclear ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
