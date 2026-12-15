
-- =====================================================
-- VALUEHEALTH AI - PERFORMANCE INDEXES
-- =====================================================

-- 1. Employee claims lookup: DROPPED (not used by its query).
-- idx_claims_employee_submitted ON claims (employee_id, submitted_on) was measured for
-- claims_by_employee and the planner kept a Seq Scan with and without it (claims has 114 rows,
-- one page): db/plans/idx_claims_employee_submitted_{before,after}.txt. An index no query uses
-- only costs writes, so it isn't created. Re-add it, with new plans, when claims grows enough for
-- the planner to choose it.


-- 2. Bills lookup by claim
CREATE INDEX IF NOT EXISTS idx_bills_claim
ON bills (claim_id);


-- 3. Historical duplicate bill lookup
CREATE INDEX IF NOT EXISTS idx_history_duplicate
ON claims_history (vendor, bill_number, claim_date, amount);


-- 4. Historical employee daily category lookup
CREATE INDEX IF NOT EXISTS idx_history_employee_date_category
ON claims_history (employee_id, claim_date, category);
