-- Rollback of migration_gstr2b_match_index.sql (index only - no data is touched).
DROP INDEX CONCURRENTLY IF EXISTS ap.idx_invoice_number_norm;
