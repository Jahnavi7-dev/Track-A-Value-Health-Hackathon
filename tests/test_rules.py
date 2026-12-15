"""Policy rule tests: every rule fires / doesn't fire, plus the boundaries fixed in interfaces.md §4."""

import ast
import copy
import csv
from pathlib import Path

import pytest

from src.engine import fake_db
from src.engine.bound_db import BoundDB
from src.rules import (
    r01_claim_form, r02_bill_fields, r03_trip_dates, r04_late_submission, r05_duplicate, r06_meal_cap,
    r07_alcohol, r08_cab_timing, r09_cab_cap, r10_hotel_approval, r11_train_class, r12_hotel_gst,
    r13_unclear_total,
)
from src.rules.precedence import APPROVE_RULE_ID, RULES_IN_PRECEDENCE

ROOT = Path(__file__).resolve().parent.parent
RULES_DIR = ROOT / "src" / "rules"


# --------------------------------------------------------------------------- builders

def bill(bill_id="BILL-00001", **extracted):
    ex = {
        "vendor": "Annapoorna", "bill_number": bill_id.replace("BILL", "B"), "bill_date": "2026-11-03",
        "bill_time": "13:00", "amount": 400.0, "amount_ambiguous": False, "category": "meal",
        "gst_number": None, "nights": None, "train_class": None, "cab_route_tag": None, "has_alcohol": False,
    }
    ex.update(extracted)
    return {"bill_id": bill_id, "source_file": f"data/bills/{bill_id}.txt", "raw_text": "-", "extracted": ex}


def claim(*bills, claim_id="CLM-0001", **form):
    c = {
        "claim_id": claim_id, "employee_id": "EMP-0001", "grade": "G1", "trip_purpose": "Client visit",
        "travel_start": "2026-11-02", "travel_end": "2026-11-04", "submitted_on": "2026-11-10",
        "prior_approval_id": None, "bills": list(bills) or [bill()],
    }
    c.update(form)
    return c


def cab(bill_id="BILL-00002", **kw):
    return bill(bill_id, **{"vendor": "QuickRide Cabs", "category": "cab", "amount": 420.0,
                            "bill_time": "15:30", "cab_route_tag": "other", "has_alcohol": None, **kw})


def hotel(bill_id="BILL-00003", **kw):
    return bill(bill_id, **{"vendor": "Lake Hotel", "category": "hotel", "amount": 3000.0, "nights": 1,
                            "bill_time": None, "gst_number": "29ABCDE1234F1Z5", "has_alcohol": None, **kw})


def train(bill_id="BILL-00004", **kw):
    return bill(bill_id, **{"vendor": "Indian Railways", "category": "train", "amount": 900.0,
                            "train_class": "3A", "has_alcohol": None, **kw})


@pytest.fixture
def db():
    """Empty fake database, bound like the real one will be."""
    return BoundDB(fake_db, fake_db.get_connection())


def stored(db, *claims):
    """Insert claims in (submitted_on, claim_id) order, as load.py does; return the stored versions."""
    out = {}
    for c in sorted(claims, key=lambda c: (c["submitted_on"], c["claim_id"])):
        out[c["claim_id"]] = db.insert_claim(c)
    return [out[c["claim_id"]] for c in claims]


def fires(rule, c, db=None):
    return rule.check(c, db)


# --------------------------------------------------------------------------- hit format

ALL_RULES = list(RULES_IN_PRECEDENCE)


@pytest.mark.parametrize("rule", ALL_RULES, ids=lambda r: r.RULE_ID)
def test_every_rule_returns_none_on_a_clean_claim(rule, db):
    (c,) = stored(db, claim())
    assert rule.check(c, db) is None


def test_precedence_lists_all_16_rules_once():
    """R1-R13 (v1.0) and R14-R16 (v1.1), in the order of contracts/interfaces.md §4."""
    ids = [r.RULE_ID for r in RULES_IN_PRECEDENCE]
    assert sorted(ids, key=lambda s: int(s[1:])) == [f"R{i}" for i in range(1, 17)]
    assert ids == ["R1", "R2", "R13", "R15", "R5", "R3", "R4", "R7", "R8", "R9", "R11", "R16", "R6", "R10", "R12", "R14"]


