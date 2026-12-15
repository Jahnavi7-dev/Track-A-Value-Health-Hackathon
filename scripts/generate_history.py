
import csv
import random
from pathlib import Path
from datetime import date, timedelta
from collections import Counter

# ==========================================
# 1. CONFIGURATION
# ==========================================

SEED = 42
TOTAL_RECORDS = 50000

DUPLICATE_COUNT = TOTAL_RECORDS // 100
ORIGINAL_COUNT = TOTAL_RECORDS - DUPLICATE_COUNT

random.seed(SEED)

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "data" / "history"
OUTPUT_FILE = OUTPUT_DIR / "claims_history.csv"

TOTAL_EMPLOYEES = 500
TOTAL_VENDORS = 200

START_DATE = date(2023, 1, 1)
END_DATE = date(2025, 12, 31)

CATEGORIES = [
    "Meals",
    "Hotel",
    "Transport",
    "Airfare",
    "Train"
]

# ==========================================
# 2. CREATE EMPLOYEES AND VENDORS
# ==========================================

employees = [
    f"EMP-{i:04d}"
    for i in range(1, TOTAL_EMPLOYEES + 1)
]

vendors = [
    f"Vendor-{i:03d}"
    for i in range(1, TOTAL_VENDORS + 1)
]

# ==========================================
# 3. GENERATE RANDOM DATES
# ==========================================

def random_date():
    days = (END_DATE - START_DATE).days
    return START_DATE + timedelta(
        days=random.randint(0, days)
    )

# ==========================================
# 4. GENERATE CATEGORY-BASED AMOUNTS
# ==========================================

def random_amount(category):

    if category == "Meals":
        return round(random.uniform(100, 800), 2)

    elif category == "Hotel":
        return round(random.uniform(1000, 6000), 2)

    elif category == "Transport":
        return round(random.uniform(100, 2000), 2)

    elif category == "Airfare":
        return round(random.uniform(2000, 15000), 2)

    elif category == "Train":
        return round(random.uniform(300, 5000), 2)

# ==========================================
# 5. GENERATE ORIGINAL RECORDS
# ==========================================

records = []

for i in range(1, ORIGINAL_COUNT + 1):

    employee = random.choice(employees)
    vendor = random.choice(vendors)
    category = random.choice(CATEGORIES)

    record = {
        "employee_id": employee,
        "date": random_date().isoformat(),
        "vendor": vendor,
        "bill_number": f"HIST-{i:06d}",
        "amount": random_amount(category),
        "category": category
    }

    records.append(record)

# ==========================================
# 6. ADD CONTROLLED DUPLICATE RECORDS
# ==========================================

duplicate_records = random.sample(
    records,
    DUPLICATE_COUNT
)

records.extend(
    record.copy()
    for record in duplicate_records
)

# ==========================================
# 7. SHUFFLE RECORDS
# ==========================================

random.shuffle(records)

# ==========================================
# 8. SAVE CSV FILE
# ==========================================

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

fieldnames = [
    "employee_id",
    "date",
    "vendor",
    "bill_number",
    "amount",
    "category"
]

with open(
    OUTPUT_FILE,
    "w",
    newline="",
    encoding="utf-8"
) as file:

    writer = csv.DictWriter(
        file,
        fieldnames=fieldnames
    )

    writer.writeheader()
    writer.writerows(records)

# ==========================================
# 9. DISPLAY SUMMARY
# ==========================================

category_counts = Counter(
    record["category"]
    for record in records
)

print("\n========== HISTORY DATASET GENERATED ==========")

print("Random seed:", SEED)
print("Original records:", ORIGINAL_COUNT)
print("Duplicate records added:", DUPLICATE_COUNT)
print("Total records:", len(records))

print("Employees:", TOTAL_EMPLOYEES)
print("Vendors:", TOTAL_VENDORS)

print("\nCategory distribution:")

for category, count in sorted(category_counts.items()):
    print(f"{category}: {count}")

print("\nOutput file:")
print(OUTPUT_FILE)

print("\nSUCCESS: Historical dataset generated.")
print("================================================")
