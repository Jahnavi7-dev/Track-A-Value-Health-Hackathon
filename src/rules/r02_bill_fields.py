"""R2. Readable bills: vendor, bill date and total amount; cab bills also the ride start time."""

from src.rules._common import bills, blank, hit

RULE_ID = "R2"
REQUIRED_FIELDS = ("vendor", "bill_date", "amount")
REQUIRED_FOR_CAB = ("bill_time",)


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        required = REQUIRED_FIELDS + (REQUIRED_FOR_CAB if ex.get("category") == "cab" else ())
        # Several conflicting totals is an unclear total (R13), not an unreadable one.
        if ex.get("amount_ambiguous") is True:
            required = tuple(f for f in required if f != "amount")
        missing = [f for f in required if blank(ex.get(f))]
        if missing:
            return hit(RULE_ID, "NEEDS_INFO",
                       f"Bill {bill.get('bill_id')} is missing {', '.join(missing)} ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
