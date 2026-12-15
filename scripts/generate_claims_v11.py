"""Generate the policy v1.1 claims (R14, R15, R16): CLM-0101 onwards, seeded, appended to the dataset.

Nothing existing is changed: the script refuses to overwrite a claim or bill file, takes the next free
IDs, and only appends to data/labels/*.csv and data/split_manifest.json.

Each claim is built from a scenario, and the scenario is the label (same approach as
scripts/generate_claims.py). Before anything is written, every label is checked against the policy
from the generation values (check_label below), not from the engine:

| scenario          | label             | count |
|-------------------|-------------------|-------|
| R14_weekend_no_note   | NEEDS_INFO / R14 | 3 |
| R14_weekend_with_note | APPROVE / R0     | 3 |
| R15_usd               | NEEDS_INFO / R15 | 2 |
| R15_eur               | NEEDS_INFO / R15 | 2 |
| R16_nights_over_limit | REJECT / R16     | 2 |
| R16_nights_at_limit   | APPROVE / R0     | 2 |

Isolation, so no other rule can fire on these claims:
- employees EMP-0701 onwards: not used by any existing claim or by the 50K history (EMP-0001..0500),
  so no daily meal total crosses claims (R6);
- bill numbers V11-NNNNN: no duplicate of a history row (HIST-...) or an existing bill (R5);
- non-R14 scenarios use weekday bill dates, so R14 can't change their label.

Split: seeded; one claim from each of the R14, R15 and R16 groups goes to test, plus one more at random
(4 test, 10 dev). Appended to dev_labels.csv / test_labels.csv and to the manifest's ID lists.

    python scripts/generate_claims_v11.py
"""

from __future__ import annotations

import csv
import io
import json
import random
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

SEED = 1101  # its own seed, so the v1.0 generator's random sequence is untouched
ROOT = Path(__file__).resolve().parent.parent
CLAIMS_DIR = ROOT / "data" / "claims"
BILLS_DIR = ROOT / "data" / "bills"
LABELS_DIR = ROOT / "data" / "labels"
MANIFEST = ROOT / "data" / "split_manifest.json"
FIRST_CLAIM_NO = 101
FIRST_EMPLOYEE_NO = 701
GSTIN = "29ABCDE1234F1Z5"  # same fake GSTIN as the v1.0 generator

SCENARIOS = [  # (scenario, decision, rule_id, count)
    ("R14_weekend_no_note", "NEEDS_INFO", "R14", 3),
    ("R14_weekend_with_note", "APPROVE", "R0", 3),
    ("R15_usd", "NEEDS_INFO", "R15", 2),
    ("R15_eur", "NEEDS_INFO", "R15", 2),
    ("R16_nights_over_limit", "REJECT", "R16", 2),
    ("R16_nights_at_limit", "APPROVE", "R0", 2),
]

# Weekend and weekday dates in November 2026 (2026-11-07 is a Saturday).
SATURDAYS = [date(2026, 11, d) for d in (7, 14, 21)]
WEEKDAY_TRIP_STARTS = [date(2026, 11, d) for d in (2, 3, 9, 10, 16, 17, 23, 24)]  # Mon/Tue

VENDORS = {
    "meal": ["Food Plaza", "City Restaurant", "Fresh Meals"],
    "cab": ["Quick Cabs", "City Taxi", "Metro Rides"],
    "hotel": ["Grand Hotel", "Comfort Inn", "City Residency"],
    "train": ["Indian Rail Services", "Rail Ticket Center"],
}
NOTES = [
    "Client workshop ran over the weekend at the client's request.",
    "Saturday site visit approved by the project manager.",
    "Weekend travel needed to reach the Monday audit on time.",
]


# --------------------------------------------------------------------------- bill text (v1.0 format)


