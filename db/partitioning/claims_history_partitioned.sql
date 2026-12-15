-- Partitioning design for claims_history at 50M rows (docs/data_model.md, "Partitioning design").
--
-- A DEMONSTRATION, not part of `make schema`: it builds claims_history_part, a copy of the loaded
-- claims_history partitioned by month on claim_date, so the plans in db/plans/partition_*.txt can show
-- partition pruning. It leaves claims_history untouched and can be re-run (it drops the copy first).
--
--   docker compose exec -T postgres psql -U claims -d claims < db/partitioning/claims_history_partitioned.sql

DROP TABLE IF EXISTS claims_history_part;

CREATE TABLE claims_history_part (
    history_id  BIGINT        NOT NULL,
    employee_id TEXT          NOT NULL,
    claim_date  DATE          NOT NULL,
    vendor      TEXT          NOT NULL,
    bill_number TEXT          NOT NULL,
    amount      NUMERIC(12,2) NOT NULL CHECK (amount >= 0),
    category    TEXT          NOT NULL,
    PRIMARY KEY (history_id, claim_date)          -- a unique key must include the partition key
) PARTITION BY RANGE (claim_date);

-- One partition per month over the data's range (2023-01 .. 2025-12), plus a default for stray dates.
-- In production a job creates next month's partition ahead of time (or pg_partman does).
DO $$
DECLARE m date := DATE '2023-01-01';
BEGIN
    WHILE m < DATE '2026-01-01' LOOP
        EXECUTE format(
            'CREATE TABLE claims_history_part_%s PARTITION OF claims_history_part FOR VALUES FROM (%L) TO (%L)',
            to_char(m, 'YYYY_MM'), m, (m + INTERVAL '1 month')::date);
        m := (m + INTERVAL '1 month')::date;
    END LOOP;
END $$;
CREATE TABLE claims_history_part_default PARTITION OF claims_history_part DEFAULT;

-- The same two indexes as db/indexes.sql, declared once on the parent: Postgres creates them on every
-- partition (and on partitions added later).
CREATE INDEX idx_hpart_duplicate ON claims_history_part (vendor, bill_number, claim_date, amount);
CREATE INDEX idx_hpart_employee_date_category ON claims_history_part (employee_id, claim_date, category);

INSERT INTO claims_history_part
SELECT history_id, employee_id, claim_date, vendor, bill_number, amount, category FROM claims_history;

ANALYZE claims_history_part;
