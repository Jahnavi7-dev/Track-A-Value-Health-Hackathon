"""R6. Daily meal cap per employee, counted in SQL by db.meal_total_for_day (no Python loop over claims).

The total covers this claim, the employee's earlier claims and history (contracts/interfaces.md §2).
"""

from src.rules._common import bills, blank, hit, rs
from src.rules.thresholds import MEAL_CAP_PER_DAY

RULE_ID = "R6"


def check(claim: dict, db) -> dict | None:
    employee_id = claim.get("employee_id")
    if db is None or blank(employee_id):
        return None  # needs the database; a missing employee is R1's job
    first_bill_on_day: dict[str, str] = {}
    for bill, ex in bills(claim):  # this claim's own bills only: which days to ask about
        if ex.get("category") == "meal" and not bill.get("is_duplicate") and not blank(ex.get("bill_date")):
            first_bill_on_day.setdefault(str(ex["bill_date"]), bill.get("bill_id"))
    for day in sorted(first_bill_on_day):
        total = float(db.meal_total_for_day(employee_id, day, claim.get("claim_id")))
        if total > MEAL_CAP_PER_DAY:
            return hit(RULE_ID, "REJECT",
                       f"Meal total on {day} is {rs(total)}, above the {rs(MEAL_CAP_PER_DAY)}/day cap ({RULE_ID}).",
                       first_bill_on_day[day])
    return None
