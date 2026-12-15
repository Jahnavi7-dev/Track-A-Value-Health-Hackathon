"""R3. Bills within the trip: travel_start - 1 day .. travel_end + 1 day, both ends inclusive."""

from datetime import timedelta

from src.rules._common import bills, hit, to_date
from src.rules.thresholds import TRIP_DATE_TOLERANCE_DAYS

RULE_ID = "R3"


def check(claim: dict, db) -> dict | None:
    start, end = to_date(claim.get("travel_start")), to_date(claim.get("travel_end"))
    if start is None or end is None:
        return None  # R1 asks for the dates
    earliest = start - timedelta(days=TRIP_DATE_TOLERANCE_DAYS)
    latest = end + timedelta(days=TRIP_DATE_TOLERANCE_DAYS)
    for bill, ex in bills(claim):
        d = to_date(ex.get("bill_date"))
        if d is not None and not earliest <= d <= latest:
            return hit(RULE_ID, "REJECT",
                       f"Bill {bill.get('bill_id')} is dated {d}, outside the allowed {earliest} to {latest} "
                       f"(trip {start} to {end} ± {TRIP_DATE_TOLERANCE_DAYS} day) ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
