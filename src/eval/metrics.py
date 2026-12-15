"""Evaluation metrics. Pure functions over (expected, predicted) records; no I/O.

A record is a dict with at least "claim_id", "decision", "rule_id".
"""

from __future__ import annotations

from collections import Counter

DECISIONS = ("APPROVE", "REJECT", "NEEDS_INFO")


def _pairs(expected: dict[str, dict], predicted: dict[str, dict]) -> list[tuple[dict, dict]]:
    """(expected, predicted) for every labelled claim. A claim with no prediction counts as wrong."""
    missing = {"decision": None, "rule_id": None}
    return [(exp, predicted.get(cid, missing)) for cid, exp in expected.items()]


def decision_accuracy(expected: dict[str, dict], predicted: dict[str, dict]) -> float | None:
    """Share of labelled claims whose decision is right. None if there are no labels."""
    pairs = _pairs(expected, predicted)
    if not pairs:
        return None
    return sum(e["decision"] == p["decision"] for e, p in pairs) / len(pairs)


def rule_citation_accuracy(expected: dict[str, dict], predicted: dict[str, dict]) -> float | None:
    """Share of labelled claims whose decision AND cited rule are both right."""
    pairs = _pairs(expected, predicted)
    if not pairs:
        return None
    return sum(e["decision"] == p["decision"] and e["rule_id"] == p["rule_id"] for e, p in pairs) / len(pairs)


def confusion_matrix(expected: dict[str, dict], predicted: dict[str, dict],
                     labels: tuple[str, ...] = DECISIONS) -> dict[str, dict[str, int]]:
    """matrix[actual][predicted] = count. A prediction outside `labels` (or missing) goes to column "OTHER"."""
    matrix = {a: {p: 0 for p in (*labels, "OTHER")} for a in labels}
    for e, p in _pairs(expected, predicted):
        if e["decision"] not in matrix:
            continue  # a label outside the three decisions is a data error, not counted
        col = p["decision"] if p["decision"] in labels else "OTHER"
        matrix[e["decision"]][col] += 1
    return matrix


def per_class(expected: dict[str, dict], predicted: dict[str, dict],
              labels: tuple[str, ...] = DECISIONS) -> dict[str, dict]:
    """Precision, recall and support per decision. A metric with a zero denominator is None."""
    m = confusion_matrix(expected, predicted, labels)
    out = {}
    for c in labels:
        tp = m[c][c]
        predicted_c = sum(m[a][c] for a in labels)
        actual_c = sum(m[c].values())
        out[c] = {
            "precision": tp / predicted_c if predicted_c else None,
            "recall": tp / actual_c if actual_c else None,
            "support": actual_c,
        }
    return out


def grouped_accuracy(expected: dict[str, dict], predicted: dict[str, dict],
                     group_of: dict[str, str]) -> dict[str, dict]:
    """Decision accuracy per group (e.g. claim category). Claims without a group go to "unknown"."""
    totals, correct = Counter(), Counter()
    for cid, e in expected.items():
        g = group_of.get(cid) or "unknown"
        totals[g] += 1
        correct[g] += e["decision"] == predicted.get(cid, {}).get("decision")
    return {g: {"n": totals[g], "correct": correct[g], "accuracy": correct[g] / totals[g]} for g in sorted(totals)}


def errors(expected: dict[str, dict], predicted: dict[str, dict]) -> list[dict]:
    """Every claim where the decision or the rule is wrong, in claim_id order."""
    rows = []
    for cid in sorted(expected):
        e, p = expected[cid], predicted.get(cid, {})
        if e["decision"] != p.get("decision") or e["rule_id"] != p.get("rule_id"):
            rows.append({
                "claim_id": cid,
                "expected": e["decision"], "predicted": p.get("decision"),
                "expected_rule": e["rule_id"], "predicted_rule": p.get("rule_id"),
                "reason": p.get("reason", "(no prediction)"),
            })
    return rows
