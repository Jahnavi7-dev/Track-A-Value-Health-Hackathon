-- 002_v11.sql: policy v1.1 (R14 weekend manager note, R15 INR only). contracts/interfaces.md §2.
--
-- Two new columns, both nullable or defaulted, so existing rows stay valid, nothing is rewritten by hand,
-- and existing queries and indexes keep working. No new index: no query filters on these columns.
-- IF NOT EXISTS: a fresh setup already has both columns from db/schema.sql, and `make schema` applies
-- schema.sql and then every migration, so this file must be safe to run again.

BEGIN;

-- R14: the manager's note explaining a weekend expense (NULL = no note).
ALTER TABLE claims ADD COLUMN IF NOT EXISTS manager_note TEXT NULL;

-- R15: ISO 4217 code of the bill amount; existing bills become 'INR' (missing = INR, claim.schema.json).
ALTER TABLE bills ADD COLUMN IF NOT EXISTS currency TEXT NOT NULL DEFAULT 'INR'
    CHECK (currency ~ '^[A-Z]{3}$');

COMMIT;
