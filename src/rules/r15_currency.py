"""R15. Claims in INR only (v1.1): every bill must be in INR; currency null or missing counts as INR.

A bill in another currency is NEEDS_INFO (resubmit in INR): the policy's limits are in INR, so the
amount can't be judged. This is a missing-data rule, so it outranks the duplicate rule (R5).
"""

from src.rules._common import bills, blank, hit, to_amount
from src.rules.thresholds import DEFAULT_CURRENCY

RULE_ID = "R15"


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        raw = ex.get("currency")
        currency = DEFAULT_CURRENCY if blank(raw) else str(raw).strip().upper()
        if currency != DEFAULT_CURRENCY:
            amount = to_amount(ex.get("amount"))
            shown = f"{currency} {amount:,.2f}".replace(".00", "") if amount is not None else currency
            return hit(
                RULE_ID,
                "NEEDS_INFO",
                f"Bill {bill.get('bill_id')} is in {currency} ({shown}), not {DEFAULT_CURRENCY}; the policy's limits "
                f"are in {DEFAULT_CURRENCY}, so it must be resubmitted in {DEFAULT_CURRENCY} ({RULE_ID}).",
                bill.get("bill_id"),
            )
    return None
