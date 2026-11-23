-- GSTR-3B: self_verified column (column only). Run after migration_gst_itc_workflow.sql, then run
-- migration_gstr3b_strict_maker_checker.sql.
--
-- HISTORY - RETIRED CONTENT (2026-11-17). The first version of this file also replaced gstr3b_filing_verifier_chk
-- with a relaxed check that let the recorder verify their own filing when the row was flagged self_verified
-- (GSTR3B_DEMO_SELF_VERIFICATION demo mode). That version was never applied to the shared database: on 2026-11-17
-- only the column below was added there (approved "Option A"), and demo self-verification was retired. It must not
-- be reintroduced - maker-checker stays strict (SUPERSEDED 2026-11-18 by migration_gstr3b_same_user_verification.sql):
--   gstr3b_filing_verifier_chk       CHECK (verified_by IS NULL OR verified_by <> recorded_by)   (unchanged here)
--   gstr3b_filing_self_verified_chk  CHECK (NOT self_verified)          (migration_gstr3b_strict_maker_checker.sql)
-- This file therefore only adds the column the application reads; it never touches a constraint. Safe to re-run.
-- Rollback: migration_gstr3b_self_verification_rollback.sql.
BEGIN;

ALTER TABLE ap.gstr3b_filing ADD COLUMN IF NOT EXISTS self_verified BOOLEAN NOT NULL DEFAULT FALSE;

COMMIT;
