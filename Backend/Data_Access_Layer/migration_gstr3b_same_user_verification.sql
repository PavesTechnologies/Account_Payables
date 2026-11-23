-- GSTR-3B: the Finance Executive who recorded a filing may verify it (single-Finance-Executive organisation,
-- 2026-11-18). Supersedes migration_gstr3b_strict_maker_checker.sql. Run after migration_gstr3b_self_verification.sql.
--
--   drops   gstr3b_filing_verifier_chk          CHECK (verified_by IS NULL OR verified_by <> recorded_by)
--   drops   gstr3b_filing_self_verified_chk     CHECK (NOT self_verified)                 (if it was ever added)
--   adds    gstr3b_filing_self_verified_flag_chk
--           CHECK (self_verified = (verified_by IS NOT NULL AND verified_by = recorded_by))
--           self_verified is true exactly when the recorder verified the filing - the audit fact can never be
--           missing or wrong. Every existing row already satisfies it (self_verified was always false and no
--           filing was verified by its recorder), so it validates without touching data.
--
-- Recorder, verifier and both timestamps stay on the row; no data is modified. Touches only ap.gstr3b_filing.
-- Safe to re-run. Rollback: migration_gstr3b_same_user_verification_rollback.sql.
BEGIN;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'ap' AND table_name = 'gstr3b_filing'
                   AND column_name = 'self_verified') THEN
        RAISE EXCEPTION 'ap.gstr3b_filing.self_verified is missing - run migration_gstr3b_self_verification.sql first';
    END IF;
END $$;

ALTER TABLE ap.gstr3b_filing DROP CONSTRAINT IF EXISTS gstr3b_filing_verifier_chk;
ALTER TABLE ap.gstr3b_filing DROP CONSTRAINT IF EXISTS gstr3b_filing_self_verified_chk;

DO $$ BEGIN
    ALTER TABLE ap.gstr3b_filing ADD CONSTRAINT gstr3b_filing_self_verified_flag_chk
        CHECK (self_verified = (verified_by IS NOT NULL AND verified_by = recorded_by));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

COMMIT;
