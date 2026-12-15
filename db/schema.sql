
-- =====================================================
-- VALUEHEALTH AI - DATABASE SCHEMA
-- =====================================================

-- 0. BILL ID SEQUENCE

CREATE SEQUENCE IF NOT EXISTS bill_id_seq START 1;


-- =====================================================
-- 1. CLAIMS
-- =====================================================

CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    employee_id TEXT,
    grade TEXT CHECK (grade IN ('G1', 'G2', 'G3')),
    trip_purpose TEXT,
    travel_start DATE,
    travel_end DATE,
    submitted_on DATE NOT NULL,
    prior_approval_id TEXT,
    manager_note TEXT,  -- v1.1, R14 (db/migrations/002_v11.sql)

    CHECK (
        travel_start IS NULL
        OR travel_end IS NULL
        OR travel_end >= travel_start
    )
);


-- =====================================================
-- 2. BILLS
-- =====================================================

CREATE TABLE IF NOT EXISTS bills (
    bill_id TEXT PRIMARY KEY,

    claim_id TEXT NOT NULL
        REFERENCES claims(claim_id)
        ON DELETE CASCADE,

    source_file TEXT NOT NULL,
    raw_text TEXT NOT NULL,

    vendor TEXT,
    bill_number TEXT,
    bill_date DATE,
    bill_time TIME,

    amount NUMERIC(12,2)
        CHECK (amount IS NULL OR amount >= 0),

    category TEXT CHECK (
        category IN ('meal', 'cab', 'hotel', 'train')
        OR category IS NULL
    ),

    gst_number TEXT,

    nights INTEGER
        CHECK (nights IS NULL OR nights >= 1),

    train_class TEXT CHECK (
        train_class IN ('SL', '3A', '2A', '1A', 'CC', 'EC')
        OR train_class IS NULL
    ),

    cab_route_tag TEXT CHECK (
        cab_route_tag IN ('airport', 'railway_station', 'other')
        OR cab_route_tag IS NULL
    ),

    has_alcohol BOOLEAN,
    amount_ambiguous BOOLEAN,

    -- v1.1, R15 (db/migrations/002_v11.sql): ISO 4217 code; missing = INR
    currency TEXT NOT NULL DEFAULT 'INR'
        CHECK (currency ~ '^[A-Z]{3}$'),

    is_duplicate BOOLEAN NOT NULL DEFAULT FALSE,
    duplicate_of TEXT,

    raw_extracted JSONB,

    CHECK (
        NOT is_duplicate
        OR duplicate_of IS NOT NULL
    )
);


-- =====================================================
-- 3. DECISIONS
-- =====================================================

CREATE TABLE IF NOT EXISTS decisions (
    decision_id BIGSERIAL PRIMARY KEY,

    claim_id TEXT NOT NULL
        REFERENCES claims(claim_id),

    decision TEXT NOT NULL CHECK (
        decision IN ('APPROVE', 'REJECT', 'NEEDS_INFO')
    ),

    rule_id TEXT NOT NULL,
    reason TEXT,

    bill_id TEXT REFERENCES bills(bill_id),

    model_version TEXT,

    decided_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- =====================================================
-- 4. AUDIT LOG
-- =====================================================

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id BIGSERIAL PRIMARY KEY,

    decision_id BIGINT NOT NULL
        REFERENCES decisions(decision_id),

    claim_id TEXT NOT NULL
        REFERENCES claims(claim_id),

    rule_hits JSONB,
    input_hash TEXT,

    actor TEXT NOT NULL CHECK (
        actor IN ('api', 'batch')
    ),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- =====================================================
-- 5. CLAIMS HISTORY
-- =====================================================

CREATE TABLE IF NOT EXISTS claims_history (
    history_id BIGSERIAL PRIMARY KEY,

    employee_id TEXT NOT NULL,
    claim_date DATE NOT NULL,
    vendor TEXT NOT NULL,
    bill_number TEXT NOT NULL,

    amount NUMERIC(12,2) NOT NULL
        CHECK (amount >= 0),

    category TEXT NOT NULL
);


-- =====================================================
-- 6. DUPLICATE BILL PROTECTION
-- =====================================================

CREATE UNIQUE INDEX IF NOT EXISTS ux_bills_dup
ON bills (vendor, bill_number, bill_date, amount)
WHERE
    is_duplicate = FALSE
    AND vendor IS NOT NULL
    AND bill_number IS NOT NULL;
