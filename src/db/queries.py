
import datetime
import decimal

import psycopg
from psycopg import errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.config import get_settings


def get_connection(autocommit=False):
    """A new connection to DATABASE_URL, read through src/config.py (contracts/interfaces.md §3, §5).

    The caller owns the transaction: commit after insert_claim / save_decision, or use autocommit=True
    with `with conn.transaction():` around each write (the API does this).
    """
    return psycopg.connect(get_settings().require_database_url(), autocommit=autocommit, connect_timeout=5)


# =====================================================
# 1. GENERATE NEW BILL IDS
# =====================================================

# CLM-9001..9999 are reserved for the contract's mock claims (contracts/interfaces.md §3).
_RESERVED_CLAIMS = (9001, 9999)
_MAX_CLAIM, _MAX_BILL = 9999, 99999
_NEW_IDS_LOCK = 7_310_001  # pg_advisory_xact_lock key: one new_ids at a time, until the caller commits


def new_ids(conn, n_bills):
    """(next free claim_id, n_bills new bill_ids), per contracts/interfaces.md §3.

    Call it inside the transaction that inserts the claim: the advisory lock is held until that
    transaction ends, so two requests can't get the same claim_id. The bill sequence is moved past
    the highest stored bill first, so IDs loaded by scripts/load.py are never handed out again.
    """

    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (_NEW_IDS_LOCK,))

        cur.execute(
            """
            SELECT COALESCE(MAX(substring(claim_id FROM 5)::int), 0)
            FROM claims
            WHERE claim_id ~ '^CLM-[0-9]{4}$'
              AND substring(claim_id FROM 5)::int NOT BETWEEN %s AND %s
            """,
            _RESERVED_CLAIMS,
        )
        number = cur.fetchone()[0] + 1
        if _RESERVED_CLAIMS[0] <= number <= _RESERVED_CLAIMS[1]:
            number = _RESERVED_CLAIMS[1] + 1
        if number > _MAX_CLAIM:
            raise RuntimeError("no claim IDs left below CLM-9999 outside the reserved CLM-9001..9999")

        bill_ids = []
        if n_bills > 0:
            cur.execute(
                """
                SELECT setval('bill_id_seq', GREATEST(used, 1), used >= 1)
                FROM (
                    SELECT GREATEST(
                        (SELECT COALESCE(MAX(substring(bill_id FROM 6)::int), 0)
                         FROM bills WHERE bill_id ~ '^BILL-[0-9]{5}$'),
                        (SELECT CASE WHEN is_called THEN last_value ELSE 0 END FROM bill_id_seq)
                    ) AS used
                ) AS t
                """
            )
            cur.execute("SELECT nextval('bill_id_seq') FROM generate_series(1, %s)", (n_bills,))
            bill_ids = [f"BILL-{row[0]:05d}" for row in cur.fetchall()]
            if int(bill_ids[-1][5:]) > _MAX_BILL:
                raise RuntimeError("no bill IDs left below BILL-99999")

    return f"CLM-{number:04d}", bill_ids


# =====================================================
# 2. FIND DUPLICATE BILL
# =====================================================

def find_duplicate_bill(
    conn, vendor, bill_number, bill_date, amount,
    exclude_bill_id=None
):
    """
    Search historical records and existing bills
    using vendor, bill number, date and amount.
    """

    if (
        vendor is None
        or bill_number is None
        or bill_date is None
        or amount is None
    ):
        return None

    with conn.cursor() as cur:

        # Check historical records first.
        cur.execute(
            """
            SELECT history_id
            FROM claims_history
            WHERE vendor = %s
              AND bill_number = %s
              AND claim_date = %s
              AND amount = %s
            ORDER BY history_id
            LIMIT 1
            """,
            (vendor, bill_number, bill_date, amount)
        )

        result = cur.fetchone()

        if result:
            return f"HIST-{result[0]}"

        # Check existing non-duplicate expense bills.
        cur.execute(
            """
            SELECT bill_id
            FROM bills
            WHERE vendor = %s
              AND bill_number = %s
              AND bill_date = %s
              AND amount = %s
              AND is_duplicate = FALSE
              AND (
                  %s::TEXT IS NULL
                  OR bill_id <> %s::TEXT
              )
            ORDER BY bill_id
            LIMIT 1
            """,
            (
                vendor,
                bill_number,
                bill_date,
                amount,
                exclude_bill_id,
                exclude_bill_id
            )
        )

        result = cur.fetchone()

        return result[0] if result else None


# =====================================================
# 3. INSERT CLAIM AND BILLS
# =====================================================

