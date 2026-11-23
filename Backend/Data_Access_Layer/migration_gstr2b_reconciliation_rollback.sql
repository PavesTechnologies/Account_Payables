-- Rollback of migration_gstr2b_reconciliation.sql. Drops review history and the added columns;
-- entries with the new statuses are reset to MISMATCH so the original constraint can be restored.
BEGIN;
DROP TABLE IF EXISTS ap.gstr2b_review;

DROP INDEX IF EXISTS ap.uq_gstr2b_entry_doc;
DROP INDEX IF EXISTS ap.idx_gstr2b_entry_status;
DROP INDEX IF EXISTS ap.idx_gstr2b_entry_supplier;
ALTER TABLE ap.gstr2b_entry DROP CONSTRAINT IF EXISTS gstr2b_entry_review_chk;
ALTER TABLE ap.gstr2b_entry DROP CONSTRAINT IF EXISTS gstr2b_entry_note_fk;
ALTER TABLE ap.gstr2b_entry DROP CONSTRAINT IF EXISTS gstr2b_entry_status_chk;
UPDATE ap.gstr2b_entry SET match_status = 'MISMATCH'
 WHERE match_status NOT IN ('MATCHED', 'MISMATCH', 'NOT_IN_BOOKS');
ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_status_chk CHECK (match_status IN ('MATCHED','MISMATCH','NOT_IN_BOOKS'));
ALTER TABLE ap.gstr2b_entry
    DROP COLUMN IF EXISTS doc_key, DROP COLUMN IF EXISTS is_amendment, DROP COLUMN IF EXISTS original_doc_number,
    DROP COLUMN IF EXISTS original_doc_date, DROP COLUMN IF EXISTS place_of_supply, DROP COLUMN IF EXISTS reverse_charge,
    DROP COLUMN IF EXISTS matched_note_id, DROP COLUMN IF EXISTS field_comparison, DROP COLUMN IF EXISTS mismatch_reasons,
    DROP COLUMN IF EXISTS review_status, DROP COLUMN IF EXISTS reviewed_by, DROP COLUMN IF EXISTS reviewed_at,
    DROP COLUMN IF EXISTS review_remarks;

DROP INDEX IF EXISTS ap.uq_gstr2b_import_current_period;
DROP INDEX IF EXISTS ap.idx_gstr2b_import_file;
ALTER TABLE ap.gstr2b_import DROP CONSTRAINT IF EXISTS gstr2b_import_status_chk;
ALTER TABLE ap.gstr2b_import
    DROP COLUMN IF EXISTS file_sha256, DROP COLUMN IF EXISTS import_status, DROP COLUMN IF EXISTS total_records,
    DROP COLUMN IF EXISTS success_records, DROP COLUMN IF EXISTS failed_records, DROP COLUMN IF EXISTS errors;
COMMIT;
