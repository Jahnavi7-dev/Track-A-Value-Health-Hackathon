"""Regex bill extractor: the baseline extractor and the fallback for the LLM extractor.

extract_bill_regex(raw_text) returns exactly the "extracted" block of
contracts/claim.schema.json. It never raises: anything it cannot find is None
(amount_ambiguous is always a bool).
"""

from __future__ import annotations

import re
from datetime import date

# --------------------------------------------------------------------------- dates

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_NAME = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
# Named groups per format; day-first for dd/mm/yyyy, dd-mm-yyyy and dd.mm.yyyy.
_DATE_RE = re.compile(
    r"(?<!\d)(?:"
    r"(?P<iy>\d{4})-(?P<im>\d{1,2})-(?P<id>\d{1,2})"                      # 2026-11-03
    r"|(?P<nd>\d{1,2})[/.\-](?P<nm>\d{1,2})[/.\-](?P<ny>\d{4})"            # 03/11/2026, 03-11-2026
    r"|(?P<td>\d{1,2})(?:st|nd|rd|th)?[\s\-]+(?P<tm>" + _MONTH_NAME + r")\.?,?[\s\-]+(?P<ty>\d{4})"  # 3 Nov 2026
    r"|(?P<mm>" + _MONTH_NAME + r")\.?\s+(?P<md>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<my>\d{4})"          # Nov 3, 2026
    r")(?!\d)",
    re.IGNORECASE,
)


def _to_date(m: re.Match) -> date | None:
    g = m.groupdict()
    try:
        if g["iy"]:
            return date(int(g["iy"]), int(g["im"]), int(g["id"]))
        if g["ny"]:
            return date(int(g["ny"]), int(g["nm"]), int(g["nd"]))
        if g["ty"]:
            return date(int(g["ty"]), _MONTHS[g["tm"][:3].lower()], int(g["td"]))
        if g["my"]:
            return date(int(g["my"]), _MONTHS[g["mm"][:3].lower()], int(g["md"]))
    except (ValueError, KeyError):
        return None  # e.g. 31/02/2026
    return None


def _find_dates(text: str) -> list[tuple[int, date]]:
    """All valid dates with their start offsets, in text order."""
    out = []
    for m in _DATE_RE.finditer(text):
        d = _to_date(m)
        if d is not None:
            out.append((m.start(), d))
    return out


_CHECKIN_RE = re.compile(r"check[\s\-]*in", re.IGNORECASE)
_CHECKOUT_RE = re.compile(r"check[\s\-]*out", re.IGNORECASE)
_DATE_LABEL_RE = re.compile(r"\b(?:bill\s*|invoice\s*|inv\.?\s*)?date\b", re.IGNORECASE)


def _date_after(label_re: re.Pattern, text: str, dates: list[tuple[int, date]]) -> date | None:
    """First date that follows the label on the same line."""
    for lm in label_re.finditer(text):
        line_end = text.find("\n", lm.end())
        line_end = len(text) if line_end == -1 else line_end
        for pos, d in dates:
            if lm.end() <= pos < line_end:
                return d
    return None


def _bill_date(text: str, category: str | None, dates: list[tuple[int, date]]) -> date | None:
    if not dates:
        return None
    if category == "hotel":
        # A hotel invoice is dated at check-out; otherwise the latest date on it.
        return _date_after(_CHECKOUT_RE, text, dates) or max(d for _, d in dates)
    return _date_after(_DATE_LABEL_RE, text, dates) or dates[0][1]


# --------------------------------------------------------------------------- time

_TIME_RE = re.compile(
    r"(?<![\d:])(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)(?::[0-5]\d)?(?![\d:])\s*(?P<ap>[ap]\.?m\.?)?",
    re.IGNORECASE,
)


def _bill_time(text: str) -> str | None:
    m = _TIME_RE.search(text)
    if not m:
        return None
    hour, minute = int(m["h"]), int(m["m"])
    ap = (m["ap"] or "").lower().replace(".", "")
    if ap and not 1 <= hour <= 12:
        return None  # "15:30 pm" is not a valid 12-hour time
    if ap == "pm" and hour != 12:
        hour += 12
    elif ap == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}"


# --------------------------------------------------------------------------- amounts

# A number: Indian or western thousands separators, optional paise, not a percentage.
_NUMBER_RE = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d{1,2}))?(?![\d%]|\.\d)")
_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:₹|\brs\.?|\binr\b)\s*(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d{1,2}))?", re.IGNORECASE
)
_TOTAL_LINE_RE = re.compile(r"(?<!sub )(?<!sub-)\btotal\b", re.IGNORECASE)  # "subtotal" has no \b before "total"
_NOT_MONEY_LINE_RE = re.compile(r"\b(?:items?|qty|quantity|pax)\b", re.IGNORECASE)
_AMOUNT_LINE_RE = re.compile(r"\b(?:amount|amt|fare|net\s+payable|payable|paid)\b", re.IGNORECASE)