DEFAULT_CURRENCY = "INR"  # claim.schema.json: a missing currency means INR (R15, v1.1)


def _currency(value):
    """bills.currency: the bill's ISO code, upper-cased; None or blank -> 'INR' (the column is NOT NULL)."""
    if value is None or not str(value).strip():
        return DEFAULT_CURRENCY
    return str(value).strip().upper()


def insert_claim(conn, claim):
    """
    Insert one claim and its bills.

    Duplicate bills are stored and linked to their
    original historical record or expense bill.

    Each bill is handled using a separate savepoint.
    """

    with conn.cursor() as cur:

        # Insert claim record.
        cur.execute(
            """
            INSERT INTO claims (
                claim_id,
                employee_id,
                grade,
                trip_purpose,
                travel_start,
                travel_end,
                submitted_on,
                prior_approval_id,
                manager_note
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                claim["claim_id"],
                claim.get("employee_id"),
                claim.get("grade"),
                claim.get("trip_purpose"),
                claim.get("travel_start"),
                claim.get("travel_end"),
                claim["submitted_on"],
                claim.get("prior_approval_id"),
                claim.get("manager_note")
            )
        )

        # Process each bill independently.
        for bill in claim.get("bills", []):

            extracted = bill.get("extracted") or {}

            vendor = extracted.get("vendor")
            bill_number = extracted.get("bill_number")
            bill_date = extracted.get("bill_date")
            amount = extracted.get("amount")

            bill_values = (
                bill["bill_id"],
                claim["claim_id"],
                bill["source_file"],
                bill["raw_text"],
                vendor,
                bill_number,
                bill_date,
                extracted.get("bill_time"),
                amount,
                extracted.get("category"),
                extracted.get("gst_number"),
                extracted.get("nights"),
                extracted.get("train_class"),
                extracted.get("cab_route_tag"),
                extracted.get("has_alcohol"),
                extracted.get("amount_ambiguous"),
                _currency(extracted.get("currency")),
                Jsonb(extracted)
            )

            cur.execute("SAVEPOINT bill_insert")

            try:

                # Check history and existing bills.
                duplicate_of = find_duplicate_bill(
                    conn,
                    vendor,
                    bill_number,
                    bill_date,
                    amount,
                    exclude_bill_id=bill["bill_id"]
                )

                if duplicate_of:

                    # Store the duplicate instead of skipping it.
                    cur.execute(
                        """
                        INSERT INTO bills (
                            bill_id,
                            claim_id,
                            source_file,
                            raw_text,
                            vendor,
                            bill_number,
                            bill_date,
                            bill_time,
                            amount,
                            category,
                            gst_number,
                            nights,
                            train_class,
                            cab_route_tag,
                            has_alcohol,
                            amount_ambiguous,
                            currency,
                            is_duplicate,
                            duplicate_of,
                            raw_extracted
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            TRUE, %s, %s
                        )
                        """,
                        bill_values[:17] + (
                            duplicate_of,
                            bill_values[17]
                        )
                    )

                else:

                    # Insert as a normal bill.
                    cur.execute(
                        """
                        INSERT INTO bills (
                            bill_id,
                            claim_id,
                            source_file,
                            raw_text,
                            vendor,
                            bill_number,
                            bill_date,
                            bill_time,
                            amount,
                            category,
                            gst_number,
                            nights,
                            train_class,
                            cab_route_tag,
                            has_alcohol,
                            amount_ambiguous,
                            currency,
                            is_duplicate,
                            duplicate_of,
                            raw_extracted
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            FALSE, NULL, %s
                        )
                        """,
                        bill_values
                    )

                cur.execute("RELEASE SAVEPOINT bill_insert")

            except errors.UniqueViolation as error:

                # Recover only from the expected duplicate
                # fingerprint index conflict.
                cur.execute(
                    "ROLLBACK TO SAVEPOINT bill_insert"
                )

                constraint_name = (
                    error.diag.constraint_name
                    if error.diag
                    else None
                )

                if constraint_name != "ux_bills_dup":
                    cur.execute(
                        "RELEASE SAVEPOINT bill_insert"
                    )
                    raise

                # Find the original non-duplicate bill.
                cur.execute(
                    """
                    SELECT bill_id
                    FROM bills
                    WHERE vendor = %s
                      AND bill_number = %s
                      AND bill_date = %s
                      AND amount = %s
                      AND is_duplicate = FALSE
                    ORDER BY bill_id
                    LIMIT 1
                    """,
                    (
                        vendor,
                        bill_number,
                        bill_date,
                        amount
                    )
                )

                original = cur.fetchone()

                if original is None:
                    cur.execute(
                        "RELEASE SAVEPOINT bill_insert"
                    )
                    raise error

                # Store the conflicting bill as a duplicate.
                cur.execute(
                    """
                    INSERT INTO bills (
                        bill_id,
                        claim_id,
                        source_file,
                        raw_text,
                        vendor,
                        bill_number,
                        bill_date,
                        bill_time,
                        amount,
                        category,
                        gst_number,
                        nights,
                        train_class,
                        cab_route_tag,
                        has_alcohol,
                        amount_ambiguous,
                        currency,
                        is_duplicate,
                        duplicate_of,
                        raw_extracted
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        TRUE, %s, %s
                    )
                    """,
                    bill_values[:17] + (
                        original[0],
                        bill_values[17]
                    )
                )

                cur.execute(
                    "RELEASE SAVEPOINT bill_insert"
                )

    return get_claim(conn, claim["claim_id"])  # the stored claim, is_duplicate / duplicate_of set (§3)


# =====================================================
# 4. CALCULATE DAILY MEAL TOTAL USING SQL
# =====================================================

def meal_total_for_day(conn, employee_id, day, claim_id):
    """
    Calculate daily meal spending.

    Includes:
    1. Current claim meal bills.
    2. Earlier claims from the same employee.
    3. Historical meal expenses.

    Excludes duplicate expense bills and exact
    duplicate historical records.
    """

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT COALESCE(SUM(total_amount), 0)
            FROM (

                -- Current claim
                SELECT b.amount AS total_amount
                FROM bills b
                WHERE b.claim_id = %s
                  AND b.bill_date = %s
                  AND LOWER(b.category) = 'meal'
                  AND b.is_duplicate = FALSE

                UNION ALL

                -- Earlier claims from the same employee
                SELECT b.amount AS total_amount
                FROM bills b
                JOIN claims c
                    ON c.claim_id = b.claim_id
                JOIN claims current_claim
                    ON current_claim.claim_id = %s
                WHERE c.employee_id = %s
                  AND b.bill_date = %s
                  AND LOWER(b.category) = 'meal'
                  AND b.is_duplicate = FALSE
                  AND (c.submitted_on, c.claim_id)
                      < (
                          current_claim.submitted_on,
                          current_claim.claim_id
                      )

                UNION ALL

                -- Historical meal expenses.
                -- DISTINCT ON prevents exact copies
                -- from being counted more than once.
                SELECT h.amount AS total_amount
                FROM (
                    SELECT DISTINCT ON (
                        employee_id,
                        claim_date,
                        COALESCE(
                            vendor,
                            'HIST-' || history_id::TEXT
                        ),
                        COALESCE(
                            bill_number,
                            'HIST-' || history_id::TEXT
                        ),
                        amount,
                        category
                    )
                        employee_id,
                        claim_date,
                        amount,
                        category
                    FROM claims_history
                    WHERE employee_id = %s
                      AND claim_date = %s
                      AND LOWER(category) = 'meals'
                    ORDER BY
                        employee_id,
                        claim_date,
                        COALESCE(
                            vendor,
                            'HIST-' || history_id::TEXT
                        ),
                        COALESCE(
                            bill_number,
                            'HIST-' || history_id::TEXT
                        ),
                        amount,
                        category,
                        history_id
                ) h

            ) AS meal_records
            """,
            (
                claim_id,
                day,
                claim_id,
                employee_id,
                day,
                employee_id,
                day
            )
        )

        return cur.fetchone()[0]


