
-- =====================================================
-- VALUEHEALTH AI - PERFORMANCE INDEXES
-- =====================================================

-- 1. Employee claims lookup
CREATE INDEX IF NOT EXISTS idx_claims_employee_submitted
ON claims (employee_id, submitted_on);


-- 2. Bills lookup by claim
CREATE INDEX IF NOT EXISTS idx_bills_claim
ON bills (claim_id);


-- 3. Historical duplicate bill lookup
CREATE INDEX IF NOT EXISTS idx_history_duplicate
ON claims_history (vendor, bill_number, claim_date, amount);


-- 4. Historical employee daily category lookup
CREATE INDEX IF NOT EXISTS idx_history_employee_date_category
ON claims_history (employee_id, claim_date, category);
