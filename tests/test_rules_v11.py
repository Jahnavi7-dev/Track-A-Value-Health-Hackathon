"""R14, R15, R16 (policy v1.1, Section H; details in contracts/interfaces.md §4).

Each rule: fires, doesn't fire, the boundaries, and its place in the precedence.
"""

import pytest

from src.engine import fake_db
from src.engine.bound_db import BoundDB
from src.engine.decide import decide
from src.rules import r14_weekend_note, r15_currency, r16_hotel_nights
from src.rules.precedence import RULES_IN_PRECEDENCE


def bill(bill_id="BILL-00001", **extracted):
    ex = {
        "vendor": "Annapoorna",
        "bill_number": bill_id.replace("BILL", "B"),
        "bill_date": "2026-11-11",  # a Wednesday
        "bill_time": "13:00",
        "amount": 400.0,
        "amount_ambiguous": False,
        "category": "meal",
        "gst_number": None,
        "nights": None,
        "train_class": None,
        "cab_route_tag": None,
        "has_alcohol": False,
        "currency": None,
    }
    ex.update(extracted)
    return {"bill_id": bill_id, "source_file": f"data/bills/{bill_id}.txt", "raw_text": "-", "extracted": ex}


def hotel(bill_id="BILL-00003", **kw):
    return bill(
        bill_id,
        **{
            "vendor": "Lake Hotel",
            "category": "hotel",
            "amount": 3000.0,
            "nights": 1,
            "bill_time": None,
            "gst_number": "29ABCDE1234F1Z5",
            "has_alcohol": None,
            **kw,
        },
    )


def claim(*bills, claim_id="CLM-0001", **form):
    c = {
        "claim_id": claim_id,
        "employee_id": "EMP-0001",
        "grade": "G1",
        "trip_purpose": "Client visit",
        "travel_start": "2026-11-10",
        "travel_end": "2026-11-12",
        "submitted_on": "2026-11-20",
        "prior_approval_id": None,
        "manager_note": None,
        "bills": list(bills) or [bill()],
    }
    c.update(form)
    return c


def fired(rule, c):
    h = rule.check(c, None)
    return h and h["rule_id"]


# =========================================================================== R14 weekend manager note


@pytest.mark.parametrize(
    "day, expected",
    [
        ("2026-11-06", None),  # Friday
        ("2026-11-07", "R14"),  # Saturday
        ("2026-11-08", "R14"),  # Sunday
        ("2026-11-09", None),  # Monday
    ],
)
def test_r14_saturday_and_sunday_fire_friday_and_monday_dont(day, expected):
    c = claim(bill(bill_date=day), travel_start="2026-11-06", travel_end="2026-11-09")
    assert fired(r14_weekend_note, c) == expected


def test_r14_hit_shape():
    h = r14_weekend_note.check(claim(bill(bill_date="2026-11-08")), None)
    assert h["decision"] == "NEEDS_INFO" and h["bill_id"] == "BILL-00001"
    assert "Sunday 2026-11-08" in h["reason"] and h["reason"].endswith("(R14).")


@pytest.mark.parametrize(
    "note, expected", [(None, "R14"), ("", "R14"), ("   ", "R14"), ("Client offsite on Sunday", None)]
)
def test_r14_blank_note_counts_as_missing(note, expected):
    assert fired(r14_weekend_note, claim(bill(bill_date="2026-11-07"), manager_note=note)) == expected


def test_r14_any_weekend_bill_in_the_claim():
    c = claim(bill("BILL-00001", bill_date="2026-11-06"), bill("BILL-00002", bill_date="2026-11-08"))
    assert r14_weekend_note.check(c, None)["bill_id"] == "BILL-00002"


def test_r14_bill_without_a_date_is_r2_not_r14():
    c = claim(bill(bill_date=None))
    assert fired(r14_weekend_note, c) is None
    assert decide(c)["rule_id"] == "R2"


def test_r14_hotel_uses_check_out_date_known_limitation():
    """A Fri-Sun stay checking out on Monday doesn't fire (bill_date = check-out); checking out Sunday does."""
    assert fired(r14_weekend_note, claim(hotel(bill_date="2026-11-09", nights=3))) is None  # Monday
    assert fired(r14_weekend_note, claim(hotel(bill_date="2026-11-08", nights=2))) == "R14"  # Sunday


def test_r14_is_last_in_precedence_missing_documents():
    ids = [r.RULE_ID for r in RULES_IN_PRECEDENCE]
    assert ids.index("R12") < ids.index("R14") == len(ids) - 1


