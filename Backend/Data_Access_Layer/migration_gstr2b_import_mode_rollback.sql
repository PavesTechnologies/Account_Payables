-- Rollback of migration_gstr2b_import_mode.sql.
-- Demo imports must be removed first (their entries and reviews cascade): the restored index allows only one
-- current import per return period, and without is_demo demo data would be indistinguishable from official data.
--   DELETE FROM ap.gstr2b_import WHERE is_demo;

BEGIN;

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM ap.gstr2b_import WHERE is_demo) THEN
        RAISE EXCEPTION 'Demo GSTR-2B imports exist - delete them first: DELETE FROM ap.gstr2b_import WHERE is_demo';
    END IF;
END $$;

DROP INDEX IF EXISTS ap.uq_gstr2b_import_current_period;
CREATE UNIQUE INDEX uq_gstr2b_import_current_period ON ap.gstr2b_import (return_period) WHERE is_current;

ALTER TABLE ap.gstr2b_entry  DROP CONSTRAINT IF EXISTS gstr2b_entry_import_mode_fk;
ALTER TABLE ap.gstr2b_import DROP CONSTRAINT IF EXISTS uq_gstr2b_import_id_mode;
ALTER TABLE ap.gstr2b_entry  DROP COLUMN IF EXISTS is_demo;
ALTER TABLE ap.gstr2b_import DROP COLUMN IF EXISTS is_demo;

COMMIT;
