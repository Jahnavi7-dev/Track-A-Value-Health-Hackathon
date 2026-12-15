"""What the API does, without HTTP: plain functions the routes call with injected collaborators.

Each function receives what it needs (the storage `db`, the `extract` and `decide` functions,
the database `ping`) instead of importing them, so the routes stay thin and tests can pass
fakes through FastAPI's dependency overrides (src/api/deps.py) without patching modules.
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from src.api import storage, submission
from src.api.errors import ApiError
from src.api.logging_setup import log_event

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]

Extractor = Callable[[dict], dict]  # claim with empty `extracted` -> claim with fields filled
Decider = Callable[[dict, Any], dict]  # (claim, db) -> decision.schema.json; never writes
DbPing = Callable[[str], bool]  # DATABASE_URL -> answers SELECT 1?


# --------------------------------------------------------------------------- claims


def create_claim(body: dict[str, Any], db: Any, extract: Extractor) -> dict[str, Any]:
    """Store a validated submission: IDs, bill text, extraction, insert. Returns {claim_id, bill_ids}.

    Every bill is read (422 on an unreadable PDF) and extracted (possibly a slow LLM call) before an ID
    is assigned; then IDs and the insert happen in one short transaction.
    """
    texts = [submission.bill_text(i, bill) for i, bill in enumerate(body["bills"])]
    claim: dict[str, Any] = {field: body.get(field) for field in submission.FORM_FIELDS}  # missing -> None (R1)
    claim["claim_id"] = None
    claim["bills"] = [
        {"bill_id": None, "source_file": bill["filename"], "raw_text": text, "extracted": {}}
        for bill, text in zip(body["bills"], texts, strict=True)
    ]
    claim = extract(claim)  # LLM or regex fallback; never raises on a bad bill
    with storage.transaction(db):
        claim_id, bill_ids = db.new_ids(len(texts))
        claim["claim_id"] = claim_id
        for bill, bill_id in zip(claim["bills"], bill_ids, strict=True):
            bill["bill_id"] = bill_id
        stored = db.insert_claim(claim)
    duplicates = [b["bill_id"] for b in stored["bills"] if b.get("is_duplicate")]
    log_event(logger, "claim_stored", claim_id=claim_id, bills=len(bill_ids), duplicates=duplicates)
    return {"claim_id": claim_id, "bill_ids": bill_ids}


def get_claim_or_404(db: Any, claim_id: str) -> dict[str, Any]:
    claim = db.get_claim(claim_id)
    if claim is None:
        raise ApiError(404, "not_found", f"Claim {claim_id} not found")
    return claim


def input_hash(claim: dict[str, Any]) -> str:
    """sha256 of the claim JSON with sorted keys (contracts/interfaces.md §3): what the decision was based on."""
    return hashlib.sha256(json.dumps(claim, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def decide_and_store(claim_id: str, db: Any, decide: Decider) -> dict[str, Any]:
    """Decide a stored claim and save the decision with its audit record (actor 'api').

    decide() only reads; storing is this caller's job, so evaluation can never write.
    """
    claim = get_claim_or_404(db, claim_id)
    decision = decide(claim, db)
    with storage.transaction(db):  # decision + audit row commit together
        db.save_decision(decision, decision["all_rule_hits"], input_hash(claim), "api")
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


# --------------------------------------------------------------------------- service status


def health(database_url: str, uses_database: bool, backend: str, ping: DbPing) -> tuple[int, dict[str, str]]:
    """(HTTP status, body) for /health.

    The database is pinged whenever one is configured and reported in `db`. The API is only
    unhealthy (503) when it stores claims in that database and the database is not usable.
    """
    if not database_url:
        db = "not_configured"
    else:
        db = "ok" if ping(database_url) else "down"
    if db != "ok" and uses_database:
        return 503, {"status": "error", "db": db, "storage": backend}
    return 200, {"status": "ok", "db": db, "storage": backend}


def ping_database(url: str) -> bool:
    """True if PostgreSQL at `url` answers SELECT 1 within 2 seconds."""
    try:
        import psycopg  # imported here: only needed when a database is configured

        with psycopg.connect(url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception as exc:
        # never log the URL or the message: they can hold the password
        log_event(logger, "db_ping_failed", level=logging.WARNING, error=type(exc).__name__)
        return False


@functools.lru_cache(maxsize=1)
def git_sha_from_repo() -> str:
    """`git rev-parse --short HEAD`, or "unknown" without git or outside a checkout (e.g. in Docker)."""
    git = shutil.which("git")
    if git is None:
        return "unknown"
    try:
        out = subprocess.run(  # noqa: S603 (fixed arguments, no user input)
            [git, "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=2
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else "unknown"
