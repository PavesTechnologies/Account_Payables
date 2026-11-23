-- Rollback of migration_gstr3b_same_user_verification.sql: back to strict maker-checker (a different user must
-- verify). Refuses to run (nothing changes) while any filing was verified by its recorder - those are real,
-- audited verifications and are never rewritten; Finance decides what to do with them first. No data is modified.
BEGIN;

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM ap.gstr3b_filing WHERE self_verified OR verified_by = recorded_by) THEN
        RAISE EXCEPTION 'GSTR-3B filings verified by their recorder exist - strict maker-checker cannot be restored';
    END IF;
END $$;

ALTER TABLE ap.gstr3b_filing DROP CONSTRAINT IF EXISTS gstr3b_filing_self_verified_flag_chk;
ALTER TABLE ap.gstr3b_filing DROP CONSTRAINT IF EXISTS gstr3b_filing_verifier_chk;
ALTER TABLE ap.gstr3b_filing ADD CONSTRAINT gstr3b_filing_verifier_chk CHECK (verified_by IS NULL OR verified_by <> recorded_by);
DO $$ BEGIN
    ALTER TABLE ap.gstr3b_filing ADD CONSTRAINT gstr3b_filing_self_verified_chk CHECK (NOT self_verified);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

COMMIT;