def bill_text(vendor, bill_number, bill_date, category, amount_line, extra=""):
    """Same layout as scripts/generate_claims.py make_bill_text, with the amount line given."""
    service = {
        "meal": "Item: Restaurant food\n",
        "cab": "Service: Taxi ride\n",
        "hotel": "Service: Hotel accommodation\n",
        "train": "Service: Train ticket\n",
    }[category]
    return (
        f"Vendor: {vendor}\n"
        f"Bill Number: {bill_number}\n"
        f"Bill Date: {bill_date.strftime('%d %b %Y')}\n"
        f"{service}{amount_line}\n{extra}"
    )


# --------------------------------------------------------------------------- claim builders


class Builder:
    def __init__(self, rng: random.Random, next_bill_no: int):
        self.rng = rng
        self.next_bill_no = next_bill_no

    def bill(self, category, bill_date, amount, *, amount_line=None, extra="", currency="INR", nights=None):
        bill_id = f"BILL-{self.next_bill_no:05d}"
        self.next_bill_no += 1
        vendor = self.rng.choice(VENDORS[category])
        number = f"V11-{self.rng.randint(10000, 99999)}"
        text = bill_text(vendor, number, bill_date, category, amount_line or f"Total Amount: Rs {amount}", extra)
        facts = {"category": category, "date": bill_date, "amount": amount, "currency": currency, "nights": nights}
        return bill_id, text, facts

    def weekend_bill(self, saturday):
        """A meal, an airport cab at night, or a sleeper train, dated Saturday or Sunday."""
        day = saturday + timedelta(days=self.rng.choice([0, 1]))
        category = self.rng.choice(["meal", "cab", "train"])
        if category == "meal":
            return self.bill("meal", day, self.rng.randint(250, 650))
        if category == "cab":
            extra = "Ride Start Time: 23:30\nRoute: Airport to Hotel\n"
            return self.bill("cab", day, self.rng.randint(400, 1200), extra=extra)
        return self.bill("train", day, self.rng.randint(400, 900), extra="Train Class: SL\n")


def make_claims(rng: random.Random, first_bill_no: int) -> list[dict]:
    b = Builder(rng, first_bill_no)
    claims = []
    employee_no = FIRST_EMPLOYEE_NO

    for scenario, decision, rule_id, count in SCENARIOS:
        for i in range(count):
            note = None
            if scenario.startswith("R14"):
                saturday = rng.choice(SATURDAYS)
                travel_start, travel_end = saturday - timedelta(days=1), saturday + timedelta(days=2)  # Fri-Mon
                bills = [b.weekend_bill(saturday)]
                if scenario == "R14_weekend_with_note":
                    note = NOTES[i % len(NOTES)]
            elif scenario.startswith("R15"):
                travel_start = rng.choice(WEEKDAY_TRIP_STARTS)
                travel_end = travel_start + timedelta(days=2)
                day = travel_start + timedelta(days=1)  # Tue/Wed
                foreign = rng.choice([18.5, 24.0, 32.75, 45.0])
                if scenario == "R15_usd":
                    line = rng.choice([f"Total Amount: USD {foreign:.2f}", f"Total Amount: ${foreign:.2f}"])
                    bills = [b.bill("meal", day, foreign, amount_line=line, currency="USD")]
                else:
                    line = rng.choice([f"Total Amount: EUR {foreign:.2f}", f"Total Amount: €{foreign:.2f}"])
                    bills = [b.bill("meal", day, foreign, amount_line=line, currency="EUR")]
            else:  # R16
                same_day = scenario == "R16_nights_at_limit" and i == 1
                travel_start = rng.choice(WEEKDAY_TRIP_STARTS)
                travel_end = travel_start if same_day else travel_start + timedelta(days=2)
                allowed = (travel_end - travel_start).days + 1
                nights = allowed + 1 if scenario == "R16_nights_over_limit" else allowed
                rate = rng.choice([1800, 2400, 2900, 3500])  # per night, <= 4000 (R10)
                check_out = travel_end + timedelta(days=1) if same_day else travel_end  # weekday
                extra = f"Nights: {nights}\nRate per Night: Rs {rate}\nGSTIN: {GSTIN}\n"
                bills = [b.bill("hotel", check_out, rate * nights, extra=extra, nights=nights)]

            latest = max(facts["date"] for _, _, facts in bills)
            claims.append(
                {
                    "scenario": scenario,
                    "decision": decision,
                    "rule_id": rule_id,
                    "employee_id": f"EMP-{employee_no:04d}",
                    "grade": rng.choice(["G1", "G2", "G3"]),
                    "travel_start": travel_start,
                    "travel_end": travel_end,
                    "submitted_on": latest + timedelta(days=rng.randint(3, 20)),
                    "manager_note": note,
                    "bills": bills,
                }
            )
            employee_no += 1
    return claims


