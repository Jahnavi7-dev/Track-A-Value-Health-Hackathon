"""R9. A single cab ride above Rs 1,500 is rejected."""

from src.rules._common import bills, hit, rs, to_amount
from src.rules.thresholds import CAB_RIDE_CAP

RULE_ID = "R9"


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        amount = to_amount(ex.get("amount"))
        if ex.get("category") == "cab" and amount is not None and amount > CAB_RIDE_CAP:
            return hit(RULE_ID, "REJECT",
                       f"Cab fare on bill {bill.get('bill_id')} is {rs(amount)}, above the {rs(CAB_RIDE_CAP)} per-ride cap ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
