-- SUPERSEDED (2026-11-18): the recorder may now verify their own filing - use migration_gstr3b_same_user_verification.sql
-- (rollback: migration_gstr3b_same_user_verification_rollback.sql). Do not run this file on a database that has it.
--
-- GSTR-3B strict maker-checker, enforced in the database. Run after migration_gstr3b_self_verification.sql.
--
--   gstr3b_filing_verifier_chk       CHECK (verified_by IS NULL OR verified_by <> recorded_by)
--                                    the recorder never verifies their own filing. Re-asserted with exactly this
--                                    definition, so a database that once ran the retired relaxed check (demo
--                                    self-verification) becomes strict again; where it is already strict this
--                                    changes nothing.
--   gstr3b_filing_self_verified_chk  CHECK (NOT self_verified)
--                                    demo self-verification is retired - the flag can never be set.
--
-- Refuses to run (nothing changes) while any filing violates either rule - such rows need a decision by Finance,
-- never an automatic fix. Touches only ap.gstr3b_filing; no data is modified. Safe to re-run.
-- Rollback: migration_gstr3b_strict_maker_checker_rollback.sql.
BEGIN;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'ap' AND table_name = 'gstr3b_filing'
                   AND column_name = 'self_verified') THEN
        RAISE EXCEPTION 'ap.gstr3b_filing.self_verified is missing - run migration_gstr3b_self_verification.sql first';
    END IF;
    IF EXISTS (SELECT 1 FROM ap.gstr3b_filing WHERE self_verified OR verified_by = recorded_by) THEN
        RAISE EXCEPTION 'GSTR-3B filings verified by their recorder or flagged self_verified exist - resolve them first';
    END IF;
END $$;

ALTER TABLE ap.gstr3b_filing DROP CONSTRAINT IF EXISTS gstr3b_filing_verifier_chk;
ALTER TABLE ap.gstr3b_filing ADD CONSTRAINT gstr3b_filing_verifier_chk CHECK (verified_by IS NULL OR verified_by <> recorded_by);

DO $$ BEGIN
    ALTER TABLE ap.gstr3b_filing ADD CONSTRAINT gstr3b_filing_self_verified_chk CHECK (NOT self_verified);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

COMMIT;
