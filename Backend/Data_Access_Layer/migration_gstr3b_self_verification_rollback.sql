-- Rollback of migration_gstr3b_self_verification.sql (column only): drops self_verified. Its constraint
-- gstr3b_filing_self_verified_chk (migration_gstr3b_strict_maker_checker.sql) goes with the column. The strict
-- verifier check is (re)asserted, so a database that once ran the retired relaxed version ends up strict too.
-- Refuses to run while any filing is flagged self_verified or verified by its recorder.
BEGIN;

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'ap' AND table_name = 'gstr3b_filing'
               AND column_name = 'self_verified')
       AND EXISTS (SELECT 1 FROM ap.gstr3b_filing WHERE self_verified) THEN
        RAISE EXCEPTION 'Self-verified GSTR-3B filings exist - they would violate the maker-checker check';
    END IF;
END $$;

ALTER TABLE ap.gstr3b_filing DROP CONSTRAINT IF EXISTS gstr3b_filing_verifier_chk;
ALTER TABLE ap.gstr3b_filing ADD CONSTRAINT gstr3b_filing_verifier_chk CHECK (verified_by IS NULL OR verified_by <> recorded_by);
ALTER TABLE ap.gstr3b_filing DROP COLUMN IF EXISTS self_verified;

COMMIT;
