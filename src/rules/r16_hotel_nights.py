"""R16. Hotel nights within the trip (v1.1): nights on a hotel bill <= (travel_end - travel_start) + 1.

The +1 matches R3's one-day tolerance (arriving the evening before); a same-day trip allows 1 night.
nights null doesn't fire (R2/R10 handle unreadable hotel bills); missing trip dates are R1's job.
"""

from src.rules._common import bills, hit, to_date
from src.rules.thresholds import HOTEL_EXTRA_NIGHTS_ALLOWED

RULE_ID = "R16"


def check(claim: dict, db) -> dict | None:
    start, end = to_date(claim.get("travel_start")), to_date(claim.get("travel_end"))
    if start is None or end is None or end < start:
        return None
    trip_nights = (end - start).days
    allowed = trip_nights + HOTEL_EXTRA_NIGHTS_ALLOWED
    for bill, ex in bills(claim):
        nights = ex.get("nights")
        if ex.get("category") != "hotel" or not isinstance(nights, int) or isinstance(nights, bool):
            continue
        if nights > allowed:
            return hit(
                RULE_ID,
                "REJECT",
                f"Hotel bill {bill.get('bill_id')} has {nights} nights; the trip {start} to {end} allows {allowed} "
                f"({trip_nights} trip nights + {HOTEL_EXTRA_NIGHTS_ALLOWED}) ({RULE_ID}).",
                bill.get("bill_id"),
            )
    return None
