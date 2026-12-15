"""Load the database: the 50K claims history (COPY) and the extracted claims (insert_claim).

    make data   (generate_history / import -> extract_all -> load)
    python scripts/load.py

1. Checks the schema is v1.1 (db/migrations/002_v11.sql applied).
2. Loads data/history/claims_history.csv into claims_history with COPY, generating it first with
   scripts/generate_history.py if missing. Skipped if the table already holds exactly the CSV's rows;
   any other non-zero count is an error (never a silent double load).
3. Loads the claims with their extracted blocks from data/extracted/ (scripts/extract_all.py, run here
   first for any claim that is missing or stale there), in (submitted_on, claim_id) order through
   insert_claim, so duplicates are flagged as in the API. Claims already in the database are skipped.
4. ANALYZE, so the planner has statistics for the loaded data.

DATABASE_URL comes from src/config.py (.env, or the environment; .env.example uses port 5433).
"""

import csv
import json
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import extract_all  # noqa: E402
from src.config import get_settings  # noqa: E402
from src.db.queries import insert_claim  # noqa: E402

# =====================================================
# 1. PROJECT PATHS
# =====================================================

CLAIMS_DIR = ROOT / "data" / "claims"
EXTRACTED_DIR = extract_all.EXTRACTED_DIR
HISTORY_FILE = ROOT / "data" / "history" / "claims_history.csv"
HISTORY_SCRIPT = ROOT / "scripts" / "generate_history.py"

# CSV column -> claims_history column, in CSV order.
HISTORY_COLUMNS = {
    "employee_id": "employee_id",
    "date": "claim_date",
    "vendor": "vendor",
    "bill_number": "bill_number",
    "amount": "amount",
    "category": "category",
}


# =====================================================
# 2. LOAD HISTORICAL DATA (COPY)
# =====================================================

def load_history(conn):
    """COPY the 50K history into claims_history (generate the CSV first if missing)."""

    if not HISTORY_FILE.exists():
        print(f"History CSV not found; generating it: {HISTORY_SCRIPT.relative_to(ROOT)}")
        subprocess.run([sys.executable, str(HISTORY_SCRIPT)], check=True, cwd=ROOT)  # noqa: S603 (fixed args)

    with open(HISTORY_FILE, newline="", encoding="utf-8") as file:
        reader = csv.reader(file)
        header = next(reader)
        if header != list(HISTORY_COLUMNS):
            raise ValueError(f"History CSV columns are {header}, expected {list(HISTORY_COLUMNS)}.")
        csv_count = sum(1 for _ in reader)

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM claims_history")
        db_count = cur.fetchone()[0]

        if db_count == csv_count:
            print(f"History already loaded: {db_count} records.")
            return
        if db_count != 0:
            raise RuntimeError(
                f"claims_history holds {db_count} rows but the CSV has {csv_count}. "
                "Empty the table (TRUNCATE claims_history) and load again."
            )

        columns = ", ".join(HISTORY_COLUMNS.values())
        with cur.copy(f"COPY claims_history ({columns}) FROM STDIN WITH (FORMAT csv, HEADER true)") as copy:
            with open(HISTORY_FILE, "rb") as file:
                while chunk := file.read(1 << 16):
                    copy.write(chunk)

        cur.execute("SELECT COUNT(*) FROM claims_history")
        loaded = cur.fetchone()[0]

    if loaded != csv_count:
        raise RuntimeError(f"COPY loaded {loaded} history rows, expected {csv_count}.")
    print(f"History loaded with COPY: {loaded} records.")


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
# 4. LOAD EXPENSE CLAIMS (WITH EXTRACTED BLOCKS)
# =====================================================

def load_claims(conn):

    if not CLAIMS_DIR.exists():
        raise FileNotFoundError(
            f"Claims directory not found: {CLAIMS_DIR}"
        )

    # Extracted blocks come from scripts/extract_all.py; run it for anything missing or stale.
    if extract_all.pending(force=False):
        extract_all.main([])

    claim_files = sorted(EXTRACTED_DIR.glob("CLM-*.json"))
    expected = {p.name for p in CLAIMS_DIR.glob("CLM-*.json")}
    if {p.name for p in claim_files} != expected:
        raise RuntimeError(f"{EXTRACTED_DIR} doesn't match {CLAIMS_DIR}: run scripts/extract_all.py --force")

    if not claim_files:
        raise RuntimeError("No claim JSON files found.")

    claims = []

    # Read and validate all claim files first
    for claim_file in claim_files:

        with open(claim_file, encoding="utf-8") as file:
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

    database_url = get_settings().require_database_url()

    with psycopg.connect(database_url) as conn:

        verify_schema_v11(conn)
        load_history(conn)
        load_claims(conn)

        with conn.cursor() as cur:

            cur.execute("ANALYZE")

            cur.execute("SELECT COUNT(*) FROM claims")
            claim_count = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM bills")
            bill_count = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM claims_history")
            history_count = cur.fetchone()[0]

        print("\nDATABASE LOAD COMPLETED")
        print(f"Total claims in database: {claim_count}")
        print(f"Total bills in database: {bill_count}")
        print(f"Total history rows in database: {history_count}")


if __name__ == "__main__":
    main()
