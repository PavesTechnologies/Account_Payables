-- Rollback of migration_gst_itc_workflow.sql. Drops GSTR-3B filings and ITC allocations (their history
-- is lost - take a backup first) and the added columns. Rows using the new status values are mapped back
-- to the closest original value so the original constraints can be restored:
--   invoice_gst.itc_eligibility INELIGIBLE -> NOT_CLAIMABLE, REQUIRES_CLARIFICATION -> REVIEW
--   invoice_gst.itc_status PARTIALLY_CLAIMED -> CLAIMED
--   gstr2b_entry.match_status PARTIALLY_MATCHED -> MISMATCH
BEGIN;
DROP TABLE IF EXISTS ap.itc_claim_allocation;
DROP TABLE IF EXISTS ap.gstr3b_filing;

DROP INDEX IF EXISTS ap.idx_invoice_gst_approval;
ALTER TABLE ap.invoice_gst DROP CONSTRAINT IF EXISTS invoice_gst_approval_chk;
ALTER TABLE ap.invoice_gst DROP CONSTRAINT IF EXISTS invoice_gst_eligible_amounts_chk;
ALTER TABLE ap.invoice_gst DROP CONSTRAINT IF EXISTS invoice_gst_eligibility_chk;
ALTER TABLE ap.invoice_gst DROP CONSTRAINT IF EXISTS invoice_gst_status_chk;
UPDATE ap.invoice_gst SET itc_eligibility = 'NOT_CLAIMABLE' WHERE itc_eligibility = 'INELIGIBLE';
UPDATE ap.invoice_gst SET itc_eligibility = 'REVIEW' WHERE itc_eligibility = 'REQUIRES_CLARIFICATION';
UPDATE ap.invoice_gst SET itc_status = 'CLAIMED' WHERE itc_status = 'PARTIALLY_CLAIMED';
ALTER TABLE ap.invoice_gst ALTER COLUMN itc_eligibility TYPE VARCHAR(20);
ALTER TABLE ap.invoice_gst ADD CONSTRAINT invoice_gst_eligibility_chk
    CHECK (itc_eligibility IN ('ELIGIBLE','REVIEW','BLOCKED','NOT_CLAIMABLE'));
ALTER TABLE ap.invoice_gst ADD CONSTRAINT invoice_gst_status_chk
    CHECK (itc_status IN ('PENDING','CLAIMED','REVERSED','NOT_CLAIMABLE'));
ALTER TABLE ap.invoice_gst
    DROP COLUMN IF EXISTS eligible_igst, DROP COLUMN IF EXISTS eligible_cgst, DROP COLUMN IF EXISTS eligible_sgst,
    DROP COLUMN IF EXISTS eligible_cess, DROP COLUMN IF EXISTS eligibility_reviewed_at, DROP COLUMN IF EXISTS eligibility_comments,
    DROP COLUMN IF EXISTS approval_status, DROP COLUMN IF EXISTS approval_period, DROP COLUMN IF EXISTS approved_igst,
    DROP COLUMN IF EXISTS approved_cgst, DROP COLUMN IF EXISTS approved_sgst, DROP COLUMN IF EXISTS approved_cess,
    DROP COLUMN IF EXISTS approved_by, DROP COLUMN IF EXISTS approved_at, DROP COLUMN IF EXISTS approval_comments;

ALTER TABLE ap.gstr2b_entry DROP CONSTRAINT IF EXISTS gstr2b_entry_mapping_chk;
ALTER TABLE ap.gstr2b_entry DROP CONSTRAINT IF EXISTS gstr2b_entry_status_chk;
UPDATE ap.gstr2b_entry SET match_status = 'MISMATCH' WHERE match_status = 'PARTIALLY_MATCHED';
ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_status_chk CHECK (match_status IN (
    'MATCHED', 'MISMATCH', 'NOT_IN_BOOKS', 'POTENTIAL_DUPLICATE', 'AMENDED', 'CREDIT_NOTE_MISMATCH', 'REVIEW_REQUIRED'));
ALTER TABLE ap.gstr2b_entry
    DROP COLUMN IF EXISTS section, DROP COLUMN IF EXISTS source_row, DROP COLUMN IF EXISTS irn, DROP COLUMN IF EXISTS irn_date,
    DROP COLUMN IF EXISTS source_type, DROP COLUMN IF EXISTS supplier_return_period, DROP COLUMN IF EXISTS applicable_tax_rate_pct,
    DROP COLUMN IF EXISTS itc_reversal, DROP COLUMN IF EXISTS source_values, DROP COLUMN IF EXISTS mapping_source,
    DROP COLUMN IF EXISTS mapped_by, DROP COLUMN IF EXISTS mapped_at, DROP COLUMN IF EXISTS mapping_comments;

DROP INDEX IF EXISTS ap.idx_gstr2b_import_fy;
ALTER TABLE ap.gstr2b_import DROP COLUMN IF EXISTS financial_year, DROP COLUMN IF EXISTS skipped_records;
COMMIT;
