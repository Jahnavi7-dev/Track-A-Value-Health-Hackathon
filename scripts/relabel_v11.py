"""Relabel existing claims for policy v1.1 (R14 weekend manager note), from the claim data only.

Labels are recomputed from data/claims/*.json and policy/POLICY.md, never from the engine's output:

- Only claims labelled APPROVE / R0 can change. Every other label was set by a v1.0 rule that ranks
  above R14 (R14 is the last rule in Section G), so it stays the same.
- R14: a bill dated Saturday or Sunday and no manager_note (null or blank) -> NEEDS_INFO / R14.
  The bill date is read from the bill's own text: scripts/generate_claims.py writes it as
  "Bill Date: DD Mon YYYY" (for hotels, the bill date, as R14 specifies). A bill without a readable
  date can't be dated, so it doesn't count (such claims are labelled R2, not R0, anyway).
- R15 and R16 can't fire on existing claims: every generated bill is in INR ("Rs") and every generated
  hotel bill is 1 night, which R16 always allows (trip nights + 1 >= 1).

Applies the change to data/labels/all_labels.csv and to whichever split file holds the claim, keeping
the scenario and group_id columns, the row order and the file format. Prints only the claim IDs that
changed and their split: no other label, and nothing from the sealed test set, is printed.
Idempotent: a second run changes nothing.

    python scripts/relabel_v11.py            # apply
    python scripts/relabel_v11.py --check    # report what would change, write nothing
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLAIMS_DIR = ROOT / "data" / "claims"
LABELS_DIR = ROOT / "data" / "labels"
ALL = LABELS_DIR / "all_labels.csv"
SPLITS = {"dev": LABELS_DIR / "dev_labels.csv", "test": LABELS_DIR / "test_labels.csv"}

WEEKEND_DAYS = {5, 6}  # date.weekday(): Saturday, Sunday (policy Section H, R14)
BILL_DATE_RE = re.compile(r"^\s*Bill Date:\s*(\d{1,2} [A-Za-z]{3} \d{4})\s*$", re.MULTILINE)


def bill_date(raw_text: str) -> date | None:
    m = BILL_DATE_RE.search(raw_text or "")
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%d %b %Y").date()
    except ValueError:
        return None


def r14_applies(claim: dict) -> bool:
    """A bill dated Saturday or Sunday and no manager note on the claim form."""
    note = claim.get("manager_note")
    if note is not None and str(note).strip():
        return False
    for bill in claim.get("bills") or []:
        d = bill_date(bill.get("raw_text", ""))
        if d is not None and d.weekday() in WEEKEND_DAYS:
            return True
    return False


def read(path: Path) -> tuple[list[str], list[dict], str]:
    text = path.read_text(encoding="utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    reader = csv.DictReader(io.StringIO(text))
    return list(reader.fieldnames or []), list(reader), newline


def write(path: Path, fields: list[str], rows: list[dict], newline: str) -> None:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=fields, lineterminator=newline)
    w.writeheader()
    w.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="report what would change; write nothing")
    args = ap.parse_args(argv)

    all_fields, all_rows, all_nl = read(ALL)
    split_files = {name: read(path) for name, path in SPLITS.items()}
    split_of = {row["claim_id"]: name for name, (_, rows, _) in split_files.items() for row in rows}

    # The split files must agree with all_labels.csv (checked without printing any label).
    by_id = {row["claim_id"]: row for row in all_rows}
    for name, (_, rows, _) in split_files.items():
        for row in rows:
            a = by_id.get(row["claim_id"])
            if a is None or (a["decision"], a["rule_id"]) != (row["decision"], row["rule_id"]):
                raise SystemExit(
                    f"{name}_labels.csv disagrees with all_labels.csv for {row['claim_id']}; not relabelling"
                )
    if set(split_of) != set(by_id):
        raise SystemExit("all_labels.csv and the split files don't list the same claims; not relabelling")

    changed = []
    for row in all_rows:
        if (row["decision"], row["rule_id"]) != ("APPROVE", "R0"):
            continue  # a higher-precedence v1.0 rule already decides this claim
        claim = json.loads((CLAIMS_DIR / f"{row['claim_id']}.json").read_text(encoding="utf-8"))
        if r14_applies(claim):
            changed.append(row["claim_id"])

    if not args.check:
        targets = set(changed)
        for row in all_rows:
            if row["claim_id"] in targets:
                row["decision"], row["rule_id"] = "NEEDS_INFO", "R14"
        if targets:
            write(ALL, all_fields, all_rows, all_nl)
        for name, (fields, rows, nl) in split_files.items():
            hit = False
            for row in rows:
                if row["claim_id"] in targets:
                    row["decision"], row["rule_id"] = "NEEDS_INFO", "R14"
                    hit = True
            if hit:
                write(SPLITS[name], fields, rows, nl)

    verb = "would change" if args.check else "changed"
    print(f"{len(changed)} label(s) {verb} to NEEDS_INFO/R14:")
    for cid in changed:
        print(f"  {cid}  ({split_of[cid]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
