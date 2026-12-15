"""Evaluate a system on a labelled split.

    python -m src.eval.evaluate --split dev|test|samples [--system main|baseline|always_approve]
                                [--extract cached|fresh] [--confirm-final]

- samples: contracts/samples/mock_*.json + expected_decisions.csv
- dev/test: data/labels/<split>_labels.csv, claims from data/claims/<claim_id>.json
- main: extraction (cached: keep existing 'extracted' blocks, extract only empty ones, cache first;
  fresh: clear every block and re-extract with the configured provider) -> decide()
- baseline: baseline_decide() (does its own regex extraction; --extract doesn't apply)
- always_approve: APPROVE / R0 for every claim (sanity line)

Writes reports/eval_<split>_<system>.md, and for --split test --system main also
predictions/test_predictions.csv (claim_id,decision,rule_id).

Never writes to the database: claims go into an in-memory fake database (src/engine/fake_db.py), which
decide() only reads. (When Member 1's Postgres layer is merged, the contract has evaluate read claims
with get_claim instead; the "never writes" rule stays.)
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import logging
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.config import get_settings
from src.engine import fake_db
from src.engine.bound_db import BoundDB
from src.engine.decide import BASELINE_VERSION, MODEL_VERSION, baseline_decide, decide
from src.eval import metrics
from src.extract import extract as extract_mod
from src.extract.regex_extract import extract_bill_regex

ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "contracts" / "samples"
CLAIMS_DIR = ROOT / "data" / "claims"
LABELS_DIR = ROOT / "data" / "labels"
REPORTS_DIR = ROOT / "reports"
PREDICTIONS_FILE = ROOT / "predictions" / "test_predictions.csv"

SYSTEMS = ("main", "baseline", "always_approve")
SPLITS = ("samples", "dev", "test")
EXIT_OK, EXIT_NO_DATA, EXIT_NEEDS_CONFIRM = 0, 2, 3

logger = logging.getLogger(__name__)


class DataError(Exception):
    """Missing or unreadable evaluation data; the message says what to do."""


def _rel(path: Path) -> str:
    """Path relative to the repo for messages; the full path if it's outside the repo."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


# --------------------------------------------------------------------------- loading

def _read_labels(path: Path) -> dict[str, dict]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if rows and not {"claim_id", "decision", "rule_id"} <= set(rows[0]):
        raise DataError(f"{_rel(path)} must have columns claim_id,decision,rule_id")
    return {r["claim_id"]: {"claim_id": r["claim_id"], "decision": r["decision"], "rule_id": r["rule_id"]} for r in rows}


def load(split: str) -> tuple[list[dict], dict[str, dict]]:
    """(every claim to load into the database, labels for the split)."""
    if split == "samples":
        claims = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(SAMPLES_DIR.glob("mock_*.json"))]
        return claims, _read_labels(SAMPLES_DIR / "expected_decisions.csv")

    labels_path = LABELS_DIR / f"{split}_labels.csv"
    if not labels_path.exists():
        hint = (" Under Version O there are no test labels: the organisers score the test set; use "
                "scripts/predict.py for the predictions file." if split == "test" else "")
        raise DataError(
            f"{_rel(labels_path)} not found: the {split} data doesn't exist yet. Member 1 creates it "
            f"(Version T: scripts/generate_claims.py + split.py; Version O: scripts/import_provided.py).{hint} "
            f"Meanwhile use --split samples."
        )
    labels = _read_labels(labels_path)
    # Load every claim file (not only this split's): the real database holds them all, and cross-claim
    # rules (duplicates, meal cap) must see them. Reading test claim *inputs* is allowed; only test labels are sealed.
    claims = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CLAIMS_DIR.glob("*.json"))]
    missing = sorted(set(labels) - {c.get("claim_id") for c in claims})
    if missing:
        shown = ", ".join(missing[:10]) + (f" (+{len(missing) - 10} more)" if len(missing) > 10 else "")
        raise DataError(f"{len(missing)} labelled claim(s) have no file in {_rel(CLAIMS_DIR)}: {shown}")
    return claims, labels


# --------------------------------------------------------------------------- extraction (main system)

def _has_block(extracted) -> bool:
    return isinstance(extracted, dict) and any(v is not None for k, v in extracted.items() if k != "amount_ambiguous")