def test_hit_shape_and_one_line_reason_with_numbers(db):
    c1, c2 = stored(db, claim(bill("BILL-00001", amount=640.0)),
                    claim(bill("BILL-00002", amount=310.0), claim_id="CLM-0002", submitted_on="2026-11-11"))
    h = r06_meal_cap.check(c2, db)
    assert set(h) == {"rule_id", "decision", "bill_id", "reason"}
    assert h["reason"] == "Meal total on 2026-11-03 is Rs 950, above the Rs 800/day cap (R6)."
    assert "\n" not in h["reason"] and len(h["reason"]) <= 200  # decision.schema.json maxLength


# --------------------------------------------------------------------------- R1 claim form

@pytest.mark.parametrize("field", ["employee_id", "grade", "trip_purpose", "travel_start", "travel_end"])
def test_r1_fires_on_each_missing_form_field(field):
    h = fires(r01_claim_form, claim(**{field: None}))
    assert h["decision"] == "NEEDS_INFO" and field in h["reason"] and h["bill_id"] is None


def test_r1_blank_string_counts_as_missing_and_complete_form_passes():
    assert fires(r01_claim_form, claim(trip_purpose="   "))["rule_id"] == "R1"
    assert fires(r01_claim_form, claim()) is None


# --------------------------------------------------------------------------- R2 bill fields

@pytest.mark.parametrize("field", ["vendor", "bill_date", "amount"])
def test_r2_fires_on_missing_bill_field(field):
    h = fires(r02_bill_fields, claim(bill(**{field: None})))
    assert h["decision"] == "NEEDS_INFO" and field in h["reason"] and h["bill_id"] == "BILL-00001"


def test_r2_cab_needs_time_but_meal_does_not():
    assert fires(r02_bill_fields, claim(cab(bill_time=None)))["rule_id"] == "R2"
    assert fires(r02_bill_fields, claim(bill(bill_time=None))) is None
    assert fires(r02_bill_fields, claim(cab())) is None


def test_missing_amount_gives_needs_info_and_no_rule_crashes(db):
    """A bill with no amount: R2 -> NEEDS_INFO; every other rule copes with amount = None."""
    bills = [bill("BILL-00001", amount=None), cab("BILL-00002", amount=None),
             hotel("BILL-00003", amount=None), train("BILL-00004", amount=None)]
    (c,) = stored(db, claim(*bills))
    hits = [h for r in RULES_IN_PRECEDENCE if (h := r.check(c, db))]
    assert hits[0]["rule_id"] == "R2" and hits[0]["decision"] == "NEEDS_INFO"


# --------------------------------------------------------------------------- R3 trip dates (±1 day inclusive)

@pytest.mark.parametrize("bill_date, expected", [
    ("2026-11-01", None),   # 1 day before start: inside (inclusive)
    ("2026-11-05", None),   # 1 day after end: inside (inclusive)
    ("2026-10-31", "R3"),   # 2 days before
    ("2026-11-06", "R3"),   # 2 days after
    ("2026-11-03", None),
])
def test_r3_trip_tolerance(bill_date, expected):
    h = fires(r03_trip_dates, claim(bill(bill_date=bill_date)))
    assert (h and h["rule_id"]) == expected
    if h:
        assert h["decision"] == "REJECT" and bill_date in h["reason"]


def test_r3_skips_when_trip_dates_missing():
    assert fires(r03_trip_dates, claim(bill(bill_date="2025-01-01"), travel_start=None)) is None


# --------------------------------------------------------------------------- R4 submission window

@pytest.mark.parametrize("submitted_on, expected", [
    ("2026-12-03", None),   # exactly 30 days after 2026-11-03: on time
    ("2026-12-04", "R4"),   # 31 days: late
    ("2026-11-03", None),
])
def test_r4_thirty_day_boundary(submitted_on, expected):
    h = fires(r04_late_submission, claim(bill(bill_date="2026-11-03"), submitted_on=submitted_on))
    assert (h and h["rule_id"]) == expected
    if h:
        assert h["decision"] == "REJECT" and "31 days" in h["reason"]


def test_r4_counts_from_the_latest_bill():
    c = claim(bill("BILL-00001", bill_date="2026-11-02"), bill("BILL-00002", bill_date="2026-11-04"),
              submitted_on="2026-12-04")  # 32 days after the 1st bill, 30 after the latest
    assert fires(r04_late_submission, c) is None