# =====================================================
# 5. GET ONE CLAIM
# =====================================================

_CLAIM_FIELDS = (
    "claim_id",
    "employee_id",
    "grade",
    "trip_purpose",
    "travel_start",
    "travel_end",
    "submitted_on",
    "prior_approval_id",
    "manager_note",
)
_EXTRACTED_FIELDS = (
    "vendor",
    "bill_number",
    "bill_date",
    "bill_time",
    "amount",
    "amount_ambiguous",
    "category",
    "gst_number",
    "nights",
    "train_class",
    "cab_route_tag",
    "has_alcohol",
    "currency",
)


def _json_value(value):
    """DATE -> 'YYYY-MM-DD', TIME -> 'HH:MM', NUMERIC -> float; everything else unchanged."""
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, datetime.time):
        return value.strftime("%H:%M")
    if isinstance(value, decimal.Decimal):
        return float(value)
    return value


def get_claim(conn, claim_id):
    """The claim as a contracts/claim.schema.json object, rebuilt from claims + bills, or None.

    Includes manager_note on the claim and currency in each bill's extracted block (v1.1).
    """

    with conn.cursor(row_factory=dict_row) as cur:

        cur.execute(
            """
            SELECT *
            FROM claims
            WHERE claim_id = %s
            """,
            (claim_id,)
        )

        row = cur.fetchone()

        if row is None:
            return None

        cur.execute(
            """
            SELECT *
            FROM bills
            WHERE claim_id = %s
            ORDER BY bill_id
            """,
            (claim_id,)
        )

        bill_rows = cur.fetchall()

    claim = {field: _json_value(row.get(field)) for field in _CLAIM_FIELDS}
    claim["bills"] = []

    for bill in bill_rows:
        extracted = {field: _json_value(bill.get(field)) for field in _EXTRACTED_FIELDS}
        extracted["amount_ambiguous"] = bool(extracted["amount_ambiguous"])  # schema: boolean, not null
        claim["bills"].append({
            "bill_id": bill["bill_id"],
            "source_file": bill["source_file"],
            "raw_text": bill["raw_text"],
            "is_duplicate": bill["is_duplicate"],
            "duplicate_of": bill["duplicate_of"],
            "extracted": extracted,
        })

    return claim


