"""Small helpers shared by the rule modules. No thresholds here: those live in thresholds.py."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, time


def hit(rule_id: str, decision: str, reason: str, bill_id: str | None = None) -> dict:
    """A rule hit, as every check() returns it."""
    return {"rule_id": rule_id, "decision": decision, "bill_id": bill_id, "reason": reason}


def bills(claim: dict) -> Iterator[tuple[dict, dict]]:
    """(bill, extracted) for every bill in the claim; tolerates missing or null blocks."""
    for bill in claim.get("bills") or []:
        if isinstance(bill, dict):
            yield bill, bill.get("extracted") or {}


def blank(value) -> bool:
    """None, or a string with nothing in it."""
    return value is None or (isinstance(value, str) and not value.strip())


def to_date(value) -> date | None:
    """ISO 'YYYY-MM-DD' -> date; anything else -> None (never raises)."""
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)) if not blank(value) else None
    except ValueError:
        return None


def to_time(value) -> time | None:
    """'HH:MM' -> time; anything else -> None (never raises)."""
    try:
        h, m = str(value).split(":")[:2]
        return time(int(h), int(m))
    except (ValueError, TypeError):
        return None


def to_amount(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def rs(amount: float) -> str:
    """Rs 1,140 / Rs 950.50: whole rupees without decimals, thousands separated."""
    return f"Rs {amount:,.0f}" if float(amount).is_integer() else f"Rs {amount:,.2f}"


def has_approval(claim: dict) -> bool:
    return not blank(claim.get("prior_approval_id"))
