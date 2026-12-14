"""R5. No duplicate bills (same vendor, bill number, date and amount as a bill already claimed).

Primary signal (contract): the bill's is_duplicate flag, set by insert_claim.
Second check: db.find_duplicate_bill(..., exclude_bill_id=<this bill>) -- an indexed SQL lookup,
never a Python loop over claims. It agrees with the flag for stored claims and also covers a claim
dict that hasn't been through insert_claim. The original bill finds nothing: other copies are
stored with is_duplicate = true and the lookup only returns originals.
"""

from src.rules._common import bills, hit, rs, to_amount

RULE_ID = "R5"


def _reason(bill_id, original_id, ex) -> str:
    amount = to_amount(ex.get("amount"))
    money = f", {rs(amount)}" if amount is not None else ""
    return (f"Bill {bill_id} duplicates {original_id} (same vendor, bill number {ex.get('bill_number')}, "
            f"date {ex.get('bill_date')}{money}) ({RULE_ID}).")


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        bill_id = bill.get("bill_id")
        if bill.get("is_duplicate"):
            return hit(RULE_ID, "REJECT", _reason(bill_id, bill.get("duplicate_of") or "an earlier bill", ex), bill_id)
        if db is None:
            continue
        key = (ex.get("vendor"), ex.get("bill_number"), ex.get("bill_date"), to_amount(ex.get("amount")))
        if any(v is None for v in key):
            continue  # the unique index never matches NULLs; R2 handles missing fields
        original = db.find_duplicate_bill(*key, exclude_bill_id=bill_id)
        if original:
            return hit(RULE_ID, "REJECT", _reason(bill_id, original.get("id"), ex), bill_id)
    return None
