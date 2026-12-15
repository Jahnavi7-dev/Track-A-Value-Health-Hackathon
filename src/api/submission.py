"""POST /claims input: validation against contracts/claim_submission.schema.json, and bill text.

The contract file is the validator, and OpenAPI shows the same schema (SCHEMA_FOR_OPENAPI),
so the documentation, the validation and the contract cannot drift apart.
"""

from __future__ import annotations

import base64
import binascii
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from src.api.errors import ApiError, validation_error
from src.extract.pdf_text import PdfTextError, pdf_to_text

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"

SCHEMA: dict[str, Any] = json.loads((CONTRACTS / "claim_submission.schema.json").read_text(encoding="utf-8"))
SCHEMA_FOR_OPENAPI = {k: v for k, v in SCHEMA.items() if k != "$schema"}
EXAMPLE: dict[str, Any] = json.loads((CONTRACTS / "samples" / "submission_example.json").read_text(encoding="utf-8"))
FORM_FIELDS = (
    "employee_id",
    "grade",
    "trip_purpose",
    "travel_start",
    "travel_end",
    "submitted_on",
    "prior_approval_id",
    "manager_note",  # v1.1: needed when a bill is dated on a weekend (R14)
)

_VALIDATOR = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
_TEXT_FIELDS = ("raw_text", "pdf_base64")


def validate(body: Any) -> None:
    """Raise a 422 ApiError listing every problem, located by JSON path, if `body` breaks the contract.

    Missing or null claim-form fields are allowed by the schema on purpose: the claim is stored
    and rule R1 answers NEEDS_INFO.
    """
    problems = _text_field_problems(body)
    explained = {p["loc"] for p in problems}
    for error in sorted(_VALIDATOR.iter_errors(body), key=lambda e: list(e.absolute_path)):
        loc = "/".join(map(str, error.absolute_path)) or "body"
        if error.validator == "oneOf" and loc in explained:
            continue  # the oneOf message ("is valid under each of...") is replaced by a clearer one
        problems.append({"loc": loc, "message": error.message})
    if problems:
        raise ApiError(422, "validation_error", problems)


def _text_field_problems(body: Any) -> list[dict[str, str]]:
    """The most common mistake, a bill with neither or both text fields, in plain words."""
    if not isinstance(body, dict) or not isinstance(body.get("bills"), list):
        return []
    problems = []
    for i, bill in enumerate(body["bills"]):
        if isinstance(bill, dict):
            given = [k for k in _TEXT_FIELDS if k in bill]
            if len(given) != 1:
                both = " (both given)" if given else ""
                problems.append({"loc": f"bills/{i}", "message": f"give exactly one of raw_text or pdf_base64{both}"})
    return problems


def bill_text(index: int, bill: dict[str, Any]) -> str:
    """The text of one validated bill: raw_text as given, or the text of the base64 PDF (422 if unreadable)."""
    if "raw_text" in bill:
        return bill["raw_text"]
    loc = f"bills/{index}/pdf_base64"
    try:
        pdf = base64.b64decode(bill["pdf_base64"], validate=True)
    except (binascii.Error, ValueError):
        raise validation_error(loc, "not valid base64") from None
    try:
        return pdf_to_text(pdf)
    except PdfTextError as exc:
        raise validation_error(loc, str(exc)) from exc
