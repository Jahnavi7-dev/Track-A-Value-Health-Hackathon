"""Capture before/after query plans for every index in db/indexes.sql (evidence for docs/data_model.md).

For each index: drop all indexes from db/indexes.sql, ANALYZE, EXPLAIN (ANALYZE, BUFFERS) the query
that index is for -> db/plans/<index>_before.txt; create that index, ANALYZE, EXPLAIN again ->
db/plans/<index>_after.txt. Then meal_total_for_day with no indexes -> meal_total_for_day_before.txt
and with every index -> meal_total_for_day_after.txt.

- The queries are the ones src/db/queries.py runs, with parameters taken from real rows, so every
  query finds data (a plan for a value that doesn't exist proves little).
- Each EXPLAIN runs 3 times and the 3rd is kept, so before and after are both measured warm.
- An index is "used" if its name appears in its after-plan. Unused indexes are reported, not dropped
  here: dropping is a decision recorded in db/indexes.sql.
- Leaves the database with every index in db/indexes.sql created.

Needs a loaded database (schema, claims, 50K history):
    DATABASE_URL=postgresql://claims:claims@localhost:5433/claims python scripts/capture_plans.py
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
PLANS = ROOT / "db" / "plans"
INDEXES_SQL = ROOT / "db" / "indexes.sql"
RUNS = 3

# Same SQL as src/db/queries.py.
Q_CLAIMS_BY_EMPLOYEE = """
SELECT * FROM claims
WHERE employee_id = %(employee_id)s AND submitted_on BETWEEN %(start)s AND %(end)s
ORDER BY submitted_on, claim_id"""

Q_BILLS_OF_CLAIM = """
SELECT * FROM bills WHERE claim_id = %(claim_id)s ORDER BY bill_id"""

Q_HISTORY_DUPLICATE = """
SELECT history_id FROM claims_history
WHERE vendor = %(vendor)s AND bill_number = %(bill_number)s AND claim_date = %(day)s AND amount = %(amount)s
ORDER BY history_id LIMIT 1"""

Q_MEAL_TOTAL = """
SELECT COALESCE(SUM(total_amount), 0)
FROM (
    SELECT b.amount AS total_amount
    FROM bills b
    WHERE b.claim_id = %(claim_id)s AND b.bill_date = %(day)s AND LOWER(b.category) = 'meal' AND b.is_duplicate = FALSE
    UNION ALL
    SELECT b.amount AS total_amount
    FROM bills b
    JOIN claims c ON c.claim_id = b.claim_id
    JOIN claims current_claim ON current_claim.claim_id = %(claim_id)s
    WHERE c.employee_id = %(employee_id)s AND b.bill_date = %(day)s AND LOWER(b.category) = 'meal'
      AND b.is_duplicate = FALSE
      AND (c.submitted_on, c.claim_id) < (current_claim.submitted_on, current_claim.claim_id)
    UNION ALL
    SELECT h.amount AS total_amount
    FROM (
        SELECT DISTINCT ON (employee_id, claim_date, COALESCE(vendor, 'HIST-' || history_id::TEXT),
                            COALESCE(bill_number, 'HIST-' || history_id::TEXT), amount, category)
            employee_id, claim_date, amount, category
        FROM claims_history
        WHERE employee_id = %(employee_id)s AND claim_date = %(day)s AND LOWER(category) = 'meals'
        ORDER BY employee_id, claim_date, COALESCE(vendor, 'HIST-' || history_id::TEXT),
                 COALESCE(bill_number, 'HIST-' || history_id::TEXT), amount, category, history_id
    ) h
) totals"""


def index_definitions() -> dict[str, str]:
    """{index name: CREATE INDEX statement} from db/indexes.sql, in file order."""
    sql = re.sub(r"--[^\n]*", "", INDEXES_SQL.read_text(encoding="utf-8"))
    out = {}
    for stmt in (s.strip() for s in sql.split(";")):
        m = re.match(r"CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+(\w+)", stmt, re.IGNORECASE)
        if m:
            out[m.group(1)] = " ".join(stmt.split())
    return out


def sample_params(cur) -> dict:
    """Parameters from real rows, so every query finds something."""
    cur.execute(
        "SELECT employee_id, MIN(submitted_on), MAX(submitted_on) FROM claims WHERE employee_id IS NOT NULL "
        "GROUP BY employee_id ORDER BY COUNT(*) DESC, employee_id LIMIT 1"
    )
    employee_id, start, end = cur.fetchone()
    cur.execute("SELECT claim_id FROM bills GROUP BY claim_id ORDER BY COUNT(*) DESC, claim_id LIMIT 1")
    claim_id = cur.fetchone()[0]
    cur.execute(
        "SELECT vendor, bill_number, claim_date, amount FROM claims_history "
        "GROUP BY vendor, bill_number, claim_date, amount HAVING COUNT(*) > 1 ORDER BY 1, 2 LIMIT 1"
    )
    vendor, bill_number, dup_day, amount = cur.fetchone()
    cur.execute(
        "SELECT employee_id, claim_date FROM claims_history WHERE category = 'Meals' "
        "GROUP BY employee_id, claim_date ORDER BY COUNT(*) DESC, employee_id, claim_date LIMIT 1"
    )
    meal_employee, meal_day = cur.fetchone()
    return {
        "claims_by_employee": {"employee_id": employee_id, "start": start, "end": end},
        "bills_of_claim": {"claim_id": claim_id},
        "history_duplicate": {"vendor": vendor, "bill_number": bill_number, "day": dup_day, "amount": amount},
        "meal_total": {"claim_id": claim_id, "employee_id": meal_employee, "day": meal_day},
    }


def explain(cur, query: str, params: dict) -> str:
    for _ in range(RUNS):
        cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + query, params)
        lines = [row[0] for row in cur.fetchall()]
    return "\n".join(lines) + "\n"


def summary(plan: str) -> tuple[str, str]:
    """(scan types used, execution time)."""
    scans = sorted(set(re.findall(r"((?:Parallel )?(?:Seq|Index Only|Index|Bitmap Heap|Bitmap Index) Scan)", plan)))
    time = re.search(r"Execution Time: ([\d.]+) ms", plan)
    return ", ".join(scans), (time.group(1) + " ms") if time else "?"


def main() -> int:
    url = os.environ.get("DATABASE_URL", "postgresql://claims:claims@localhost:5433/claims")
    indexes = index_definitions()
    PLANS.mkdir(parents=True, exist_ok=True)

    with psycopg.connect(url, autocommit=True) as conn, conn.cursor() as cur:
        params = sample_params(cur)
        targets = {  # index -> (query, params) it is meant to serve
            "idx_claims_employee_submitted": (Q_CLAIMS_BY_EMPLOYEE, params["claims_by_employee"]),
            "idx_bills_claim": (Q_BILLS_OF_CLAIM, params["bills_of_claim"]),
            "idx_history_duplicate": (Q_HISTORY_DUPLICATE, params["history_duplicate"]),
            "idx_history_employee_date_category": (Q_MEAL_TOTAL, params["meal_total"]),
        }
        missing = set(indexes) - set(targets)
        if missing:
            raise SystemExit(f"No query mapped for {sorted(missing)} in db/indexes.sql")

        def drop_all():
            for name in indexes:
                cur.execute(sql.SQL("DROP INDEX IF EXISTS {}").format(sql.Identifier(name)))
            cur.execute("ANALYZE")

        rows = []
        for name, create in indexes.items():
            query, p = targets[name]
            drop_all()
            before = explain(cur, query, p)
            cur.execute(create)
            cur.execute("ANALYZE")
            after = explain(cur, query, p)
            (PLANS / f"{name}_before.txt").write_text(before, encoding="utf-8")
            (PLANS / f"{name}_after.txt").write_text(after, encoding="utf-8")
            rows.append((name, *summary(before), *summary(after), name in after))

        drop_all()
        meal_before = explain(cur, Q_MEAL_TOTAL, params["meal_total"])
        for create in indexes.values():
            cur.execute(create)
        cur.execute("ANALYZE")
        meal_after = explain(cur, Q_MEAL_TOTAL, params["meal_total"])
        (PLANS / "meal_total_for_day_before.txt").write_text(meal_before, encoding="utf-8")
        (PLANS / "meal_total_for_day_after.txt").write_text(meal_after, encoding="utf-8")
        used_in_meal = [n for n in indexes if n in meal_after]

        cur.execute(
            "SELECT (SELECT COUNT(*) FROM claims), (SELECT COUNT(*) FROM bills), (SELECT COUNT(*) FROM claims_history)"
        )
        n_claims, n_bills, n_history = cur.fetchone()

    print(f"rows: claims={n_claims} bills={n_bills} claims_history={n_history}")
    print("params:", {k: {kk: str(vv) for kk, vv in v.items()} for k, v in params.items()})
    print(f"{'index':<36} {'before':<28} {'after':<40} used")
    for name, b_scan, b_time, a_scan, a_time, used in rows:
        print(f"{name:<36} {b_scan + ' ' + b_time:<28} {a_scan + ' ' + a_time:<40} {'yes' if used else 'NO'}")
    print(
        f"{'meal_total_for_day':<36} {' '.join(summary(meal_before)):<28} {' '.join(summary(meal_after)):<40} "
        f"{', '.join(used_in_meal) or 'no index'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
