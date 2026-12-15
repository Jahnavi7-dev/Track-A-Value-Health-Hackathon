"""R4. Submit on time: within 30 days of the latest bill date (exactly 30 is on time)."""

from src.rules._common import bills, hit, to_date
from src.rules.thresholds import SUBMISSION_WINDOW_DAYS

RULE_ID = "R4"


def check(claim: dict, db) -> dict | None:
    submitted = to_date(claim.get("submitted_on"))
    dated = [(to_date(ex.get("bill_date")), bill.get("bill_id")) for bill, ex in bills(claim)]
    dated = [(d, b) for d, b in dated if d is not None]
    if submitted is None or not dated:
        return None
    latest, bill_id = max(dated)
    days = (submitted - latest).days
    if days <= SUBMISSION_WINDOW_DAYS:
        return None
    return hit(RULE_ID, "REJECT",
               f"Submitted on {submitted}, {days} days after the latest bill ({latest}), "
               f"beyond the {SUBMISSION_WINDOW_DAYS}-day limit ({RULE_ID}).",
               bill_id)
