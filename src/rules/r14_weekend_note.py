"""R14. Weekend manager note (v1.1): a bill dated Saturday or Sunday needs a manager_note on the claim form.

Weekend = the weekday of bill_date. On hotel bills bill_date is the check-out date, so a stay checking
out on a weekday doesn't fire even if it spans a weekend (known limitation, docs/limitations.md).
A bill with no date fires R2 instead.
"""

from src.rules._common import bills, blank, hit, to_date
from src.rules.thresholds import WEEKEND_DAYS

RULE_ID = "R14"


def check(claim: dict, db) -> dict | None:
    if not blank(claim.get("manager_note")):
        return None
    for bill, ex in bills(claim):
        d = to_date(ex.get("bill_date"))
        if d is not None and d.weekday() in WEEKEND_DAYS:
            return hit(
                RULE_ID,
                "NEEDS_INFO",
                f"Bill {bill.get('bill_id')} is dated {d.strftime('%A')} {d} and the claim has no manager note "
                f"explaining the weekend expense ({RULE_ID}).",
                bill.get("bill_id"),
            )
    return None
