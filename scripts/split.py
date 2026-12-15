
import csv
import json
import random
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone

# ==========================================
# 1. CONFIGURATION
# ==========================================

SEED = 42
DEV_SIZE = 70
TEST_SIZE = 30

ROOT = Path(__file__).resolve().parent.parent

LABELS_FILE = ROOT / "data" / "labels" / "all_labels.csv"
DEV_FILE = ROOT / "data" / "labels" / "dev_labels.csv"
TEST_FILE = ROOT / "data" / "labels" / "test_labels.csv"
MANIFEST_FILE = ROOT / "data" / "split_manifest.json"

# ==========================================
# 2. LOAD LABELS
# ==========================================

if not LABELS_FILE.exists():
    raise FileNotFoundError("all_labels.csv not found.")

with open(LABELS_FILE, "r", newline="", encoding="utf-8") as file:
    reader = csv.DictReader(file)
    rows = list(reader)
    columns = reader.fieldnames

required_columns = {
    "claim_id", "decision", "rule_id", "scenario", "group_id"
}

if not required_columns.issubset(set(columns or [])):
    raise ValueError("Required CSV columns are missing.")

if len(rows) != 100:
    raise ValueError(f"Expected 100 claims, found {len(rows)}.")

claim_ids = [r["claim_id"] for r in rows]

if len(claim_ids) != len(set(claim_ids)):
    raise ValueError("Duplicate claim IDs found.")

# ==========================================
# 3. GROUP LINKED CLAIMS
# ==========================================

groups = defaultdict(list)

for row in rows:
    group_id = row["group_id"].strip()

    if group_id:
        groups["GROUP_" + group_id].append(row)
    else:
        groups["CLAIM_" + row["claim_id"]].append(row)

group_list = list(groups.values())

rng = random.Random(SEED)
rng.shuffle(group_list)

# ==========================================
# 4. INITIAL 70/30 SPLIT
# ==========================================

dev_rows = []
test_rows = []

for group in group_list:
    remaining = TEST_SIZE - len(test_rows)

    if len(group) <= remaining:
        test_rows.extend(group)
    else:
        dev_rows.extend(group)

# ==========================================
# 5. ENSURE R11 IN TEST SET
# ==========================================

dev_ids = {r["claim_id"] for r in dev_rows}
test_ids = {r["claim_id"] for r in test_rows}

if not any(r["scenario"] == "R11" for r in test_rows):

    # Find an R11 group in development
    r11_group = next(
        (
            g for g in group_list
            if any(r["scenario"] == "R11" for r in g)
            and all(r["claim_id"] in dev_ids for r in g)
        ),
        None
    )

    # Find an independent R0 claim in test
    r0_group = next(
        (
            g for g in group_list
            if len(g) == 1
            and g[0]["scenario"] == "R0"
            and not g[0]["group_id"].strip()
            and g[0]["claim_id"] in test_ids
        ),
        None
    )

    if r11_group is None or r0_group is None:
        raise ValueError(
            "Could not safely include R11 in test set."
        )

    # Swap complete groups
    for row in r11_group:
        dev_rows.remove(row)
        test_rows.append(row)

    for row in r0_group:
        test_rows.remove(row)
        dev_rows.append(row)

# ==========================================
# 6. VALIDATE SPLIT
# ==========================================

dev_ids = {r["claim_id"] for r in dev_rows}
test_ids = {r["claim_id"] for r in test_rows}

if len(dev_rows) != DEV_SIZE:
    raise ValueError("Development set must contain 70 claims.")

if len(test_rows) != TEST_SIZE:
    raise ValueError("Test set must contain 30 claims.")

if dev_ids & test_ids:
    raise ValueError("Claim leakage detected!")

for group_id, group in groups.items():
    ids = {r["claim_id"] for r in group}

    if not (ids.issubset(dev_ids) or ids.issubset(test_ids)):
        raise ValueError(f"Linked group separated: {group_id}")

if not any(r["scenario"] == "R11" for r in test_rows):
    raise ValueError("R11 missing from test set.")

# ==========================================
# 7. SAVE CSV FILES
# ==========================================

def save_csv(path, data):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(data)

save_csv(DEV_FILE, dev_rows)
save_csv(TEST_FILE, test_rows)

# ==========================================
# 8. SAVE MANIFEST
# ==========================================

manifest = {
    "seed": SEED,
    "total_claims": len(rows),
    "development_claims": len(dev_rows),
    "sealed_test_claims": len(test_rows),
    "development_percentage": 70,
    "test_percentage": 30,
    "grouping_column": "group_id",
    "linked_groups_kept_together": True,
    "r11_in_test_set": True,
    "created_at_utc": datetime.now(timezone.utc).isoformat(),
    "dev_claim_ids": sorted(dev_ids),
    "test_claim_ids": sorted(test_ids)
}

with open(MANIFEST_FILE, "w", encoding="utf-8") as file:
    json.dump(manifest, file, indent=4)

# ==========================================
# 9. DISPLAY RESULTS
# ==========================================

print("\n========== DATASET SPLIT SUCCESS ==========")

print("Total claims:", len(rows))
print("Development claims:", len(dev_rows))
print("Sealed test claims:", len(test_rows))

print("Random seed:", SEED)
print("Linked groups:", sum(1 for g in groups.values() if len(g) > 1))

print("\nDevelopment scenario distribution:")
for scenario, count in sorted(
    __import__("collections").Counter(
        r["scenario"] for r in dev_rows
    ).items()
):
    print(f"{scenario}: {count}")

print("\nTest scenario distribution:")
for scenario, count in sorted(
    __import__("collections").Counter(
        r["scenario"] for r in test_rows
    ).items()
):
    print(f"{scenario}: {count}")

print("\nSUCCESS: No claim leakage detected.")
print("SUCCESS: All linked groups stayed together.")
print("SUCCESS: R11 represented in test set.")

print("\nCreated files:")
print(DEV_FILE)
print(TEST_FILE)
print(MANIFEST_FILE)

print("===========================================\n")