# =====================================================
# 6. GET LATEST DECISION
# =====================================================

def latest_decision(conn, claim_id):
    """The newest decision for a claim in the decision.schema.json shape, or None.

    all_rule_hits comes from the decision's audit_log row.
    """

    with conn.cursor(row_factory=dict_row) as cur:

        cur.execute(
            """
            SELECT d.claim_id, d.decision, d.rule_id, d.reason, d.bill_id, d.model_version,
                   d.decided_at, a.rule_hits AS all_rule_hits
            FROM decisions d
            LEFT JOIN audit_log a ON a.decision_id = d.decision_id
            WHERE d.claim_id = %s
            ORDER BY d.decided_at DESC, d.decision_id DESC
            LIMIT 1
            """,
            (claim_id,)
        )

        row = cur.fetchone()

    if row is None:
        return None
    row["decided_at"] = row["decided_at"].isoformat()
    if row["all_rule_hits"] is None:
        del row["all_rule_hits"]
    return row


# =====================================================
# 7. LIST ALL CLAIM IDS
# =====================================================

def list_claim_ids(conn):
    """All claim IDs in processing order, (submitted_on, claim_id) (contracts/interfaces.md §2)."""

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT claim_id
            FROM claims
            ORDER BY submitted_on, claim_id
            """
        )

        return [row[0] for row in cur.fetchall()]


# =====================================================
# 8. GET CLAIMS BY EMPLOYEE
# =====================================================

def claims_by_employee(conn, employee_id, start, end):
    """The employee's claims submitted in [start, end], then claims_history rows dated in it (JSON-ready dicts)."""

    with conn.cursor(row_factory=dict_row) as cur:

        cur.execute(
            """
            SELECT *
            FROM claims
            WHERE employee_id = %s
              AND submitted_on BETWEEN %s AND %s
            ORDER BY submitted_on, claim_id
            """,
            (employee_id, start, end)
        )

        rows = [{"source": "claim", **row} for row in cur.fetchall()]

        cur.execute(
            """
            SELECT history_id, employee_id, claim_date, vendor, bill_number, amount, category
            FROM claims_history
            WHERE employee_id = %s
              AND claim_date BETWEEN %s AND %s
            ORDER BY claim_date, history_id
            """,
            (employee_id, start, end)
        )

        rows += [{"source": "history", **row} for row in cur.fetchall()]

    return [{k: _json_value(v) for k, v in row.items()} for row in rows]


# =====================================================
# 9. SAVE DECISION AND AUDIT RECORD
# =====================================================

def save_decision(conn, decision, rule_hits, input_hash, actor):
    """
    Save a decision and its audit record.

    actor must be 'api' or 'batch'.
    """

    with conn.cursor() as cur:

        cur.execute(
            """
            INSERT INTO decisions (
                claim_id,
                decision,
                rule_id,
                reason,
                bill_id,
                model_version
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING decision_id
            """,
            (
                decision["claim_id"],
                decision["decision"],
                decision["rule_id"],
                decision.get("reason"),
                decision.get("bill_id"),
                decision.get("model_version")
            )
        )

        decision_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO audit_log (
                decision_id,
                claim_id,
                rule_hits,
                input_hash,
                actor
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                decision_id,
                decision["claim_id"],
                Jsonb(rule_hits),
                input_hash,
                actor
            )
        )

        return decision_id
