"""R10. Hotel above Rs 4,000 per night needs a prior approval ID on the claim form, else NEEDS_INFO.

Per night = amount / nights. If the bill shows no number of nights, the whole amount counts as one night.
"""

from src.rules._common import bills, has_approval, hit, rs, to_amount
from src.rules.thresholds import HOTEL_RATE_PER_NIGHT_NEEDS_APPROVAL

RULE_ID = "R10"


def check(claim: dict, db) -> dict | None:
    if has_approval(claim):
        return None
    for bill, ex in bills(claim):
        amount = to_amount(ex.get("amount"))
        if ex.get("category") != "hotel" or amount is None:
            continue
        nights = ex.get("nights") if isinstance(ex.get("nights"), int) and ex.get("nights") >= 1 else None
        per_night = amount / (nights or 1)
        if per_night > HOTEL_RATE_PER_NIGHT_NEEDS_APPROVAL:
            stay = f"{rs(amount)} for {nights} night{'s' if nights != 1 else ''}" if nights else "nights not shown, counted as 1"
            return hit(RULE_ID, "NEEDS_INFO",
                       f"Hotel on bill {bill.get('bill_id')} is {rs(round(per_night, 2))}/night ({stay}), above "
                       f"{rs(HOTEL_RATE_PER_NIGHT_NEEDS_APPROVAL)}/night with no prior approval ID ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