# --------------------------------------------------------------------------- label check (policy, not engine)


def _require(ok, rule: str, c: dict) -> None:
    """Explicit check (not `assert`, which `python -O` would skip)."""
    if not ok:
        raise SystemExit(f"{c.get('claim_id', '?')} ({c['scenario']}): {rule} would fire. Nothing written.")


def check_label(c: dict) -> tuple[str, str]:
    """The decision the policy gives this claim, from its generation values. Raises if a v1.0 rule
    other than R0 could fire, i.e. if the claim isn't the clean test case its scenario says it is."""
    start, end, bills = c["travel_start"], c["travel_end"], c["bills"]
    facts = [f for _, _, f in bills]
    for f in facts:  # v1.0 rules that must NOT fire
        _require(start - timedelta(days=1) <= f["date"] <= end + timedelta(days=1), "R3", c)
        _require(c["employee_id"] and c["grade"], "R1", c)
        if f["currency"] == "INR":
            _require(not (f["category"] == "meal" and f["amount"] > 800), "R6", c)
            _require(not (f["category"] == "cab" and f["amount"] > 1500), "R9", c)
            if f["category"] == "hotel":
                _require(f["amount"] / f["nights"] <= 4000, "R10", c)
    _require((c["submitted_on"] - max(f["date"] for f in facts)).days <= 30, "R4", c)

    # v1.1 rules, in policy Section G order: R15 (group 1), R16 (group 3), R14 (group 4)
    if any(f["currency"] != "INR" for f in facts):
        return "NEEDS_INFO", "R15"
    allowed = (end - start).days + 1
    if any(f["category"] == "hotel" and f["nights"] > allowed for f in facts):
        return "REJECT", "R16"
    if not (c["manager_note"] or "").strip() and any(f["date"].weekday() >= 5 for f in facts):
        return "NEEDS_INFO", "R14"
    return "APPROVE", "R0"


# --------------------------------------------------------------------------- files