def test_r14_loses_to_a_violation_and_to_r10():
    weekend_cab = bill(
        "BILL-00002", category="cab", bill_date="2026-11-08", bill_time="15:30", cab_route_tag="other", amount=300.0
    )
    d = decide(claim(weekend_cab, travel_start="2026-11-07", travel_end="2026-11-09"))
    assert (d["rule_id"], d["all_rule_hits"]) == ("R8", ["R8", "R14"])
    pricey_weekend_hotel = hotel(bill_date="2026-11-08", amount=5000.0, nights=1)
    d = decide(claim(pricey_weekend_hotel, travel_start="2026-11-07", travel_end="2026-11-08"))
    assert (d["rule_id"], d["all_rule_hits"]) == ("R10", ["R10", "R14"])


# =========================================================================== R15 INR only


@pytest.mark.parametrize("currency", [None, "", "INR", "inr", " INR "])
def test_r15_null_or_inr_does_not_fire(currency):
    assert fired(r15_currency, claim(bill(currency=currency))) is None


@pytest.mark.parametrize("currency", ["USD", "EUR", "GBP", "usd"])
def test_r15_other_currency_fires(currency):
    h = r15_currency.check(claim(bill(currency=currency, amount=120.0)), None)
    assert h["decision"] == "NEEDS_INFO" and h["rule_id"] == "R15" and h["bill_id"] == "BILL-00001"
    assert f"{currency.upper()} 120" in h["reason"] and "resubmitted in INR" in h["reason"]


def test_r15_one_foreign_bill_is_enough():
    c = claim(bill("BILL-00001"), bill("BILL-00002", currency="EUR"))
    assert r15_currency.check(c, None)["bill_id"] == "BILL-00002"


def test_r15_usd_duplicate_is_needs_info_r15_not_reject_r5():
    db = BoundDB(fake_db, fake_db.get_connection())
    first = claim(bill("BILL-00001", bill_number="X-1", currency="USD"))
    second = claim(
        bill("BILL-00009", bill_number="X-1", currency="USD"), claim_id="CLM-0002", submitted_on="2026-11-21"
    )
    db.insert_claim(first)
    stored = db.insert_claim(second)
    assert stored["bills"][0]["is_duplicate"] is True
    d = decide(stored, db)
    assert (d["decision"], d["rule_id"]) == ("NEEDS_INFO", "R15")
    assert d["all_rule_hits"][:2] == ["R15", "R5"]


def test_r15_ranks_after_r1_r2_r13_and_before_r5():
    ids = [r.RULE_ID for r in RULES_IN_PRECEDENCE]
    assert ids[: ids.index("R5") + 1] == ["R1", "R2", "R13", "R15", "R5"]
    assert decide(claim(bill(currency="USD"), employee_id=None))["rule_id"] == "R1"
    assert decide(claim(bill(currency="USD", has_alcohol=True)))["rule_id"] == "R15"  # beats R7


# =========================================================================== R16 hotel nights within the trip


@pytest.mark.parametrize(
    "start, end, nights, expected",
    [
        ("2026-11-10", "2026-11-12", 2, None),  # 2 trip nights
        ("2026-11-10", "2026-11-12", 3, None),  # allowed = 2 + 1
        ("2026-11-10", "2026-11-12", 4, "R16"),  # allowed + 1
        ("2026-11-10", "2026-11-10", 1, None),  # same-day trip allows 1 night
        ("2026-11-10", "2026-11-10", 2, "R16"),
    ],
)
def test_r16_allowed_nights_is_trip_nights_plus_one(start, end, nights, expected):
    c = claim(hotel(nights=nights, bill_date=end), travel_start=start, travel_end=end)
    assert fired(r16_hotel_nights, c) == expected


def test_r16_hit_shape():
    h = r16_hotel_nights.check(claim(hotel(nights=4)), None)
    assert h["decision"] == "REJECT" and h["bill_id"] == "BILL-00003"
    assert h["reason"] == (
        "Hotel bill BILL-00003 has 4 nights; the trip 2026-11-10 to 2026-11-12 allows 3 (2 trip nights + 1) (R16)."
    )


@pytest.mark.parametrize(
    "c",
    [
        claim(hotel(nights=None)),  # unreadable nights: R2/R10's job
        claim(bill(nights=9)),  # not a hotel bill
        claim(hotel(nights=9), travel_start=None),  # missing trip dates: R1
        claim(hotel(nights=9), travel_start="2026-11-12", travel_end="2026-11-10"),  # end before start: data error
    ],
)
def test_r16_does_not_fire_without_what_it_needs(c):
    assert fired(r16_hotel_nights, c) is None


def test_r16_after_r11_and_before_r6():
    ids = [r.RULE_ID for r in RULES_IN_PRECEDENCE]
    assert ids.index("R11") < ids.index("R16") < ids.index("R6")
    too_long = hotel(nights=5, amount=3000.0)
    d = decide(claim(too_long, bill("BILL-00009", amount=900.0, bill_date="2026-11-11")))  # + meal over the cap
    assert (d["rule_id"], d["all_rule_hits"]) == ("R16", ["R16", "R6"])
