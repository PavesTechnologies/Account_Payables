-- GSTR-2B reconciliation, part 2: import metadata + duplicate-file guard, amendments, field-level
-- comparison, more reconciliation statuses, and Finance review with history.
-- Builds on migration_gstr2b.sql. Additive only (existing rows keep working). Safe to re-run.
-- Rollback: migration_gstr2b_reconciliation_rollback.sql.

BEGIN;

-- ---------------------------------------------------------------- import metadata
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS file_sha256     VARCHAR(64);
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS import_status   VARCHAR(30) NOT NULL DEFAULT 'COMPLETED';
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS total_records   INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS success_records INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS failed_records  INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS errors          JSONB;

DO $$ BEGIN
    ALTER TABLE ap.gstr2b_import ADD CONSTRAINT gstr2b_import_status_chk
        CHECK (import_status IN ('COMPLETED', 'COMPLETED_WITH_ERRORS', 'FAILED'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- One current import per return period. Re-importing the file that is already current is refused in
-- the service (file_sha256); restoring an older file of the period is a legitimate re-import.
CREATE UNIQUE INDEX IF NOT EXISTS uq_gstr2b_import_current_period
    ON ap.gstr2b_import (return_period) WHERE is_current;
CREATE INDEX IF NOT EXISTS idx_gstr2b_import_file ON ap.gstr2b_import (return_period, file_sha256);

-- ---------------------------------------------------------------- entries
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS doc_key             VARCHAR(80);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS is_amendment        BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS original_doc_number VARCHAR(60);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS original_doc_date   DATE;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS place_of_supply     VARCHAR(2);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS reverse_charge      BOOLEAN;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS matched_note_id     INTEGER;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS field_comparison    JSONB;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS mismatch_reasons    JSONB;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS review_status       VARCHAR(20);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS reviewed_by         VARCHAR(100);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS reviewed_at         TIMESTAMPTZ;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS review_remarks      VARCHAR(1000);

ALTER TABLE ap.gstr2b_entry DROP CONSTRAINT IF EXISTS gstr2b_entry_status_chk;
ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_status_chk CHECK (match_status IN (
    'MATCHED', 'MISMATCH', 'NOT_IN_BOOKS', 'POTENTIAL_DUPLICATE', 'AMENDED', 'CREDIT_NOTE_MISMATCH', 'REVIEW_REQUIRED'));

DO $$ BEGIN
    ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_review_chk
        CHECK (review_status IS NULL OR review_status IN ('ACCEPTED', 'ON_HOLD'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_note_fk
        FOREIGN KEY (matched_note_id) REFERENCES ap.vendor_note (note_id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Same key as gstr2b_service.norm_doc: upper case, leading zeros dropped from each digit group,
-- then everything but letters and digits removed ('KTPL/26-27/0550' -> 'KTPL2627550').
UPDATE ap.gstr2b_entry
   SET doc_key = regexp_replace(regexp_replace(upper(doc_number), '(^|[^0-9])0+([0-9])', '\1\2', 'g'), '[^A-Z0-9]', '', 'g')
 WHERE doc_key IS NULL;

-- A document appears once per import (an amendment is a separate record of the same document).
CREATE UNIQUE INDEX IF NOT EXISTS uq_gstr2b_entry_doc
    ON ap.gstr2b_entry (import_id, supplier_gstin, doc_type, doc_key, is_amendment);
CREATE INDEX IF NOT EXISTS idx_gstr2b_entry_status ON ap.gstr2b_entry (import_id, match_status);
CREATE INDEX IF NOT EXISTS idx_gstr2b_entry_supplier ON ap.gstr2b_entry (supplier_gstin, doc_key);

-- ---------------------------------------------------------------- review history
CREATE TABLE IF NOT EXISTS ap.gstr2b_review (
    review_id        SERIAL        NOT NULL,
    entry_id         INTEGER       NOT NULL,
    decision         VARCHAR(20)   NOT NULL,
    remarks          VARCHAR(1000) NOT NULL,
    match_status     VARCHAR(20)   NOT NULL,
    previous_review  VARCHAR(20),
    reviewed_by      VARCHAR(100)  NOT NULL,
    reviewed_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT gstr2b_review_pkey PRIMARY KEY (review_id),
    CONSTRAINT gstr2b_review_entry_fk FOREIGN KEY (entry_id) REFERENCES ap.gstr2b_entry (entry_id) ON DELETE CASCADE,
    CONSTRAINT gstr2b_review_decision_chk CHECK (decision IN ('ACCEPTED', 'ON_HOLD', 'CLEARED'))
);
CREATE INDEX IF NOT EXISTS idx_gstr2b_review_entry ON ap.gstr2b_review (entry_id);

COMMIT;
