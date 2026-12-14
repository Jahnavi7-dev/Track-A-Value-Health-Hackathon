"""R8. Cabs only for night rides (strictly after 21:00 up to 05:59) or to/from an airport or railway station."""

from src.rules._common import bills, hit, to_time
from src.rules.thresholds import CAB_ALLOWED_ROUTE_TAGS, CAB_NIGHT_END_INCLUSIVE, CAB_NIGHT_START_EXCLUSIVE

RULE_ID = "R8"


def is_night(t) -> bool:
    return t > CAB_NIGHT_START_EXCLUSIVE or t <= CAB_NIGHT_END_INCLUSIVE


def check(claim: dict, db) -> dict | None:
    for bill, ex in bills(claim):
        if ex.get("category") != "cab" or ex.get("cab_route_tag") in CAB_ALLOWED_ROUTE_TAGS:
            continue
        t = to_time(ex.get("bill_time"))
        if t is None:
            continue  # R2 asks for the time
        if not is_night(t):
            start = CAB_NIGHT_START_EXCLUSIVE.strftime("%H:%M")
            end = CAB_NIGHT_END_INCLUSIVE.strftime("%H:%M")
            return hit(RULE_ID, "REJECT",
                       f"Cab ride on bill {bill.get('bill_id')} at {t.strftime('%H:%M')} is not a night ride "
                       f"(after {start} up to {end}) and not to/from an airport or railway station ({RULE_ID}).",
                       bill.get("bill_id"))
    return None