def append_csv(path: Path, rows: list[dict]) -> None:
    text = path.read_text(encoding="utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    fields = next(csv.reader(io.StringIO(text)))
    out = io.StringIO()
    csv.DictWriter(out, fieldnames=fields, lineterminator=newline).writerows(rows)
    if not text.endswith(newline):
        text += newline
    path.write_text(text + out.getvalue(), encoding="utf-8")


def next_free(folder: Path, prefix: str) -> int:
    nums = [int(p.stem.split("-")[1]) for p in folder.glob(f"{prefix}-*") if p.stem.split("-")[1].isdigit()]
    return max(nums, default=0) + 1


def main() -> int:
    rng = random.Random(SEED)  # noqa: S311 (synthetic data, not security)
    if (CLAIMS_DIR / f"CLM-{FIRST_CLAIM_NO:04d}.json").exists():
        raise SystemExit(
            f"CLM-{FIRST_CLAIM_NO:04d} already exists: the v1.1 claims were generated before. Nothing written."
        )
    if next_free(CLAIMS_DIR, "CLM") != FIRST_CLAIM_NO:
        raise SystemExit(f"Expected the next claim to be CLM-{FIRST_CLAIM_NO:04d}. Nothing written.")

    claims = make_claims(rng, next_free(BILLS_DIR, "BILL"))
    for n, c in enumerate(claims):
        c["claim_id"] = f"CLM-{FIRST_CLAIM_NO + n:04d}"
        got = check_label(c)
        if got != (c["decision"], c["rule_id"]):
            raise SystemExit(
                f"{c['claim_id']} ({c['scenario']}): policy gives {got}, scenario says "
                f"{(c['decision'], c['rule_id'])}. Nothing written."
            )

    # Seeded split: one of each rule group to test, plus one more at random.
    test_ids = []
    for rule in ("R14", "R15", "R16"):
        test_ids.append(rng.choice([c["claim_id"] for c in claims if c["scenario"].startswith(rule)]))
    test_ids.append(rng.choice([c["claim_id"] for c in claims if c["claim_id"] not in test_ids]))
    test_ids = sorted(test_ids)

    # Write claims and bills (refuse to overwrite anything).
    for c in claims:
        bills_json = []
        for bill_id, text, _ in c["bills"]:
            path = BILLS_DIR / f"{bill_id}.txt"
            if path.exists():
                raise SystemExit(f"{path} exists. Nothing more written.")
            path.write_text(text, encoding="utf-8")
            extracted = dict.fromkeys(
                ("vendor", "bill_number", "bill_date", "amount", "category", "gst_number", "bill_time")
            )
            extracted.update(amount_ambiguous=False, nights=None, train_class=None, cab_route_tag=None)
            extracted.update(has_alcohol=None, currency=None)  # extraction fills these (v1.1: currency)
            bills_json.append(
                {
                    "bill_id": bill_id,
                    "source_file": f"data/bills/{bill_id}.txt",
                    "raw_text": text,
                    "extracted": extracted,
                }
            )
        record = {
            "claim_id": c["claim_id"],
            "employee_id": c["employee_id"],
            "grade": c["grade"],
            "trip_purpose": "Business meeting",
            "travel_start": c["travel_start"].isoformat(),
            "travel_end": c["travel_end"].isoformat(),
            "submitted_on": c["submitted_on"].isoformat(),
            "prior_approval_id": None,
            "manager_note": c["manager_note"],
            "bills": bills_json,
        }
        path = CLAIMS_DIR / f"{c['claim_id']}.json"
        if path.exists():
            raise SystemExit(f"{path} exists. Nothing more written.")
        path.write_text(json.dumps(record, indent=4), encoding="utf-8")

    # Labels (append only) and manifest.
    rows = [
        {
            "claim_id": c["claim_id"],
            "decision": c["decision"],
            "rule_id": c["rule_id"],
            "scenario": c["scenario"],
            "group_id": "",
        }
        for c in claims
    ]
    append_csv(LABELS_DIR / "all_labels.csv", rows)
    append_csv(LABELS_DIR / "dev_labels.csv", [r for r in rows if r["claim_id"] not in test_ids])
    append_csv(LABELS_DIR / "test_labels.csv", [r for r in rows if r["claim_id"] in test_ids])

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["dev_claim_ids"] += [r["claim_id"] for r in rows if r["claim_id"] not in test_ids]
    manifest["test_claim_ids"] += test_ids
    manifest["total_claims"] = len(manifest["dev_claim_ids"]) + len(manifest["test_claim_ids"])
    manifest["development_claims"] = len(manifest["dev_claim_ids"])
    manifest["sealed_test_claims"] = len(manifest["test_claim_ids"])
    manifest["v11_claims"] = {
        "script": "scripts/generate_claims_v11.py",
        "seed": SEED,
        "claim_ids": [r["claim_id"] for r in rows],
        "dev": [r["claim_id"] for r in rows if r["claim_id"] not in test_ids],
        "test": test_ids,
    }
    MANIFEST.write_text(json.dumps(manifest, indent=4) + "\n", encoding="utf-8")

    # Counts only: scenario and decision per split.
    for split, ids in (("dev", [r["claim_id"] for r in rows if r["claim_id"] not in test_ids]), ("test", test_ids)):
        sel = [r for r in rows if r["claim_id"] in ids]
        print(f"{split}: {len(sel)} new claims")
        print("  scenarios:", dict(sorted(Counter(r["scenario"] for r in sel).items())))
        print("  decisions:", dict(sorted(Counter(f"{r['decision']}/{r['rule_id']}" for r in sel).items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
