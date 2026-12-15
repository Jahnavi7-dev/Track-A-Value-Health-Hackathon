"""Regression tests for the three causes of the dev-set errors (docs/evaluation.md, "Iterations on the dev set").

Each fix is general: the tests check the bill pattern, and the cases it must not change.
"""

import pytest

from src.extract.regex_extract import extract_bill_regex
from src.rules import r02_bill_fields, r13_unclear_total

# --------------------------------------------------------------------------- 1. "Alcohol: Yes" (CLM-0072, R7)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Alcohol: Yes", True),
        ("Alcoholic beverages - yes", True),
        ("Alcohol: No", False),
        ("Alcohol: Nil", False),
        ("Beer x 2  Rs 400", True),  # an item still counts
    ],
)
def test_alcohol_field_on_a_meal_bill(line, expected):
    text = f"Vendor: Food Plaza\nBill Date: 14 Nov 2026\nItem: Restaurant food\nTotal Amount: Rs 600\n{line}"
    assert extract_bill_regex(text)["has_alcohol"] is expected


def test_alcohol_no_wins_over_a_word_elsewhere():
    """A labelled "No" is the bill's own answer, even if a drink word appears in the vendor name."""
    text = "Vendor: Rum Street Cafe\nBill Date: 14 Nov 2026\nTotal Amount: Rs 600\nAlcohol: No"
    assert extract_bill_regex(text)["has_alcohol"] is False


# --------------------------------------------------------------------------- 2. "Airport to Hotel" cab (CLM-0082, R9)

CAB_TO_HOTEL = (
    "Vendor: Quick Cabs\nBill Number: INV-49829\nBill Date: 20 Nov 2026\nService: Taxi ride\n"
    "Total Amount: Rs 1800\nRide Start Time: 23:30\nRoute: Airport to Hotel"
)


def test_cab_with_a_hotel_route_is_a_cab():
    ex = extract_bill_regex(CAB_TO_HOTEL)
    assert (ex["category"], ex["cab_route_tag"], ex["bill_time"]) == ("cab", "airport", "23:30")


@pytest.mark.parametrize("route", ["Pickup: Hotel Residency", "Drop: Grand Hotel", "To: Hotel Annex"])
def test_pickup_and_drop_lines_do_not_make_a_hotel(route):
    text = f"Quick Cabs\nTrip ID: T-1\nDate: 20/11/2026 23:30\n{route}\nFare: Rs 640"
    assert extract_bill_regex(text)["category"] == "cab"


def test_hotel_bills_are_still_hotels():
    text = "Hotel Grand\nInvoice No: H-77\nCheck-in: 18 Nov 2026\nCheck-out: 20 Nov 2026\nRoom charges\nTotal: Rs 4800"
    ex = extract_bill_regex(text)
    assert (ex["category"], ex["nights"]) == ("hotel", 2)


# --------------------------------------------------------------------------- 3. Several totals is R13, not R2 (CLM-0097..0100)

SEVERAL_TOTALS = (
    "Vendor: City Restaurant\nBill Number: INV-64496\nBill Date: 15 Nov 2026\nItem: Restaurant food\n"
    "Total Amount: Rs 1200\nSubtotal: Rs 1200\nTotal Amount: Rs 1500\nCorrected Payable Amount: Rs 1800"
)


def _claim(raw_text: str) -> dict:
    return {
        "claim_id": "CLM-0001",
        "bills": [{"bill_id": "BILL-00001", "raw_text": raw_text, "extracted": extract_bill_regex(raw_text)}],
    }


def test_several_totals_is_unclear_not_missing():
    claim = _claim(SEVERAL_TOTALS)
    assert claim["bills"][0]["extracted"]["amount_ambiguous"] is True
    assert r02_bill_fields.check(claim, db=None) is None
    assert r13_unclear_total.check(claim, db=None)["rule_id"] == "R13"


def test_a_bill_with_no_total_at_all_is_still_r2():
    claim = _claim("Vendor: City Restaurant\nBill Date: 15 Nov 2026\nItem: Restaurant food")
    hit = r02_bill_fields.check(claim, db=None)
    assert hit["rule_id"] == "R2" and "amount" in hit["reason"]
    assert r13_unclear_total.check(claim, db=None) is None


def test_an_unclear_total_does_not_hide_other_missing_fields():
    claim = _claim("Total Amount: Rs 1200\nTotal Amount: Rs 1500")
    claim["bills"][0]["extracted"].update(vendor=None, bill_date=None)
    hit = r02_bill_fields.check(claim, db=None)
    assert hit["rule_id"] == "R2" and "amount" not in hit["reason"] and "bill_date" in hit["reason"]