class _FallbackCatcher(logging.Handler):
    """Collects the bill hashes the extractor logged an 'extraction_fallback' for."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.shas: set[str] = set()

    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if msg.startswith("extraction_fallback") and "sha=" in msg:
            self.shas.add(msg.split("sha=", 1)[1].split()[0])


def extract_for_eval(claims: list[dict], mode: str) -> tuple[list[dict], Counter]:
    """Claims with every 'extracted' block filled, and where each bill's block came from."""
    claims = copy.deepcopy(claims)
    todo = []  # (claim index, bill index) of blocks to extract
    sources: Counter = Counter()
    for ci, c in enumerate(claims):
        for bi, b in enumerate(c.get("bills") or []):
            if mode == "fresh" or not _has_block(b.get("extracted")):
                b["extracted"] = {}
                todo.append((ci, bi))
            else:
                sources["existing block"] += 1
    if not todo:
        return claims, sources

    try:
        provider = get_settings().llm_provider
    except ValueError:
        provider = "invalid"
    catcher = _FallbackCatcher()
    ex_logger = logging.getLogger(extract_mod.__name__)
    ex_logger.addHandler(catcher)
    try:
        # One flat batch so all bills share the thread pool and the rate limiter.
        batch = [{"claim_id": f"tmp-{ci}-{bi}", "bills": [claims[ci]["bills"][bi]]} for ci, bi in todo]
        done = extract_mod.extract_claims(batch)
    finally:
        ex_logger.removeHandler(catcher)
    for (ci, bi), d in zip(todo, done):
        bill = claims[ci]["bills"][bi]
        bill["extracted"] = d["bills"][0]["extracted"]
        sha = hashlib.sha256((bill.get("raw_text") or "").encode("utf-8")).hexdigest()[:12]
        if provider == "none":
            sources["regex (LLM_PROVIDER=none)"] += 1
        elif sha in catcher.shas:
            sources["regex fallback"] += 1
        else:
            sources["LLM (incl. cache hits)"] += 1
    return claims, sources


# --------------------------------------------------------------------------- systems

def _order(c: dict) -> tuple:
    return (c.get("submitted_on") or "", c.get("claim_id") or "")


def run_system(system: str, claims: list[dict], labels: dict[str, dict], extract_mode: str) -> tuple[dict, Counter, str]:
    """(predictions by claim_id for the labelled claims, extraction sources, model_version)."""
    by_id = {c["claim_id"]: c for c in claims}
    if system == "always_approve":
        preds = {cid: {"claim_id": cid, "decision": "APPROVE", "rule_id": "R0",
                       "reason": "Always APPROVE (sanity line)."} for cid in labels}
        return preds, Counter({"not used": sum(len(by_id[c].get("bills") or []) for c in labels)}), "always-approve"
    if system == "baseline":
        preds = {cid: baseline_decide(by_id[cid]) for cid in labels}
        return preds, Counter({"regex (inside baseline)": sum(len(by_id[c].get("bills") or []) for c in labels)}), BASELINE_VERSION

    extracted, sources = extract_for_eval(claims, extract_mode)
    db = BoundDB(fake_db, fake_db.get_connection())  # in-memory; decide() only reads it
    for c in sorted(extracted, key=_order):
        db.insert_claim(c)
    preds = {cid: decide(db.get_claim(cid), db) for cid in labels}
    return preds, sources, MODEL_VERSION


def claim_categories(claims: list[dict], labels: dict[str, dict]) -> dict[str, str]:
    """Category per labelled claim, from regex extraction of the bill text: the same for every system.

    One category -> that; several -> "mixed"; none found -> "unknown".
    """
    by_id = {c["claim_id"]: c for c in claims}
    out = {}
    for cid in labels:
        cats = {extract_bill_regex(b.get("raw_text") or "")["category"] for b in by_id[cid].get("bills") or []}
        cats.discard(None)
        out[cid] = cats.pop() if len(cats) == 1 else ("mixed" if cats else "unknown")
    return out


# --------------------------------------------------------------------------- report

def _pct(x: float | None, num: int | None = None, den: int | None = None) -> str:
    if x is None:
        return "–"
    return f"{x:.1%}" + (f" ({num}/{den})" if den is not None else "")


def _cell(v) -> str:
    return "–" if v is None else str(v).replace("|", "\\|").replace("\n", " ")


