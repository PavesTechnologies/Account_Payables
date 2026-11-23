-- SUPERSEDED (2026-11-18): the recorder may now verify their own filing - use migration_gstr3b_same_user_verification.sql
-- (rollback: migration_gstr3b_same_user_verification_rollback.sql). Do not run this file on a database that has it.
--
-- Rollback of migration_gstr3b_strict_maker_checker.sql: drops gstr3b_filing_self_verified_chk only.
-- gstr3b_filing_verifier_chk is deliberately left strict (verified_by IS NULL OR verified_by <> recorded_by) -
-- maker-checker is never relaxed by a rollback. No data is modified.
BEGIN;

ALTER TABLE ap.gstr3b_filing DROP CONSTRAINT IF EXISTS gstr3b_filing_self_verified_chk;

COMMIT;
