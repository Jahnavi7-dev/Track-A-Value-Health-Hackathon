"""Claim endpoints. Each route parses the request, calls one service function and returns its result."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi import Path as PathParam
from fastapi.concurrency import run_in_threadpool

from src.api import deps, services, submission
from src.api.errors import RESPONSES, validation_error
from src.api.schemas import ClaimCreated, ClaimView, DecisionOut

router = APIRouter(tags=["claims"])

ClaimId = PathParam(..., examples=["CLM-0001"])


@router.post(
    "/claims",
    status_code=201,
    response_model=ClaimCreated,
    summary="Submit a claim with its bills",
    description=(
        "Body: `contracts/claim_submission.schema.json`, the claim form plus bills, each with `filename` and "
        "exactly one of `raw_text` or `pdf_base64`. The server assigns the claim and bill IDs, turns PDFs into "
        "text, extracts the fields (LLM, or regex fallback) and stores the claim. Duplicate bills are flagged, "
        "not rejected here: `/decide` rejects them under R5.\n\n"
        "Missing claim-form fields are allowed (the claim then gets NEEDS_INFO under R1). Wrong types or "
        "formats, unknown fields and unreadable files are **422**.\n\n"
        "With an LLM provider this call waits for extraction (rate-limited to `LLM_RPM` calls per minute)."
    ),
    responses={422: RESPONSES[422], 500: RESPONSES[500]},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": submission.SCHEMA_FOR_OPENAPI, "example": submission.EXAMPLE}},
        }
    },
)
async def create_claim(
    request: Request,
    db: Any = Depends(deps.get_db),
    extract: services.Extractor = Depends(deps.get_extractor),
):
    # The body is read raw and validated against the contract file itself, not a pydantic copy of it.
    try:
        body = await request.json()
    except ValueError:  # json.JSONDecodeError and UnicodeDecodeError are both ValueErrors
        raise validation_error("body", "request body is not valid JSON") from None
    submission.validate(body)
    # PDF reading and extraction block: keep them off the event loop.
    return await run_in_threadpool(services.create_claim, body, db, extract)


@router.post(
    "/claims/{claim_id}/decide",
    response_model=DecisionOut,
    summary="Decide a stored claim",
    description="Runs every policy rule and returns the decision, the single rule relied on (precedence in "
    "`contracts/interfaces.md` §4; APPROVE cites R0) and a one-line reason with the numbers. "
    "The decision and an audit record are stored together (actor `api`). Deciding again stores a "
    "new decision; `GET /claims/{claim_id}` shows the latest.",
    responses={404: RESPONSES[404], 500: RESPONSES[500]},
)
def decide_claim(
    claim_id: str = ClaimId,
    db: Any = Depends(deps.get_db),
    decide: services.Decider = Depends(deps.get_decider),
):
    return services.decide_and_store(claim_id, db, decide)


@router.get(
    "/claims/{claim_id}",
    response_model=ClaimView,
    summary="A claim and its latest decision",
    description="The stored claim (`contracts/claim.schema.json`, with extracted fields and duplicate flags) and "
    "its latest decision, or `null` if it hasn't been decided.",
    responses={404: RESPONSES[404]},
)
def get_claim(claim_id: str = ClaimId, db: Any = Depends(deps.get_db)):
    return {"claim": services.get_claim_or_404(db, claim_id), "decision": db.latest_decision(claim_id)}


@router.get(
    "/employees/{employee_id}/claims",
    response_model=list[dict[str, Any]],
    summary="An employee's claims in a date range",
    description="Current claims with a bill dated in `[start, end]`, plus past claims history in that range. "
    "Dates are `YYYY-MM-DD`; `end` must not be before `start`.",
    responses={422: RESPONSES[422]},
)
def employee_claims(
    employee_id: str = PathParam(..., pattern=r"^EMP-[0-9]{4}$", examples=["EMP-0101"]),
    start: date = Query(..., examples=["2026-11-01"]),
    end: date = Query(..., examples=["2026-11-30"]),
    db: Any = Depends(deps.get_db),
):
    if end < start:
        raise validation_error("end", "end is before start")
    return db.claims_by_employee(employee_id, start.isoformat(), end.isoformat())
