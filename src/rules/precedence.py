"""Rule modules in precedence order (contracts/interfaces.md §4, policy Section G; R14-R16 from v1.1).

When several rules fire, the decision cites the first one in this list. Nothing fired -> R0 (APPROVE).
"""

from src.rules import (
    r01_claim_form, r02_bill_fields, r03_trip_dates, r04_late_submission, r05_duplicate, r06_meal_cap,
    r07_alcohol, r08_cab_timing, r09_cab_cap, r10_hotel_approval, r11_train_class, r12_hotel_gst,
    r13_unclear_total, r14_weekend_note, r15_currency, r16_hotel_nights,
)

RULES_IN_PRECEDENCE = (
    # 1. unreadable or missing data (NEEDS_INFO)
    r01_claim_form, r02_bill_fields, r13_unclear_total, r15_currency,
    # 2. duplicate (REJECT)
    r05_duplicate,
    # 3. rule violations (REJECT)
    r03_trip_dates, r04_late_submission, r07_alcohol, r08_cab_timing, r09_cab_cap, r11_train_class, r16_hotel_nights, r06_meal_cap,
    # 4. missing documents (NEEDS_INFO)
    r10_hotel_approval, r12_hotel_gst, r14_weekend_note,
)
APPROVE_RULE_ID = "R0"
