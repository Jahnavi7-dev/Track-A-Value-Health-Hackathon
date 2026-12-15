"""R11. Train class by grade (SL < 3A < 2A < 1A; CC = 3A, EC = 2A). A prior approval ID allows any class."""

from src.rules._common import bills, has_approval, hit
from src.rules.thresholds import MAX_TRAIN_CLASS_BY_GRADE, TRAIN_CLASS_EQUIVALENT, TRAIN_CLASS_RANK

RULE_ID = "R11"


def check(claim: dict, db) -> dict | None:
    if has_approval(claim):
        return None
    max_class = MAX_TRAIN_CLASS_BY_GRADE.get(claim.get("grade"))
    if max_class is None:
        return None  # grade missing: R1
    for bill, ex in bills(claim):
        cls = ex.get("train_class")
        if ex.get("category") != "train" or cls is None:
            continue
        rank = TRAIN_CLASS_RANK.get(TRAIN_CLASS_EQUIVALENT.get(cls, cls))
        if rank is not None and rank > TRAIN_CLASS_RANK[max_class]:
            shown = f"{cls} (counts as {TRAIN_CLASS_EQUIVALENT[cls]})" if cls in TRAIN_CLASS_EQUIVALENT else cls
            return hit(RULE_ID, "REJECT",
                       f"Train class {shown} on bill {bill.get('bill_id')} is above the {claim.get('grade')} "
                       f"entitlement (up to {max_class}) and there is no prior approval ID ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
