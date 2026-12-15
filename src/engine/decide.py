"""Decision engine (Level 2): claim -> decision.schema.json.

decide() runs every rule, cites the first hit in the precedence order of contracts/interfaces.md §4,
and lists every hit in all_rule_hits. Nothing fired -> APPROVE citing R0.

decide() only READS. It never stores the decision: the caller does (the API with actor='api',
scripts/decide_all.py with actor='batch'; evaluate.py never stores). The rules get a read-only
view of the database that only exposes lookup functions, so a write can't happen by accident.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone

from src.config import get_settings
from src.engine import fake_db
from src.engine.bound_db import BoundDB
from src.extract.regex_extract import extract_bill_regex
from src.rules import r05_duplicate, r06_meal_cap
from src.rules._common import bills, rs, to_amount
from src.rules.precedence import APPROVE_RULE_ID, RULES_IN_PRECEDENCE

RULES_VERSION = "rules-v2"  # v2: R14-R16 (policy v1.1)
BASELINE_VERSION = "baseline-regex-v2"  # v2: single-bill rules now include R14-R16
REASON_MAX_LENGTH = 200  # decision.schema.json

# Cross-claim rules that need SQL; the baseline leaves them out.
SQL_RULES = (r05_duplicate, r06_meal_cap)
SINGLE_BILL_RULES = tuple(r for r in RULES_IN_PRECEDENCE if r not in SQL_RULES)

# The only database functions rules may call (contracts/interfaces.md §3, read functions).
READ_FUNCTIONS = frozenset({
    "find_duplicate_bill", "meal_total_for_day", "get_claim", "latest_decision",
    "list_claim_ids", "claims_by_employee",
})


def _model_version() -> str:
    """'rules-v2+<LLM_MODEL>' or 'rules-v2+regex' when LLM_PROVIDER=none."""
    try:
        s = get_settings()
    except ValueError:  # unknown provider: extraction falls back to regex
        return f"{RULES_VERSION}+regex"
    if s.llm_provider == "none":
        return f"{RULES_VERSION}+regex"
    from src.extract.extract import DEFAULT_MODELS  # same default the extractor uses
    return f"{RULES_VERSION}+{s.llm_model or DEFAULT_MODELS[s.llm_provider]}"


MODEL_VERSION: str = _model_version()


class ReadOnlyDB:
    """Exposes only READ_FUNCTIONS of a BoundDB; anything else raises."""

    def __init__(self, db: BoundDB) -> None:
        self._db = db

    def __getattr__(self, name: str):
        if name not in READ_FUNCTIONS:
            raise PermissionError(f"decide() is read-only: rules may not call db.{name}")
        return getattr(self._db, name)


def _resolve_db(claim: dict, conn_or_db) -> tuple[dict, ReadOnlyDB]:
    """(claim to evaluate, read-only db) for whatever the caller passed.

    - BoundDB                  -> used as is
    - fake_db.FakeConnection   -> wrapped with fake_db
    - None                     -> "no DB" mode (contracts §3): a throwaway in-memory fake db holding only
                                  this claim, so in-claim duplicates and the claim's own meal total still work
    - anything else            -> a real connection for Member 1's src/db/queries.py
    """
    if isinstance(conn_or_db, BoundDB):
        return claim, ReadOnlyDB(conn_or_db)
    if isinstance(conn_or_db, fake_db.FakeConnection):
        return claim, ReadOnlyDB(BoundDB(fake_db, conn_or_db))
    if conn_or_db is None:
        scratch = BoundDB(fake_db, fake_db.get_connection())
        return scratch.insert_claim(claim), ReadOnlyDB(scratch)
    from src.db import queries  # Member 1's module; only needed with a real connection
    return claim, ReadOnlyDB(BoundDB(queries, conn_or_db))


def _approve_reason(claim: dict, n_rules: int) -> str:
    amounts = [a for _, ex in bills(claim) if (a := to_amount(ex.get("amount"))) is not None]
    n_bills = sum(1 for _ in bills(claim))
    total = f", total {rs(sum(amounts))}" if amounts else ""
    return f"All {n_rules} rules passed for {n_bills} bill{'s' if n_bills != 1 else ''}{total} ({APPROVE_RULE_ID})."


def _one_line(reason: str) -> str:
    line = " ".join(str(reason).split())
    return line if len(line) <= REASON_MAX_LENGTH else line[: REASON_MAX_LENGTH - 1] + "…"


def _run(claim: dict, rules, db, model_version: str) -> dict:
    hits = [h for rule in rules if (h := rule.check(claim, db))]  # rules are already in precedence order
    if hits:
        top = hits[0]
        decision, rule_id, bill_id, reason = top["decision"], top["rule_id"], top.get("bill_id"), top["reason"]
    else:
        decision, rule_id, bill_id, reason = "APPROVE", APPROVE_RULE_ID, None, _approve_reason(claim, len(rules))
    return {
        "claim_id": claim.get("claim_id"),
        "decision": decision,
        "rule_id": rule_id,
        "reason": _one_line(reason),
        "bill_id": bill_id,
        "all_rule_hits": [h["rule_id"] for h in hits],
        "model_version": model_version,
        "decided_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def decide(claim: dict, conn=None) -> dict:
    """Claim (claim.schema.json, 'extracted' filled) -> decision.schema.json. Read-only.

    `conn` may be a BoundDB, a fake_db.FakeConnection, a real DB connection, or None (no-DB mode).
    """
    claim, db = _resolve_db(claim, conn)
    return _run(claim, RULES_IN_PRECEDENCE, db, MODEL_VERSION)


def baseline_decide(claim: dict) -> dict:
    """The baseline: regex extraction from raw_text + single-bill rules only (no R5, no R6). No DB."""
    c = copy.deepcopy(claim)
    for bill, _ in bills(c):
        bill["extracted"] = extract_bill_regex(bill.get("raw_text") or "")
    return _run(c, SINGLE_BILL_RULES, None, BASELINE_VERSION)


__all__ = ["decide", "baseline_decide", "MODEL_VERSION"]
