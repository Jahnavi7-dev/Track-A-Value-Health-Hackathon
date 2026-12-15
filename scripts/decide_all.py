"""Decide every stored claim and store each decision with its audit record (actor='batch').

    python scripts/decide_all.py          # make decide

contracts/interfaces.md §3: claims are decided in (submitted_on, claim_id) order with get_claim -> decide ->
save_decision, each decision and its audit row in one transaction. decide() only reads. Prints the decision
counts, and the accuracy against data/labels/all_labels.csv when it exists (a check of the stored decisions,
not an evaluation: docs/evaluation.md uses src/eval/evaluate.py).
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.db import queries  # noqa: E402
from src.engine.bound_db import BoundDB  # noqa: E402
from src.engine.decide import decide  # noqa: E402

LABELS = ROOT / "data" / "labels" / "all_labels.csv"


def input_hash(claim: dict) -> str:
    """sha256 of the claim JSON with sorted keys (contracts/interfaces.md §3), as the API computes it."""
    return hashlib.sha256(json.dumps(claim, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def main() -> int:
    try:
        conn = queries.get_connection(autocommit=True)
    except Exception as exc:  # noqa: BLE001 - tell the user what to do, not a traceback
        print(f"decide_all: cannot connect to the database ({type(exc).__name__}): run `make setup` first")
        return 1
    with conn:
        db = BoundDB(queries, conn)
        decisions = {}
        for claim_id in queries.list_claim_ids(conn):
            claim = db.get_claim(claim_id)
            decision = decide(claim, db)
            with conn.transaction():  # decision + audit row together
                db.save_decision(decision, decision["all_rule_hits"], input_hash(claim), "batch")
            decisions[claim_id] = decision

    counts = Counter(d["decision"] for d in decisions.values())
    print(f"decide_all: stored {len(decisions)} decisions (actor='batch'): {dict(sorted(counts.items()))}")
    if LABELS.exists():
        with LABELS.open(newline="", encoding="utf-8") as f:
            labels = {r["claim_id"]: r for r in csv.DictReader(f)}
        both = [c for c in decisions if c in labels]
        right = sum(decisions[c]["decision"] == labels[c]["decision"] for c in both)
        cited = sum(
            decisions[c]["decision"] == labels[c]["decision"] and decisions[c]["rule_id"] == labels[c]["rule_id"]
            for c in both
        )
        print(f"decide_all: matches all_labels.csv on {right}/{len(both)} decisions, {cited}/{len(both)} with the rule")
    return 0


if __name__ == "__main__":
    sys.exit(main())
