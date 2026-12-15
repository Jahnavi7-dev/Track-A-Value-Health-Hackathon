"""Expense Claim Checker API (contracts/interfaces.md §3).

Run:  uvicorn src.api.main:app      Docs: http://localhost:8000/docs

Errors are JSON {"error": ..., "detail": ...}: 422 bad input, 404 unknown claim, 503 database down,
500 anything unexpected (logged with the traceback; never sent to the client).
"""

from __future__ import annotations

import base64
import binascii
import functools
import hashlib
import json
import logging
import shutil
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Query, Request
from fastapi import Path as PathParam
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from jsonschema import Draft202012Validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.api import storage
from src.api.logging_setup import log_event, request_id_var, setup_logging
from src.api.middleware import HEADER as REQUEST_ID_HEADER
from src.api.middleware import RequestContextMiddleware
from src.api.schemas import ClaimCreated, ClaimView, DecisionOut, ErrorOut, HealthOut, VersionOut
from src.config import get_settings
from src.engine import decide as engine
from src.engine.bound_db import BoundDB
from src.extract.extract import extract_claim
from src.extract.pdf_text import PdfTextError, pdf_to_text

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"

logger = logging.getLogger("src.api")

try:
    setup_logging(get_settings().log_level)
except ValueError:  # a bad LLM_* setting must not stop the API from starting; it's logged by extraction
    setup_logging("INFO")

_SUBMISSION_SCHEMA = json.loads((CONTRACTS / "claim_submission.schema.json").read_text(encoding="utf-8"))
_SUBMISSION_VALIDATOR = Draft202012Validator(_SUBMISSION_SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)
_SUBMISSION_EXAMPLE = json.loads((CONTRACTS / "samples" / "submission_example.json").read_text(encoding="utf-8"))
_FORM_FIELDS = (
    "employee_id",
    "grade",
    "trip_purpose",
    "travel_start",
    "travel_end",
    "submitted_on",
    "prior_approval_id",
)

ERRORS = {
    404: {"model": ErrorOut, "description": "Unknown claim"},
    422: {"model": ErrorOut, "description": "Invalid request: wrong types or formats, unknown fields, bad file"},
    500: {"model": ErrorOut, "description": "Unexpected error (details are in the server log)"},
}

app = FastAPI(
    title="Expense Claim Checker",
    version="0.1.0",
    description=(
        "Reviews employee expense claims against the reimbursement policy. "
        "**The LLM extracts, the code decides:** bills are read into fields (LLM or regex fallback), "
        "then deterministic rules return APPROVE, REJECT or NEEDS_INFO with the rule relied on and a one-line reason.\n\n"
        "Typical flow: `POST /claims` → `POST /claims/{claim_id}/decide` → `GET /claims/{claim_id}`.\n\n"
        "Storage is in memory until the Postgres layer is merged (see `/health`)."
    ),
)
app.add_middleware(RequestContextMiddleware)  # X-Request-ID on every response, one access-log line per request


class ApiError(Exception):
    def __init__(self, status: int, error: str, detail: Any) -> None:
        self.status, self.error, self.detail = status, error, detail


# --------------------------------------------------------------------------- error handlers