def _to_float(whole: str, frac: str | None) -> float:
    return float(whole.replace(",", "") + ("." + frac if frac else ""))


def _strip_dates_times(line: str) -> str:
    line = _DATE_RE.sub(" ", line)
    return _TIME_RE.sub(" ", line)


def _line_amount(line: str) -> float | None:
    """The last money-like number on a labelled line (dates, times, percentages ignored)."""
    nums = _NUMBER_RE.findall(_strip_dates_times(line))
    return _to_float(*nums[-1]) if nums else None


def _labelled_values(lines: list[str], label_re: re.Pattern) -> list[float]:
    values = []
    for line in lines:
        if label_re.search(line) and not _NOT_MONEY_LINE_RE.search(line):
            v = _line_amount(line)
            if v is not None:
                values.append(v)
    return values


def _amount(lines: list[str], text: str) -> tuple[float | None, bool]:
    """(amount, amount_ambiguous). Prefer total lines, then amount/fare lines, then currency marks."""
    for values in (
        _labelled_values(lines, _TOTAL_LINE_RE),
        _labelled_values(lines, _AMOUNT_LINE_RE),
        [_to_float(w, f) for w, f in _CURRENCY_AMOUNT_RE.findall(text)],
    ):
        distinct = sorted(set(values))
        if len(distinct) == 1:
            return distinct[0], False
        if len(distinct) > 1:
            return None, True  # two different candidate totals: can't tell which is payable
    return None, False


# --------------------------------------------------------------------------- other fields

_GSTIN_RE = re.compile(r"(?<![0-9A-Z])[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z](?![0-9A-Z])")

_BILL_NUMBER_RE = re.compile(
    r"^\s*(?:"
    r"bill\s*(?:no\.?|number|#)?"
    r"|invoice\s*(?:no\.?|number|#)?"
    r"|inv\.?\s*(?:no\.?)?"
    r"|receipt\s*(?:no\.?|number|#)?"
    r"|trip\s*id|booking\s*id|order\s*(?:no\.?|id)"
    r"|pnr\s*(?:no\.?)?"
    r"|no\."
    r")\s*[:#.\-]?\s*"
    r"(?P<num>(?=[A-Z0-9/\-]*\d)[A-Z0-9][A-Z0-9/\-]*)",
    re.IGNORECASE | re.MULTILINE,
)

# "night" alone is not a hotel signal (a cab bill may say "night ride"); "2 nights" is.
_HOTEL_RE = re.compile(
    r"\bhotel\b|check[\s\-]*in|check[\s\-]*out|\b\d+\s*nights?\b|\bnights\b|\broom\b|\blodge\b|\binn\b",
    re.IGNORECASE,
)
# Words case-insensitive; class codes upper-case only (so "sl"/"cc" in ordinary words don't count).
_TRAIN_RE = re.compile(r"(?i:\btrain\b|\bpnr\b|\bcoach\b|\birctc\b|\bberth\b)|\b(?:SL|1A|2A|3A)\b|\b[123]AC\b")
_CAB_RE = re.compile(r"\bcabs?\b|\btaxi\b|\bride\b|\btrip\b|\bfare\b|\bdriver\b|\bpick[\s\-]?up\b", re.IGNORECASE)
# Food words, plus words common in Indian restaurant names (the sample bills
# "Saravana Bhavan" and "Annapoorna" carry no other food word).
_MEAL_RE = re.compile(
    r"\b(?:meals?|food|restaurant|cafe|café|canteen|mess|dhaba|kitchen|bhavan|bhawan|annapoorna|"
    r"udupi|biryani|dosa|idli|thali|lunch|dinner|breakfast|snacks?|tea|coffee|juice|curry|"
    r"roti|naan|rice|veg|non[\s\-]?veg|tiffin|sweets?|bakery|pizza|burger)\b",
    re.IGNORECASE,
)

_ALCOHOL_RE = re.compile(r"\b(?:beer|wine|whisk(?:e)?y|vodka|rum|liquor)\b", re.IGNORECASE)
# A labelled field, as in "Alcohol: Yes" / "Alcoholic beverages - No".
_ALCOHOL_FIELD_RE = re.compile(
    r"\balcohol(?:ic)?(?:\s+(?:beverages?|drinks?))?\s*[:\-]\s*(?P<v>yes|y|true|no|n|false|nil|none)\b",
    re.IGNORECASE,
)
# Route and pickup/drop lines name places ("Airport to Hotel"), not the kind of bill.
_ROUTE_LINE_RE = re.compile(r"^\s*(?:route|pick[\s\-]?up|drop(?:[\s\-]?off)?|from|to)\b.*$", re.IGNORECASE | re.MULTILINE)

_NIGHTS_RE = re.compile(r"\b(\d{1,2})\s*nights?\b|\bnights?\s*[:\-]?\s*(\d{1,2})\b", re.IGNORECASE)