def render(split: str, system: str, extract_mode: str, model_version: str, labels: dict, preds: dict,
           categories: dict, sources: Counter, seconds: float) -> str:
    n = len(labels)
    acc = metrics.decision_accuracy(labels, preds)
    cite = metrics.rule_citation_accuracy(labels, preds)
    n_acc = sum(labels[c]["decision"] == preds.get(c, {}).get("decision") for c in labels)
    n_cite = sum(labels[c]["decision"] == preds.get(c, {}).get("decision")
                 and labels[c]["rule_id"] == preds.get(c, {}).get("rule_id") for c in labels)
    lines = [
        f"# Evaluation: split={split}, system={system}",
        "",
        f"- Claims: {n} · model_version: `{model_version}` · extraction: "
        f"{extract_mode if system == 'main' else 'n/a'} · run: {datetime.now(timezone.utc).isoformat(timespec='seconds')} "
        f"· {seconds:.1f} s",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Decision accuracy | {_pct(acc, n_acc, n)} |",
        f"| Rule-citation accuracy (decision and rule) | {_pct(cite, n_cite, n)} |",
        "",
        "## Per class",
        "",
        "| Decision | Precision | Recall | Support |",
        "|---|---|---|---|",
    ]
    for c, v in metrics.per_class(labels, preds).items():
        lines.append(f"| {c} | {_pct(v['precision'])} | {_pct(v['recall'])} | {v['support']} |")

    cm = metrics.confusion_matrix(labels, preds)
    show_other = any(row["OTHER"] for row in cm.values())
    cols = [*metrics.DECISIONS, *(["OTHER"] if show_other else [])]
    lines += ["", "## Confusion matrix (rows: expected, columns: predicted)", "",
              "| Expected \\ Predicted | " + " | ".join(cols) + " |",
              "|---|" + "---|" * len(cols)]
    for a in metrics.DECISIONS:
        lines.append(f"| {a} | " + " | ".join(str(cm[a][p]) for p in cols) + " |")

    lines += ["", "## Accuracy by category", "", "| Category | Accuracy | n |", "|---|---|---|"]
    for g, v in metrics.grouped_accuracy(labels, preds, categories).items():
        lines.append(f"| {g} | {_pct(v['accuracy'], v['correct'], v['n'])} | {v['n']} |")

    lines += ["", "## Extraction source (bills)", "", "| Source | Bills |", "|---|---|"]
    for s, k in sorted(sources.items()):
        lines.append(f"| {s} | {k} |")

    errs = metrics.errors(labels, preds)
    lines += ["", f"## Errors ({len(errs)})", ""]
    if errs:
        lines += ["| claim_id | expected | predicted | expected rule | predicted rule | reason |",
                  "|---|---|---|---|---|---|"]
        for e in errs:
            lines.append("| " + " | ".join(_cell(e[k]) for k in
                         ("claim_id", "expected", "predicted", "expected_rule", "predicted_rule", "reason")) + " |")
    else:
        lines.append("None: every decision and cited rule is correct.")
    return "\n".join(lines) + "\n"


def write_predictions(preds: dict, path: Path | None = None) -> None:
    path = path or PREDICTIONS_FILE  # looked up at call time, not fixed when the function is defined
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "decision", "rule_id"])
        for cid in sorted(preds):
            w.writerow([cid, preds[cid]["decision"], preds[cid]["rule_id"]])


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.eval.evaluate", description="Evaluate a system on a labelled split.")
    ap.add_argument("--split", required=True, choices=SPLITS)
    ap.add_argument("--system", default="main", choices=SYSTEMS)
    ap.add_argument("--extract", default="cached", choices=("cached", "fresh"),
                    help="cached: keep existing extracted blocks, cache first; fresh: re-extract every bill")
    ap.add_argument("--confirm-final", action="store_true",
                    help="required for --split test: the sealed test set is evaluated once, after all tuning")
    args = ap.parse_args(argv)

    try:
        log_level = get_settings().log_level
    except ValueError:
        log_level = "INFO"
    logging.basicConfig(level=getattr(logging, log_level, logging.INFO), format="%(levelname)s %(name)s: %(message)s")

    if args.split == "test":
        print("WARNING: --split test evaluates the SEALED test set. Run it once, after all merges and all tuning; "
              "never tune on its results.", file=sys.stderr)
        if not args.confirm_final:
            print("Refusing to run without --confirm-final. (Test labels were not opened.)", file=sys.stderr)
            return EXIT_NEEDS_CONFIRM

    try:
        claims, labels = load(args.split)
    except DataError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_NO_DATA

    t0 = time.perf_counter()
    preds, sources, model_version = run_system(args.system, claims, labels, args.extract)
    seconds = time.perf_counter() - t0
    report = render(args.split, args.system, args.extract, model_version, labels, preds,
                    claim_categories(claims, labels), sources, seconds)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS_DIR / f"eval_{args.split}_{args.system}.md"
    report_path.write_text(report, encoding="utf-8")
    print(report)
    print(f"Report written to {_rel(report_path)}")
    if args.split == "test":
        if args.system == "main":
            write_predictions(preds)
            print(f"Predictions written to {_rel(PREDICTIONS_FILE)}")
        else:
            print(f"Predictions not written: only --system main writes {_rel(PREDICTIONS_FILE)}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