# --------------------------------------------------------------------------- R5 duplicate

def test_r5_fires_on_later_copy_not_on_original(db):
    original, later = stored(db, claim(bill("BILL-00001", bill_number="SB-1")),
                             claim(bill("BILL-00009", bill_number="SB-1"), claim_id="CLM-0002", submitted_on="2026-11-12"))
    h = r05_duplicate.check(later, db)
    assert h["decision"] == "REJECT" and h["bill_id"] == "BILL-00009" and "BILL-00001" in h["reason"]
    assert r05_duplicate.check(original, db) is None


def test_r5_different_bill_numbers_are_not_duplicates(db):
    a, b = stored(db, claim(bill("BILL-00001", bill_number="SB-1")),
                  claim(bill("BILL-00009", bill_number="SB-2"), claim_id="CLM-0002", submitted_on="2026-11-12"))
    assert r05_duplicate.check(a, db) is None and r05_duplicate.check(b, db) is None


def test_r5_duplicate_inside_one_claim(db):
    (c,) = stored(db, claim(bill("BILL-00001", bill_number="X-1"), bill("BILL-00002", bill_number="X-1")))
    assert r05_duplicate.check(c, db)["bill_id"] == "BILL-00002"


def test_r5_duplicate_of_history_row():
    conn = fake_db.get_connection(history=[{
        "history_id": 77, "employee_id": "EMP-0009", "claim_date": "2026-11-03",
        "vendor": "Annapoorna", "bill_number": "A-1", "amount": 400.0, "category": "meal"}])
    db = BoundDB(fake_db, conn)
    (c,) = stored(db, claim(bill(bill_number="A-1")))
    assert "HIST-77" in r05_duplicate.check(c, db)["reason"]


def test_r5_amount_must_match_and_nulls_never_match(db):
    a, b, n1, n2 = stored(
        db,
        claim(bill("BILL-00001", bill_number="Q-1", amount=400.0)),
        claim(bill("BILL-00002", bill_number="Q-1", amount=401.0), claim_id="CLM-0002", submitted_on="2026-11-11"),
        claim(bill("BILL-00003", bill_number=None), claim_id="CLM-0003", submitted_on="2026-11-12"),
        claim(bill("BILL-00004", bill_number=None), claim_id="CLM-0004", submitted_on="2026-11-13"),
    )
    assert all(r05_duplicate.check(c, db) is None for c in (a, b, n1, n2))


def test_r5_lookup_covers_a_claim_not_yet_inserted(db):
    stored(db, claim(bill("BILL-00001", bill_number="SB-1")))
    unstored = claim(bill("BILL-00005", bill_number="SB-1"), claim_id="CLM-0005", submitted_on="2026-11-20")
    assert r05_duplicate.check(unstored, db)["rule_id"] == "R5"


# --------------------------------------------------------------------------- R6 meal cap (SQL via db)

@pytest.mark.parametrize("amount, expected", [(800.0, None), (801.0, "R6"), (799.99, None)])
def test_r6_cap_boundary(db, amount, expected):
    (c,) = stored(db, claim(bill(amount=amount)))
    h = r06_meal_cap.check(c, db)
    assert (h and h["rule_id"]) == expected


def test_r6_split_across_two_bills_in_one_claim(db):
    (c,) = stored(db, claim(bill("BILL-00001", amount=640.0), bill("BILL-00002", amount=310.0)))
    h = r06_meal_cap.check(c, db)
    assert h["decision"] == "REJECT" and "Rs 950" in h["reason"] and h["bill_id"] == "BILL-00001"
    assert all(b["extracted"]["amount"] <= 800 for b in c["bills"])  # a single-bill check would miss it


def test_r6_split_across_two_claims_only_later_fires(db):
    early, late = stored(db, claim(bill("BILL-00001", amount=500.0)),
                         claim(bill("BILL-00002", amount=400.0), claim_id="CLM-0002", submitted_on="2026-11-11"))
    assert r06_meal_cap.check(early, db) is None
    assert "Rs 900" in r06_meal_cap.check(late, db)["reason"]


