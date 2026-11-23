-- GSTR-2B matching: index the normalised document number of AP invoices.
--
-- Gstr2bService._books() reads only the invoices a GSTR-2B import can match: the suppliers' invoices (by GSTIN, already
-- indexed: idx_invoice_gst_supplier) and invoices of any supplier with the same normalised number - to flag a document
-- booked under another GSTIN. That second lookup uses the expression below (gstr2b_service.norm_doc_sql, the same
-- expression migration_gstr2b_reconciliation.sql uses for gstr2b_entry.doc_key); this index lets it avoid a full scan.
--
-- OPTIONAL and index-only: the application works the same without it (only slower on a large ledger). No data or
-- column changes. CONCURRENTLY, so the live application keeps writing invoices while it builds - which is also why
-- there is no BEGIN / COMMIT (CREATE INDEX CONCURRENTLY cannot run inside a transaction). Safe to re-run.
-- Rollback: migration_gstr2b_match_index_rollback.sql.

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_invoice_number_norm
    ON ap.invoice ((regexp_replace(regexp_replace(upper(invoice_number), '(^|[^0-9])0+([0-9])', '\1\2', 'g'),
                                   '[^A-Z0-9]', '', 'g')));