_TRAIN_CLASS_RE = re.compile(r"\b(SL|1A|2A|3A|CC|EC|[123]AC)\b")

_AIRPORT_RE = re.compile(r"\bairport\b|\bterminal\b|\bair\s*port\b", re.IGNORECASE)
_STATION_RE = re.compile(r"\brailway\b|\b(?:rly|railway|train)\s*(?:stn|station)\b|\bstation\b|\bjunction\b|\bjn\b", re.IGNORECASE)


def _category(text: str) -> str | None:
    # Order matters: a hotel bill may mention a trip; a train ticket shows a fare.
    # Route lines are left out of the hotel check: a cab "Airport to Hotel" is still a cab.
    if _HOTEL_RE.search(_ROUTE_LINE_RE.sub(" ", text)):
        return "hotel"
    if _TRAIN_RE.search(text):
        return "train"
    if _CAB_RE.search(text):
        return "cab"
    if _MEAL_RE.search(text):
        return "meal"
    return None


def _nights(text: str, dates: list[tuple[int, date]]) -> int | None:
    m = _NIGHTS_RE.search(text)
    if m:
        n = int(m.group(1) or m.group(2))
        return n if n >= 1 else None
    check_in = _date_after(_CHECKIN_RE, text, dates)
    check_out = _date_after(_CHECKOUT_RE, text, dates)
    if check_in and check_out and check_out > check_in:
        return (check_out - check_in).days
    return None


def _train_class(text: str) -> str | None:
    m = _TRAIN_CLASS_RE.search(text)
    if not m:
        return None
    cls = m.group(1).upper()
    return {"1AC": "1A", "2AC": "2A", "3AC": "3A"}.get(cls, cls)


def _cab_route_tag(text: str) -> str:
    if _AIRPORT_RE.search(text):
        return "airport"
    if _STATION_RE.search(text):
        return "railway_station"
    return "other"


# R15 (v1.1): currency markers. "Rs" only before an amount, so words like "Mrs" don't count.
_CURRENCY_MARKERS = (
    ("INR", re.compile(r"₹|\bINR\b|\bRs\.?(?=\s*\d)|\brupees?\b", re.IGNORECASE)),
    ("USD", re.compile(r"US\$|\$|\bUSD\b|\bdollars?\b", re.IGNORECASE)),
    ("EUR", re.compile(r"€|\bEUR\b|\beuros?\b", re.IGNORECASE)),
)


def _currency(text: str) -> str | None:
    """ISO code when the bill shows exactly one currency; None when it shows none or several (unclear).

    None counts as INR in the rules (contracts/claim.schema.json), so a bill without any marker is INR.
    """
    found = {code for code, pattern in _CURRENCY_MARKERS if pattern.search(text)}
    return found.pop() if len(found) == 1 else None


def _has_alcohol(text: str, category: str | None) -> bool | None:
    field = _ALCOHOL_FIELD_RE.search(text)
    if field:
        return field["v"].lower() in ("yes", "y", "true")
    if _ALCOHOL_RE.search(text):
        return True
    # Only a meal bill can be said to have no alcohol; elsewhere it's unknown (R7 treats null as false).
    return False if category == "meal" else None


def _empty() -> dict:
    return {
        "vendor": None,
        "bill_number": None,
        "bill_date": None,
        "bill_time": None,
        "amount": None,
        "amount_ambiguous": False,
        "category": None,
        "gst_number": None,
        "nights": None,
        "train_class": None,
        "cab_route_tag": None,
        "has_alcohol": None,
        "currency": None,
    }


# --------------------------------------------------------------------------- public

def extract_bill_regex(raw_text: str) -> dict:
    """Extract the claim.schema.json 'extracted' block from bill text. Never raises."""
    result = _empty()
    try:
        if not isinstance(raw_text, str) or not raw_text.strip():
            return result
        text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        lines = [ln.strip() for ln in text.split("\n")]
        non_empty = [ln for ln in lines if ln]

        category = _category(text)
        dates = _find_dates(text)
        bill_date = _bill_date(text, category, dates)
        amount, ambiguous = _amount(non_empty, text)
        bill_no = _BILL_NUMBER_RE.search(text)
        gstin = _GSTIN_RE.search(text.upper())

        result.update(
            vendor=non_empty[0] if non_empty else None,
            bill_number=bill_no["num"] if bill_no else None,
            bill_date=bill_date.isoformat() if bill_date else None,
            bill_time=_bill_time(text),
            amount=amount,
            amount_ambiguous=ambiguous,
            category=category,
            gst_number=gstin.group(0) if gstin else None,
            nights=_nights(text, dates) if category == "hotel" else None,
            train_class=_train_class(text) if category == "train" else None,
            cab_route_tag=_cab_route_tag(text) if category == "cab" else None,
            has_alcohol=_has_alcohol(text, category),
            currency=_currency(text),
        )
    except Exception:  # never raise on a bad bill: return what we have
        pass
    return result


__all__ = ["extract_bill_regex"]