def test_r6_other_days_employees_and_categories_dont_count(db):
    c, *_ = stored(
        db,
        claim(bill("BILL-00001", amount=500.0)),
        claim(bill("BILL-00002", amount=500.0, bill_date="2026-11-04"), claim_id="CLM-0002", submitted_on="2026-11-09"),
        claim(bill("BILL-00003", amount=500.0), claim_id="CLM-0003", employee_id="EMP-0002", submitted_on="2026-11-09"),
        claim(cab("BILL-00004", amount=500.0, bill_date="2026-11-03"), claim_id="CLM-0004", submitted_on="2026-11-09"),
    )
    assert r06_meal_cap.check(c, db) is None


def test_r6_duplicates_are_not_counted(db):
    a, b = stored(db, claim(bill("BILL-00001", bill_number="M-1", amount=500.0)),
                  claim(bill("BILL-00002", bill_number="M-1", amount=500.0), claim_id="CLM-0002", submitted_on="2026-11-11"))
    assert r06_meal_cap.check(b, db) is None  # 500, not 1,000 (R5 handles the copy)


def test_r6_counts_history_meals():
    conn = fake_db.get_connection(history=[{
        "history_id": 1, "employee_id": "EMP-0001", "claim_date": "2026-11-03",
        "vendor": "Old Cafe", "bill_number": "H-1", "amount": 450.0, "category": "meal"}])
    db = BoundDB(fake_db, conn)
    (c,) = stored(db, claim(bill(amount=400.0)))
    assert "Rs 850" in r06_meal_cap.check(c, db)["reason"]


def test_r6_without_db_or_employee_does_not_fire_or_crash(db):
    (c,) = stored(db, claim(bill(amount=5000.0)))
    assert r06_meal_cap.check(c, None) is None
    assert r06_meal_cap.check({**c, "employee_id": None}, db) is None


# --------------------------------------------------------------------------- R7 alcohol

def test_r7():
    assert fires(r07_alcohol, claim(bill(has_alcohol=True)))["decision"] == "REJECT"
    assert fires(r07_alcohol, claim(bill(has_alcohol=False))) is None
    assert fires(r07_alcohol, claim(bill(has_alcohol=None))) is None  # null = false


# --------------------------------------------------------------------------- R8 cab timing

@pytest.mark.parametrize("t, expected", [
    ("21:00", "R8"),   # exactly 21:00 is not a night ride
    ("21:01", None),
    ("23:59", None),
    ("00:00", None),
    ("05:59", None),
    ("06:00", "R8"),
    ("15:30", "R8"),
])
def test_r8_night_window(t, expected):
    h = fires(r08_cab_timing, claim(cab(bill_time=t)))
    assert (h and h["rule_id"]) == expected
    if h:
        assert t in h["reason"]


@pytest.mark.parametrize("route", ["airport", "railway_station"])
def test_r8_airport_or_station_allowed_any_time(route):
    assert fires(r08_cab_timing, claim(cab(bill_time="15:00", cab_route_tag=route))) is None


def test_r8_ignores_non_cab_and_missing_time():
    assert fires(r08_cab_timing, claim(bill(bill_time="15:00"))) is None
    assert fires(r08_cab_timing, claim(cab(bill_time=None))) is None  # R2's job


# --------------------------------------------------------------------------- R9 cab cap

@pytest.mark.parametrize("amount, expected", [(1500.0, None), (1500.5, "R9"), (1600.0, "R9")])
def test_r9_cab_cap(amount, expected):
    h = fires(r09_cab_cap, claim(cab(amount=amount, cab_route_tag="airport")))
    assert (h and h["rule_id"]) == expected


def test_r9_only_cabs():
    assert fires(r09_cab_cap, claim(hotel(amount=3000.0))) is None


# --------------------------------------------------------------------------- R10 hotel approval

@pytest.mark.parametrize("amount, nights, expected", [
    (4000.0, 1, None),        # exactly 4,000/night: ok
    (4001.0, 1, "R10"),
    (10400.0, 2, "R10"),      # 5,200/night
    (8000.0, 2, None),        # 4,000/night
    (4500.0, None, "R10"),    # nights unknown: counted as 1
])
def test_r10_rate_per_night(amount, nights, expected):
    h = fires(r10_hotel_approval, claim(hotel(amount=amount, nights=nights)))
    assert (h and h["rule_id"]) == expected
    if h:
        assert h["decision"] == "NEEDS_INFO"


def test_r10_prior_approval_clears_it():
    assert fires(r10_hotel_approval, claim(hotel(amount=10400.0, nights=2), prior_approval_id="APR-1")) is None


