-- Manual migration: revision counter for the vendor-signed NDA document.
--
-- This codebase has no migration tool (Base.metadata.create_all only creates
-- MISSING tables and never alters existing ones), so this ALTER on the
-- existing ap.vendor_nda must be applied by hand - exactly like
-- migration_nda_content.sql. Without it, a deployment fails at runtime with:
--     psycopg2.errors.UndefinedColumn:
--     column vendor_nda.signed_document_version does not exist
--
-- WHAT THIS ADDS AND WHY
-- ----------------------
-- A signed NDA can be re-uploaded or replaced (PUT /apm/nda/{nda_id}/signed-document),
-- e.g. when a new procurement requires a different signed NDA from a vendor
-- whose NDA is already COMPLETED. Signed documents used to be stored under a
-- deterministic S3 key, so a re-upload overwrote the previous object. Each
-- revision now gets its own key (...-v{template_version}-r{revision}.pdf;
-- revision 1 keeps the original key), and this column records which revision
-- signed_document_key currently points at.
--
-- No history table is added: earlier revisions' keys, upload times and the
-- replacing user are recorded in ap.audit_log (table_name='vendor_nda',
-- action='NDA_SIGNED_DOCUMENT_REPLACED' / 'NDA_SIGNED_DOCUMENT_UPLOADED',
-- old_values / new_values), the existing NDA history mechanism.
--
-- NOTHING EXISTING IS TOUCHED
-- ---------------------------
-- No status_master row is added, changed or renumbered and no status id is
-- referenced. document_key, signed_document_key and every existing FK and
-- index are left as they are. The only UPDATE is a one-off backfill of the new
-- column for NDAs that already have a signed document (they become revision 1,
-- which is what their unchanged key represents). The column stays nullable:
-- NULL means "no signed document yet".
--
-- Safe to re-run: the ADD is IF NOT EXISTS and the backfill only touches NULLs.

ALTER TABLE ap.vendor_nda
    ADD COLUMN IF NOT EXISTS signed_document_version INTEGER;

UPDATE ap.vendor_nda
SET signed_document_version = 1
WHERE signed_document_version IS NULL
  AND signed_document_key IS NOT NULL;

COMMENT ON COLUMN ap.vendor_nda.signed_document_version IS
    'Revision of the signed document behind signed_document_key (NULL = none uploaded). Previous revisions are kept in S3 and referenced from ap.audit_log.';

-- Verification:
--   SELECT column_name, data_type, is_nullable
--   FROM information_schema.columns
--   WHERE table_schema='ap' AND table_name='vendor_nda'
--     AND column_name = 'signed_document_version';                     -- expect 1 row, nullable
--
--   SELECT count(*) FROM ap.vendor_nda
--   WHERE signed_document_key IS NOT NULL AND signed_document_version IS NULL;  -- expect 0
