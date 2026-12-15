"""Tests for the regex bill extractor (baseline + LLM fallback)."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from src.extract.regex_extract import extract_bill_regex

ROOT = Path(__file__).resolve().parent.parent
CLAIM_SCHEMA = json.loads((ROOT / "contracts" / "claim.schema.json").read_text(encoding="utf-8"))
EXTRACTED_SCHEMA = CLAIM_SCHEMA["properties"]["bills"]["items"]["properties"]["extracted"]
EXTRACTED_KEYS = set(EXTRACTED_SCHEMA["properties"])


# --------------------------------------------------------------------------- contract

def test_contract_samples_match_exactly(mock_claim):
    """Every bill in contracts/samples gives exactly its 'extracted' block.

    The samples predate v1.1 and have no `currency` key; missing means INR, so the extractor may say
    INR (a "Rs" / "₹" marker) or null (no marker) there, and every other field must match exactly.
    """
    for bill in mock_claim["bills"]:
        got = extract_bill_regex(bill["raw_text"])
        expected = bill["extracted"]
        if "currency" not in expected:
            assert got.pop("currency") in (None, "INR"), bill["bill_id"]
        assert got == expected, bill["bill_id"]


@pytest.mark.parametrize("text", [
    "Saravana Bhavan\nBill No: SB-4471\nDate: 03/11/2026 13:20\nTOTAL 567.00",
    "",
    "???",
    "TOTAL 100\nTotal 200",
])
def test_output_has_exactly_the_schema_keys_and_validates(text):
    out = extract_bill_regex(text)
    assert set(out) == EXTRACTED_KEYS
    validator = Draft202012Validator(EXTRACTED_SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
    errors = [e.message for e in validator.iter_errors(out)]
    assert errors == []


@pytest.mark.parametrize("bad", [None, 42, b"bytes", "", "   \n \n", "\x00\x01garbage", "1/1/1", "Total Rs ,,,"])
def test_never_raises_and_returns_nulls(bad):
    out = extract_bill_regex(bad)
    assert set(out) == EXTRACTED_KEYS
    assert out["amount_ambiguous"] in (True, False)


# --------------------------------------------------------------------------- one test per field

def test_vendor_is_first_non_empty_line():
    assert extract_bill_regex("\n\n  Cafe Niloufer  \nBill 7781\nAmount 310")["vendor"] == "Cafe Niloufer"
    assert extract_bill_regex("   \n")["vendor"] is None


@pytest.mark.parametrize("text, expected", [
    ("Bill No: SB-4471", "SB-4471"),
    ("Bill 7781", "7781"),
    ("Inv: PB-221", "PB-221"),
    ("Invoice HV/2026/339", "HV/2026/339"),
    ("Invoice No. INV-88", "INV-88"),
    ("Trip ID QR-88812", "QR-88812"),
    ("No. A-1190", "A-1190"),
    ("PNR 4521378890", "4521378890"),
    ("Bill Date: 03/11/2026", None),  # a label followed by a word is not a bill number
    ("Thank you", None),
])
def test_bill_number(text, expected):
    assert extract_bill_regex(text)["bill_number"] == expected


@pytest.mark.parametrize("text, expected", [
    ("Date: 03/11/2026", "2026-11-03"),   # day-first for slashes
    ("05-11-2026 20:45", "2026-11-05"),
    ("3 Nov 2026", "2026-11-03"),
    ("08 Nov 2026, 15:30", "2026-11-08"),
    ("2026-11-03", "2026-11-03"),
    ("Nov 3, 2026", "2026-11-03"),
    ("14.11.2026", "2026-11-14"),
    ("31/02/2026", None),                 # not a real date
    ("no date here", None),
])
def test_bill_date_formats(text, expected):
    assert extract_bill_regex(text)["bill_date"] == expected


def test_bill_date_prefers_labelled_date_and_hotel_checkout():
    assert extract_bill_regex("Printed 01/12/2026\nBill Date: 03/11/2026")["bill_date"] == "2026-11-03"
    hotel = "Lake Hotel\nCheck-in 10/11/2026 Check-out 12/11/2026\nTotal 8000"
    assert extract_bill_regex(hotel)["bill_date"] == "2026-11-12"


@pytest.mark.parametrize("text, expected", [
    ("03/11/2026 13:20", "13:20"),
    ("Time 9:05", "09:05"),
    ("09:10 PM", "21:10"),
    ("12:15 am", "00:15"),
    ("25:61", None),
    ("no time", None),
])
def test_bill_time(text, expected):
    assert extract_bill_regex(text)["bill_time"] == expected


@pytest.mark.parametrize("text, expected", [
    ("TOTAL  567.00", 567.0),
    ("Total Rs 640", 640.0),
    ("Paid ₹540.00", 540.0),
    ("₹540.00", 540.0),
    ("INR 540/-", 540.0),
    ("Amount 310", 310.0),
    ("Fare 420", 420.0),
    ("Grand Total Rs 1,140.50", 1140.5),
    ("Meals x2  540.00\nGST 5%  27.00\nTOTAL  567.00", 567.0),   # prefer the total line
    ("Subtotal 540\nTotal 567", 567.0),                          # subtotal is not a total
    ("2 nights @ 5200\nTotal 10400", 10400.0),
    ("nothing to pay", None),
])
def test_amount(text, expected):
    out = extract_bill_regex(text)
    assert out["amount"] == expected
    assert out["amount_ambiguous"] is False


@pytest.mark.parametrize("text", [
    "TOTAL 540\nTOTAL 580",                      # total written twice with different values
    "Total Rs 640\nTotal (corrected) Rs 600",
])
def test_amount_ambiguous_when_two_different_totals(text):
    out = extract_bill_regex(text)
    assert out["amount_ambiguous"] is True
    assert out["amount"] is None


def test_same_total_twice_is_not_ambiguous():
    out = extract_bill_regex("TOTAL 567.00\nTotal Rs 567")
    assert out["amount"] == 567.0 and out["amount_ambiguous"] is False


@pytest.mark.parametrize("text, expected", [
    ("Harbour View Hotel\nCheck-in 10/11/2026", "hotel"),
    ("Stay 2 nights", "hotel"),
    ("Express 12627\nPNR 4521378890\nCoach B2", "train"),
    ("Train ticket, class 3A", "train"),
    ("QuickRide Cabs\nFare 420", "cab"),
    ("City Taxi, night ride", "cab"),
    ("Paradise Biryani\nTotal Rs 640", "meal"),
    ("Annapoorna\nTotal 380", "meal"),
    ("Office Supplies Ltd\nTotal 300", None),
])
def test_category(text, expected):
    assert extract_bill_regex(text)["category"] == expected


@pytest.mark.parametrize("text, expected", [
    ("GSTIN 29ABCDE1234F1Z5", "29ABCDE1234F1Z5"),
    ("gstin: 27aaach1234k1z2", "27AAACH1234K1Z2"),
    ("GSTIN 29ABCDE1234F1Y5", None),     # 14th character must be Z
    ("GSTIN 29ABCDE1234F1Z", None),      # too short
])
def test_gst_number(text, expected):
    assert extract_bill_regex(text)["gst_number"] == expected


@pytest.mark.parametrize("text, expected", [
    ("Harbour View Hotel\n2 nights @ 5200", 2),
    ("Lake Hotel\nNights: 3", 3),
    ("Lake Hotel\nCheck-in 10/11/2026 Check-out 13/11/2026", 3),  # from the dates
    ("Lake Hotel\nTotal 3000", None),
    ("City Taxi\nnight ride", None),                              # not a hotel
])
def test_nights(text, expected):
    assert extract_bill_regex(text)["nights"] == expected


@pytest.mark.parametrize("text, expected", [
    ("Train ticket\nClass: 3A", "3A"),
    ("PNR 4521378890\nClass SL", "SL"),
    ("Train\nClass 2AC", "2A"),
    ("Train\nChair Car CC", "CC"),
    ("Train ticket", None),
    ("Cafe\nCC 1234", None),  # class codes only on train bills
])
def test_train_class(text, expected):
    assert extract_bill_regex(text)["train_class"] == expected


@pytest.mark.parametrize("text, expected", [
    ("City Cabs\nHotel Grand -> Airport T2\nFare 900", "hotel"),  # mentions a hotel: hotel wins
    ("City Cabs\nMG Road -> Airport\nFare 900", "airport"),
    ("City Cabs\nMG Road -> Central Railway Station\nFare 300", "railway_station"),
    ("QuickRide Cabs\nT Nagar -> Guindy\nFare 420", "other"),
    ("Paradise Biryani\nTotal 640", None),  # not a cab
])
def test_cab_route_tag(text, expected):
    out = extract_bill_regex(text)
    if expected == "hotel":
        assert out["category"] == "hotel" and out["cab_route_tag"] is None
    else:
        assert out["cab_route_tag"] == expected


@pytest.mark.parametrize("text, expected", [
    ("Bar & Grill\nBeer x2 400\nTotal 400", True),
    ("Restaurant\nWhiskey 600", True),
    ("Cafe\nRumali roti 80\nTotal 80", False),   # "rum" only as a whole word
    ("Paradise Biryani\nTotal 640", False),       # meal without alcohol words
    ("QuickRide Cabs\nFare 420", None),           # not a meal: unknown
])
def test_has_alcohol(text, expected):
    assert extract_bill_regex(text)["has_alcohol"] is expected
