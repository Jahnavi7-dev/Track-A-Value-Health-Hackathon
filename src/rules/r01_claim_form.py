"""R1. Complete claim form: employee ID, grade, trip purpose, travel start and end -> else NEEDS_INFO."""

from src.rules._common import blank, hit

RULE_ID = "R1"
REQUIRED_FIELDS = ("employee_id", "grade", "trip_purpose", "travel_start", "travel_end")


def check(claim: dict, db) -> dict | None:
    missing = [f for f in REQUIRED_FIELDS if blank(claim.get(f))]
    if not missing:
        return None
    return hit(RULE_ID, "NEEDS_INFO", f"Claim form is missing {', '.join(missing)} ({RULE_ID}).")
