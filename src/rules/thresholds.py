"""Policy thresholds for the rule engine, as named constants.

Single source for every number in policy/POLICY.md and the rule details fixed in
contracts/interfaces.md §4. Rules import from here; no threshold is written anywhere else.
Environment settings live in src/config.py, not here.

Version O: replace the values with the organisers' policy and note their rule IDs.
"""

from datetime import time

# R3: bills within the trip. A bill may be dated from travel_start - 1 day to
# travel_end + 1 day; both ends are inclusive.
TRIP_DATE_TOLERANCE_DAYS = 1

# R4: submit on time. submitted_on - latest bill_date <= 30 days is on time; 31+ is late.
SUBMISSION_WINDOW_DAYS = 30

# R6: daily meal cap per employee (INR). A day total above the cap fires; exactly 800 does not.
MEAL_CAP_PER_DAY = 800

# R8: when cabs are allowed. Night rides start strictly after 21:00 and no later than 05:59
# (the window wraps past midnight), or the route is to/from an airport or railway station.
CAB_NIGHT_START_EXCLUSIVE = time(21, 0)  # 21:00 itself is NOT a night ride
CAB_NIGHT_END_INCLUSIVE = time(5, 59)  # 05:59 is a night ride; 06:00 is not
CAB_ALLOWED_ROUTE_TAGS = frozenset({"airport", "railway_station"})

# R9: cab ride cap (INR). A single ride above the cap fires.
CAB_RIDE_CAP = 1500

# R10: hotel rate (INR per night). Above this needs a prior_approval_id on the claim form.
HOTEL_RATE_PER_NIGHT_NEEDS_APPROVAL = 4000

# R12: GST invoice for hotels (INR). Hotel bills above this must show a valid GST number.
HOTEL_GST_REQUIRED_ABOVE = 1000

# R11: train class by grade. Classes rank SL < 3A < 2A < 1A; CC counts as 3A, EC as 2A.
# A prior_approval_id allows any class.
TRAIN_CLASS_RANK = {"SL": 0, "3A": 1, "2A": 2, "1A": 3}
TRAIN_CLASS_EQUIVALENT = {"CC": "3A", "EC": "2A"}
MAX_TRAIN_CLASS_BY_GRADE = {"G1": "3A", "G2": "2A", "G3": "2A"}

# --------------------------------------------------------------------------- v1.1 (policy Section H)

# R14: weekend manager note. date.weekday(): Monday = 0 ... Saturday = 5, Sunday = 6.
WEEKEND_DAYS = frozenset({5, 6})

# R15: claims in INR only. A bill whose currency is null or missing counts as INR.
DEFAULT_CURRENCY = "INR"

# R16: hotel nights within the trip. Allowed nights = (travel_end - travel_start) + this, matching R3's
# one-day tolerance (e.g. arriving the evening before). A same-day trip therefore allows 1 night.
HOTEL_EXTRA_NIGHTS_ALLOWED = TRIP_DATE_TOLERANCE_DAYS