# --------------------------------------------------------------------------- R11 train class

@pytest.mark.parametrize("grade, cls, expected", [
    ("G1", "3A", None), ("G1", "SL", None), ("G1", "2A", "R11"), ("G1", "1A", "R11"),
    ("G1", "CC", None),           # CC counts as 3A
    ("G1", "EC", "R11"),          # EC counts as 2A
    ("G2", "2A", None), ("G2", "EC", None), ("G2", "1A", "R11"),
    ("G3", "2A", None), ("G3", "1A", "R11"),
])
def test_r11_entitlement(grade, cls, expected):
    h = fires(r11_train_class, claim(train(train_class=cls), grade=grade))
    assert (h and h["rule_id"]) == expected
    if h:
        assert h["decision"] == "REJECT" and cls in h["reason"]


def test_r11_prior_approval_allows_any_class():
    assert fires(r11_train_class, claim(train(train_class="1A"), grade="G1", prior_approval_id="APR-9")) is None


# --------------------------------------------------------------------------- R12 hotel GST

@pytest.mark.parametrize("amount, gst, expected", [
    (1000.0, None, None),                   # exactly 1,000: not above
    (1001.0, None, "R12"),
    (3000.0, "29ABCDE1234F1Z5", None),
])
def test_r12(amount, gst, expected):
    h = fires(r12_hotel_gst, claim(hotel(amount=amount, gst_number=gst)))
    assert (h and h["rule_id"]) == expected


def test_r12_only_hotels():
    assert fires(r12_hotel_gst, claim(bill(amount=2000.0, gst_number=None))) is None


# --------------------------------------------------------------------------- R13 unclear total

def test_r13():
    h = fires(r13_unclear_total, claim(bill(amount=None, amount_ambiguous=True)))
    assert h["decision"] == "NEEDS_INFO" and h["bill_id"] == "BILL-00001"
    assert fires(r13_unclear_total, claim(bill())) is None


# --------------------------------------------------------------------------- mocks + precedence

def first_hit(c, db):
    for rule in RULES_IN_PRECEDENCE:
        if (h := rule.check(c, db)):
            return h
    return {"rule_id": APPROVE_RULE_ID, "decision": "APPROVE"}


def test_all_six_mocks_give_expected_decisions(mock_claims, expected_decisions, db):
    stored_claims = [db.insert_claim(c) for c in mock_claims]   # already in processing order
    got = {c["claim_id"]: first_hit(c, db) for c in stored_claims}
    for claim_id, exp in expected_decisions.items():
        assert (got[claim_id]["decision"], got[claim_id]["rule_id"]) == (exp["decision"], exp["rule_id"]), claim_id


def test_precedence_missing_employee_beats_meal_cap(db):
    (c,) = stored(db, claim(bill(amount=900.0), employee_id=None))
    assert first_hit(c, db)["rule_id"] == "R1"


def test_precedence_violation_beats_missing_document(db):
    (c,) = stored(db, claim(hotel(amount=10400.0, nights=2), bill("BILL-00009", has_alcohol=True)))
    assert first_hit(c, db)["rule_id"] == "R7"


# --------------------------------------------------------------------------- guard rails

def test_thresholds_only_come_from_thresholds_py():
    """No rule module hard-codes a policy number."""
    banned = {800, 1500, 4000, 1000, 30}
    for path in RULES_DIR.glob("r[0-9][0-9]_*.py"):
        numbers = {n.value for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.Constant)
                   and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)}
        assert not numbers & banned, f"{path.name} hard-codes {numbers & banned}"


def test_cross_claim_rules_do_not_touch_other_claims_directly():
    """R5/R6 only reach other claims through db.*; they never import the fake or loop over db.conn."""
    for name in ("r05_duplicate.py", "r06_meal_cap.py"):
        src = (RULES_DIR / name).read_text()
        assert "fake_db" not in src and ".conn" not in src and "claims_history" not in src


def test_rules_do_not_mutate_the_claim(db):
    (c,) = stored(db, claim(bill(amount=900.0, has_alcohol=True), cab(), hotel(amount=9000.0, gst_number=None)))
    before = copy.deepcopy(c)
    for rule in RULES_IN_PRECEDENCE:
        rule.check(c, db)
    assert c == before
