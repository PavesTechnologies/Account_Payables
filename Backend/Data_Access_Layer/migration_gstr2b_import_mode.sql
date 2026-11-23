-- GSTR-2B import modes: OFFICIAL (GST portal Excel / JSON, or the CSV template) vs DEMO (the AP demo Excel
-- template, for demonstrations and testing only).
--
--   gstr2b_import.is_demo  the batch is demo data (import_mode DEMO in the API)
--   gstr2b_entry.is_demo   every record carries the flag of its batch; the composite foreign key below makes
--                          it impossible to put a demo record into an official batch or the other way round
--   one current import per return period AND mode, so a demo import never supersedes the official one
--
-- Official reconciliation, the ITC claim gate (status_by_invoice) and GSTR-3B only ever read is_demo = false.
-- Builds on migration_gstr2b.sql, migration_gstr2b_reconciliation.sql and migration_gst_itc_workflow.sql.
-- Additive: existing rows become OFFICIAL (DEFAULT false). Safe to re-run.
-- Rollback: migration_gstr2b_import_mode_rollback.sql (only after deleting demo imports).

BEGIN;

ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE ap.gstr2b_entry  ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;

-- target of the composite foreign key (import_id alone is already unique)
DO $$ BEGIN
    ALTER TABLE ap.gstr2b_import ADD CONSTRAINT uq_gstr2b_import_id_mode UNIQUE (import_id, is_demo);
EXCEPTION WHEN duplicate_object OR duplicate_table THEN NULL; END $$;

DO $$ BEGIN
    ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_import_mode_fk
        FOREIGN KEY (import_id, is_demo) REFERENCES ap.gstr2b_import (import_id, is_demo) ON DELETE CASCADE;
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- One current import per return period and mode (was: per return period).
DROP INDEX IF EXISTS ap.uq_gstr2b_import_current_period;
CREATE UNIQUE INDEX uq_gstr2b_import_current_period ON ap.gstr2b_import (return_period, is_demo) WHERE is_current;

COMMIT;
