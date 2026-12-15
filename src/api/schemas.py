"""Response models for the API (they document /docs and filter responses).

The POST /claims request body is validated against contracts/claim_submission.schema.json directly
(see main.py), so the contract is the single source of truth for input.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthOut(BaseModel):
    status: Literal["ok", "error"] = Field(
        description='"error" (with HTTP 503) when claims are stored in the database and it is unavailable'
    )
    db: Literal["ok", "down", "not_configured"] = Field(description="Result of SELECT 1 on DATABASE_URL")
    storage: str = Field(description='Where claims are stored: "memory" until the Postgres layer is merged')


class VersionOut(BaseModel):
    commit_sha: str = Field(description='GIT_SHA env, else `git rev-parse --short HEAD`, else "unknown"')
    model_version: str = Field(description='e.g. "rules-v1+gemini-3.5-flash-lite" or "rules-v1+regex"')


class ClaimCreated(BaseModel):
    claim_id: str = Field(examples=["CLM-0001"])
    bill_ids: list[str] = Field(examples=[["BILL-00001"]])


class DecisionOut(BaseModel):
    """contracts/decision.schema.json"""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "claim_id": "CLM-0001",
                    "decision": "APPROVE",
                    "rule_id": "R0",
                    "reason": "All 13 rules passed for 1 bill, total Rs 567 (R0).",
                    "bill_id": None,
                    "all_rule_hits": [],
                    "model_version": "rules-v1+regex",
                    "decided_at": "2026-12-15T10:00:00+00:00",
                }
            ]
        }
    )

    claim_id: str
    decision: Literal["APPROVE", "REJECT", "NEEDS_INFO"]
    rule_id: str = Field(description="The single rule relied on; R0 for every APPROVE")
    reason: str = Field(description="One line with the numbers")
    bill_id: str | None = Field(default=None, description="Bill that triggered the decision, if any")
    all_rule_hits: list[str] = Field(default_factory=list, description="Every rule that fired, in precedence order")
    model_version: str
    decided_at: str


class ClaimView(BaseModel):
    claim: dict[str, Any] = Field(description="contracts/claim.schema.json, with extracted fields and duplicate flags")
    decision: DecisionOut | None = Field(description="Latest decision, or null if the claim hasn't been decided")


class ErrorOut(BaseModel):
    error: str = Field(examples=["not_found"])
    detail: Any = Field(examples=["Claim CLM-0042 not found"])
