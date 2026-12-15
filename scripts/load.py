
import csv
import json
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.db.queries import insert_claim


# =====================================================
# 1. PROJECT PATHS
# =====================================================

CLAIMS_DIR = ROOT / "data" / "claims"
HISTORY_FILE = ROOT / "data" / "history" / "claims_history.csv"

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://claims:claims@localhost:5432/claims"
)


# =====================================================
# 2. VERIFY HISTORICAL DATA
# =====================================================

def verify_history(conn):

    if not HISTORY_FILE.exists():
        raise FileNotFoundError(
            f"History CSV not found: {HISTORY_FILE}"
        )

    with open(HISTORY_FILE, "r", newline="", encoding="utf-8") as file:

        reader = csv.DictReader(file)

        expected = {
            "employee_id",
            "date",
            "vendor",
            "bill_number",
            "amount",
            "category"
        }

        if not expected.issubset(reader.fieldnames or []):
            raise ValueError("History CSV columns are incorrect.")

        expected_count = sum(1 for _ in reader)

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM claims_history")
        actual_count = cur.fetchone()[0]

    if actual_count == expected_count:
        print(
            f"History verified: {actual_count} records already loaded."
        )

    elif actual_count == 0:
        raise RuntimeError(
            "History table is empty. Load historical data first."
        )

    else:
        raise RuntimeError(
            f"History count mismatch. Database: {actual_count}, "
            f"CSV: {expected_count}."
        )


# =====================================================
# 3. CHECK THE SCHEMA IS v1.1
# =====================================================

# Columns added by db/migrations/002_v11.sql (policy v1.1: R14 manager_note, R15 currency).
V11_COLUMNS = {("claims", "manager_note"), ("bills", "currency")}


def verify_schema_v11(conn):
    """Fail early with a clear message if the v1.1 migration hasn't been applied.

    insert_claim writes claims.manager_note and bills.currency; without them every claim insert
    would fail halfway through the load.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND (table_name, column_name) IN (('claims', 'manager_note'), ('bills', 'currency'))
            """
        )
        found = {(table, column) for table, column in cur.fetchall()}

    missing = sorted(V11_COLUMNS - found)
    if missing:
        names = ", ".join(f"{table}.{column}" for table, column in missing)
        raise RuntimeError(
            f"Schema is older than v1.1 (missing {names}). "
            "Apply db/migrations/002_v11.sql (make schema does it), then load again."
        )
    print("Schema verified: v1.1 columns present (claims.manager_note, bills.currency).")


# =====================================================
# 4. LOAD EXPENSE CLAIMS
# =====================================================

def load_claims(conn):

    if not CLAIMS_DIR.exists():
        raise FileNotFoundError(
            f"Claims directory not found: {CLAIMS_DIR}"
        )

    claim_files = sorted(CLAIMS_DIR.glob("*.json"))

    if not claim_files:
        raise RuntimeError("No claim JSON files found.")

    claims = []

    # Read and validate all claim files first
    for claim_file in claim_files:

        with open(claim_file, "r", encoding="utf-8") as file:
            claim = json.load(file)

        if not isinstance(claim, dict):
            raise ValueError(
                f"Invalid claim JSON object in {claim_file.name}"
            )

        if not claim.get("claim_id") or not claim.get("submitted_on"):
            raise ValueError(
                f"Missing claim_id or submitted_on in {claim_file.name}"
            )

        claims.append(claim)

    # Sort by submission date, then claim ID
    claims.sort(
        key=lambda claim: (
            claim["submitted_on"],
            claim["claim_id"]
        )
    )

    inserted = 0
    skipped = 0

    # Find existing claim IDs
    with conn.cursor() as cur:
        cur.execute("SELECT claim_id FROM claims")
        existing_ids = {row[0] for row in cur.fetchall()}

    # Insert claims in the required order
    for claim in claims:

        claim_id = claim["claim_id"]

        if claim_id in existing_ids:
            skipped += 1
            continue

        insert_claim(conn, claim)

        existing_ids.add(claim_id)
        inserted += 1

    print(f"New claims inserted: {inserted}")
    print(f"Existing claims skipped: {skipped}")
    print(f"Total claim files found: {len(claims)}")


# =====================================================
# 5. MAIN
# =====================================================

def main():

    with psycopg.connect(DATABASE_URL) as conn:

        verify_history(conn)
        verify_schema_v11(conn)
        load_claims(conn)

        with conn.cursor() as cur:

            cur.execute("SELECT COUNT(*) FROM claims")
            claim_count = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM bills")
            bill_count = cur.fetchone()[0]

        print("\nDATABASE LOAD COMPLETED")
        print(f"Total claims in database: {claim_count}")
        print(f"Total bills in database: {bill_count}")


if __name__ == "__main__":
    main()