def _error(status: int, error: str, detail: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": error, "detail": detail})


@app.exception_handler(ApiError)
async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
    log_event(logger, "request_error", status=exc.status, error=exc.error)
    return _error(exc.status, exc.error, exc.detail)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    detail = [
        {"loc": "/".join(str(p) for p in e.get("loc", ()) if p != "body") or "body", "message": e.get("msg", "")}
        for e in exc.errors()
    ]
    log_event(logger, "request_error", status=422, error="validation_error")
    return _error(422, "validation_error", detail)


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    names = {404: "not_found", 405: "method_not_allowed"}
    response = _error(exc.status_code, names.get(exc.status_code, "http_error"), exc.detail)
    response.headers.update(exc.headers or {})  # e.g. the Allow header a 405 must carry (RFC 9110)
    return response


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    # Starlette runs this handler outside the middleware, so the request ID comes from request.state.
    request_id = getattr(request.state, "request_id", "-")
    token = request_id_var.set(request_id)
    try:  # traceback: log only, never to the client
        log_event(
            logger, "unhandled_error", level=logging.ERROR, exc_info=exc, method=request.method, path=request.url.path
        )
    finally:
        request_id_var.reset(token)
    response = _error(
        500, "internal_error", f"Unexpected error (request ID {request_id}). The details are in the server log."
    )
    response.headers[REQUEST_ID_HEADER] = request_id
    return response


# --------------------------------------------------------------------------- helpers


@functools.lru_cache(maxsize=1)
def _git_sha() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    try:
        out = subprocess.run([git, "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=2)  # noqa: S603 (fixed args)
        return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else "unknown"
    except Exception:
        return "unknown"


def _ping_database(url: str) -> bool:
    try:
        import psycopg

        with psycopg.connect(url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception as exc:
        # never log the URL or the message: they can hold the password
        log_event(logger, "db_ping_failed", level=logging.WARNING, error=type(exc).__name__)
        return False


def _validate_submission(body: Any) -> None:
    """422 with every problem listed, in contract terms."""
    problems = []
    if isinstance(body, dict):  # clearer message than jsonschema's oneOf text for the common mistake
        for i, bill in enumerate(body.get("bills") or []):
            if isinstance(bill, dict):
                has = [k for k in ("raw_text", "pdf_base64") if k in bill]
                if len(has) != 1:
                    problems.append(
                        {
                            "loc": f"bills/{i}",
                            "message": "give exactly one of raw_text or pdf_base64" + (" (both given)" if has else ""),
                        }
                    )
    for e in sorted(_SUBMISSION_VALIDATOR.iter_errors(body), key=lambda e: list(e.absolute_path)):
        loc = "/".join(map(str, e.absolute_path)) or "body"
        if e.validator == "oneOf" and any(p["loc"] == loc for p in problems):
            continue  # already explained above
        problems.append({"loc": loc, "message": e.message})
    if problems:
        raise ApiError(422, "validation_error", problems)


def _bill_text(i: int, bill: dict) -> str:
    if "raw_text" in bill:
        return bill["raw_text"]
    try:
        data = base64.b64decode(bill["pdf_base64"], validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(
            422, "validation_error", [{"loc": f"bills/{i}/pdf_base64", "message": "not valid base64"}]
        ) from None
    try:
        return pdf_to_text(data)
    except PdfTextError as exc:
        raise ApiError(422, "validation_error", [{"loc": f"bills/{i}/pdf_base64", "message": str(exc)}]) from exc


def _create_claim(body: dict, db: BoundDB) -> dict:
    texts = [_bill_text(i, b) for i, b in enumerate(body["bills"])]  # 422 before anything is stored
    claim_id, bill_ids = db.new_ids(len(texts))
    claim = {f: body.get(f) for f in _FORM_FIELDS}  # missing form fields -> null (R1)
    claim["claim_id"] = claim_id
    claim["bills"] = [
        {"bill_id": bid, "source_file": b["filename"], "raw_text": text, "extracted": {}}
        for bid, b, text in zip(bill_ids, body["bills"], texts, strict=True)
    ]
    stored = db.insert_claim(extract_claim(claim))  # LLM or regex; never raises
    dups = [b["bill_id"] for b in stored["bills"] if b.get("is_duplicate")]
    log_event(logger, "claim_stored", claim_id=claim_id, bills=len(bill_ids), duplicates=dups)
    return {"claim_id": claim_id, "bill_ids": bill_ids}


def _claim_or_404(db: BoundDB, claim_id: str) -> dict:
    claim = db.get_claim(claim_id)
    if claim is None:
        raise ApiError(404, "not_found", f"Claim {claim_id} not found")
    return claim


# --------------------------------------------------------------------------- endpoints


@app.get(
    "/health",
    response_model=HealthOut,
    tags=["service"],
    summary="Service and database status",
    description="Pings the database with `SELECT 1` when `DATABASE_URL` is set and reports the result in `db`. "
    "Returns **503** only when the API cannot serve requests: the claims are stored in the database "
    "(`storage` is `postgres`) and it doesn't answer. With `storage` = `memory` the database isn't used, so a "
    "database that is down is reported (`db` = `down`) but the API is healthy (200).",
    responses={503: {"model": HealthOut, "description": "Claims are stored in the database and it is down"}},
)
def health():
    url = get_settings().database_url
    if not url:
        db = "not_configured"
    else:
        db = "ok" if _ping_database(url) else "down"
    if db != "ok" and storage.uses_database():
        return JSONResponse(status_code=503, content={"status": "error", "db": db, "storage": storage.BACKEND})
    return {"status": "ok", "db": db, "storage": storage.BACKEND}


@app.get(
    "/version",
    response_model=VersionOut,
    tags=["service"],
    summary="Commit SHA and model version",
    description="`commit_sha` comes from the `GIT_SHA` environment variable, else `git rev-parse --short HEAD`, "
    "else `unknown`. `model_version` is the rules version plus the extraction model.",
)
def version():
    return {"commit_sha": get_settings().git_sha or _git_sha(), "model_version": engine.MODEL_VERSION}


@app.post(
    "/claims",
    status_code=201,
    response_model=ClaimCreated,
    tags=["claims"],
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
    responses={422: ERRORS[422], 500: ERRORS[500]},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {k: v for k, v in _SUBMISSION_SCHEMA.items() if k != "$schema"},
                    "example": _SUBMISSION_EXAMPLE,
                }
            },
        }
    },
)
async def create_claim(request: Request, db: BoundDB = Depends(storage.get_db)):
    try:
        body = await request.json()
    except ValueError:  # json.JSONDecodeError and UnicodeDecodeError are both ValueErrors
        raise ApiError(
            422, "validation_error", [{"loc": "body", "message": "request body is not valid JSON"}]
        ) from None
    _validate_submission(body)
    return await run_in_threadpool(_create_claim, body, db)  # extraction blocks: keep it off the event loop


@app.post(
    "/claims/{claim_id}/decide",
    response_model=DecisionOut,
    tags=["claims"],
    summary="Decide a stored claim",
    description="Runs every policy rule and returns the decision, the single rule relied on (precedence in "
    "`contracts/interfaces.md` §4; APPROVE cites R0) and a one-line reason with the numbers. "
    "The decision and an audit record are stored together (actor `api`). Deciding again stores a "
    "new decision; `GET /claims/{claim_id}` shows the latest.",
    responses={404: ERRORS[404], 500: ERRORS[500]},
)
def decide_claim(claim_id: str = PathParam(..., examples=["CLM-0001"]), db: BoundDB = Depends(storage.get_db)):
    claim = _claim_or_404(db, claim_id)
    decision = engine.decide(claim, db)  # read-only
    input_hash = hashlib.sha256(json.dumps(claim, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    db.save_decision(decision, decision["all_rule_hits"], input_hash, "api")
    log_event(
        logger,
        "decision",
        claim_id=decision["claim_id"],
        decision=decision["decision"],
        rule_id=decision["rule_id"],
        model_version=decision["model_version"],
        all_rule_hits=decision["all_rule_hits"],
    )
    return decision


@app.get(
    "/claims/{claim_id}",
    response_model=ClaimView,
    tags=["claims"],
    summary="A claim and its latest decision",
    description="The stored claim (`contracts/claim.schema.json`, with extracted fields and duplicate flags) and "
    "its latest decision, or `null` if it hasn't been decided.",
    responses={404: ERRORS[404]},
)
def get_claim(claim_id: str = PathParam(..., examples=["CLM-0001"]), db: BoundDB = Depends(storage.get_db)):
    return {"claim": _claim_or_404(db, claim_id), "decision": db.latest_decision(claim_id)}


@app.get(
    "/employees/{employee_id}/claims",
    response_model=list[dict[str, Any]],
    tags=["claims"],
    summary="An employee's claims in a date range",
    description="Current claims with a bill dated in `[start, end]`, plus past claims history in that range. "
    "Dates are `YYYY-MM-DD`; `end` must not be before `start`.",
    responses={422: ERRORS[422]},
)
def employee_claims(
    employee_id: str = PathParam(..., pattern=r"^EMP-[0-9]{4}$", examples=["EMP-0101"]),
    start: date = Query(..., examples=["2026-11-01"]),
    end: date = Query(..., examples=["2026-11-30"]),
    db: BoundDB = Depends(storage.get_db),
):
    if end < start:
        raise ApiError(422, "validation_error", [{"loc": "end", "message": "end is before start"}])
    return db.claims_by_employee(employee_id, start.isoformat(), end.isoformat())
