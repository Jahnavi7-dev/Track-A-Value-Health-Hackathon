"""R12. Hotel bills above Rs 1,000 must show a valid GST number, else NEEDS_INFO."""

from src.rules._common import bills, blank, hit, rs, to_amount
from src.rules.thresholds import HOTEL_GST_REQUIRED_ABOVE

RULE_ID = "R12"


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        amount = to_amount(ex.get("amount"))
        if ex.get("category") == "hotel" and amount is not None and amount > HOTEL_GST_REQUIRED_ABOVE and blank(ex.get("gst_number")):
            return hit(RULE_ID, "NEEDS_INFO",
                       f"Hotel bill {bill.get('bill_id')} is {rs(amount)}, above {rs(HOTEL_GST_REQUIRED_ABOVE)}, "
                       f"but shows no GST number ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
