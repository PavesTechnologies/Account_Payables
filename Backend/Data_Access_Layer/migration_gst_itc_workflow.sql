-- GST input credit workflow, part 3: GSTR-2B Excel source fields + financial year, partial match and
-- manual mapping, ITC eligibility review (partial / clarification), internal approval for GSTR-3B, and
-- actual GSTR-3B filing + invoice / component-level claim, reversal and re-claim allocations.
-- Builds on migration_invoice_gst.sql, migration_gstr2b.sql and migration_gstr2b_reconciliation.sql.
-- Additive only: no existing row is changed except constraint widening. Safe to re-run.
-- Rollback: migration_gst_itc_workflow_rollback.sql.

BEGIN;

-- ---------------------------------------------------------------- GSTR-2B import / documents
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS financial_year  VARCHAR(7);
ALTER TABLE ap.gstr2b_import ADD COLUMN IF NOT EXISTS skipped_records INTEGER NOT NULL DEFAULT 0;
UPDATE ap.gstr2b_import
   SET financial_year = CASE WHEN EXTRACT(MONTH FROM return_period) >= 4
                             THEN EXTRACT(YEAR FROM return_period)::int || '-' || lpad(mod(EXTRACT(YEAR FROM return_period)::int + 1, 100)::text, 2, '0')
                             ELSE (EXTRACT(YEAR FROM return_period)::int - 1) || '-' || lpad(mod(EXTRACT(YEAR FROM return_period)::int, 100)::text, 2, '0') END
 WHERE financial_year IS NULL;
CREATE INDEX IF NOT EXISTS idx_gstr2b_import_fy ON ap.gstr2b_import (financial_year);

ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS section                VARCHAR(40);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS source_row             INTEGER;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS irn                    VARCHAR(64);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS irn_date               DATE;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS source_type            VARCHAR(30);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS supplier_return_period VARCHAR(10);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS applicable_tax_rate_pct NUMERIC(5,2);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS itc_reversal           BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS source_values          JSONB;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS mapping_source         VARCHAR(10) NOT NULL DEFAULT 'AUTO';
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS mapped_by              VARCHAR(100);
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS mapped_at              TIMESTAMPTZ;
ALTER TABLE ap.gstr2b_entry ADD COLUMN IF NOT EXISTS mapping_comments       VARCHAR(1000);

ALTER TABLE ap.gstr2b_entry DROP CONSTRAINT IF EXISTS gstr2b_entry_status_chk;
ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_status_chk CHECK (match_status IN (
    'MATCHED', 'PARTIALLY_MATCHED', 'MISMATCH', 'NOT_IN_BOOKS', 'POTENTIAL_DUPLICATE', 'AMENDED',
    'CREDIT_NOTE_MISMATCH', 'REVIEW_REQUIRED'));
DO $$ BEGIN
    ALTER TABLE ap.gstr2b_entry ADD CONSTRAINT gstr2b_entry_mapping_chk CHECK (mapping_source IN ('AUTO', 'MANUAL'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ---------------------------------------------------------------- ITC register: eligibility + approval
-- 'REQUIRES_CLARIFICATION' is 22 characters: widen (varchar widening is a catalog-only change, no rewrite)
ALTER TABLE ap.invoice_gst ALTER COLUMN itc_eligibility TYPE VARCHAR(30);
ALTER TABLE ap.invoice_gst DROP CONSTRAINT IF EXISTS invoice_gst_eligibility_chk;
ALTER TABLE ap.invoice_gst ADD CONSTRAINT invoice_gst_eligibility_chk CHECK (itc_eligibility IN (
    'ELIGIBLE', 'REVIEW', 'BLOCKED', 'NOT_CLAIMABLE', 'INELIGIBLE', 'REQUIRES_CLARIFICATION'));
ALTER TABLE ap.invoice_gst DROP CONSTRAINT IF EXISTS invoice_gst_status_chk;
ALTER TABLE ap.invoice_gst ADD CONSTRAINT invoice_gst_status_chk CHECK (itc_status IN (
    'PENDING', 'CLAIMED', 'PARTIALLY_CLAIMED', 'REVERSED', 'NOT_CLAIMABLE'));

-- eligible_* NULL = the whole component (no partial decision); set only by a Finance review
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS eligible_igst           NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS eligible_cgst           NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS eligible_sgst           NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS eligible_cess           NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS eligibility_reviewed_at TIMESTAMPTZ;
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS eligibility_comments    VARCHAR(1000);

ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approval_status   VARCHAR(30) NOT NULL DEFAULT 'NOT_REVIEWED';
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approval_period   DATE;
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approved_igst     NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approved_cgst     NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approved_sgst     NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approved_cess     NUMERIC(18,2);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approved_by       VARCHAR(100);
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approved_at       TIMESTAMPTZ;
ALTER TABLE ap.invoice_gst ADD COLUMN IF NOT EXISTS approval_comments VARCHAR(1000);
DO $$ BEGIN
    ALTER TABLE ap.invoice_gst ADD CONSTRAINT invoice_gst_approval_chk CHECK (approval_status IN (
        'NOT_REVIEWED', 'UNDER_REVIEW', 'APPROVED_FOR_GSTR3B', 'REJECTED_FOR_CLAIM'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    ALTER TABLE ap.invoice_gst ADD CONSTRAINT invoice_gst_eligible_amounts_chk CHECK (
        (eligible_igst IS NULL OR eligible_igst BETWEEN 0 AND igst) AND (eligible_cgst IS NULL OR eligible_cgst BETWEEN 0 AND cgst)
        AND (eligible_sgst IS NULL OR eligible_sgst BETWEEN 0 AND sgst) AND (eligible_cess IS NULL OR eligible_cess BETWEEN 0 AND cess));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE INDEX IF NOT EXISTS idx_invoice_gst_approval ON ap.invoice_gst (approval_status, approval_period);

-- ---------------------------------------------------------------- GSTR-3B filings (recorded, never submitted)
CREATE TABLE IF NOT EXISTS ap.gstr3b_filing (
    filing_id          SERIAL        NOT NULL,
    return_period      DATE          NOT NULL,
    financial_year     VARCHAR(7)    NOT NULL,
    filing_status      VARCHAR(20)   NOT NULL DEFAULT 'FILED',
    filing_date        DATE          NOT NULL,
    arn                VARCHAR(20)   NOT NULL,
    evidence_reference VARCHAR(500),
    remarks            VARCHAR(1000),
    recorded_by        VARCHAR(100)  NOT NULL,
    recorded_at        TIMESTAMPTZ   NOT NULL DEFAULT now(),
    verified_by        VARCHAR(100),
    verified_at        TIMESTAMPTZ,
    updated_at         TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT gstr3b_filing_pkey PRIMARY KEY (filing_id),
    CONSTRAINT gstr3b_filing_status_chk CHECK (filing_status IN ('FILED', 'VERIFIED')),
    CONSTRAINT gstr3b_filing_period_first_chk CHECK (EXTRACT(DAY FROM return_period) = 1),
    CONSTRAINT gstr3b_filing_verifier_chk CHECK (verified_by IS NULL OR verified_by <> recorded_by)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_gstr3b_filing_period ON ap.gstr3b_filing (return_period);
CREATE UNIQUE INDEX IF NOT EXISTS uq_gstr3b_filing_arn ON ap.gstr3b_filing (arn);
CREATE INDEX IF NOT EXISTS idx_gstr3b_filing_fy ON ap.gstr3b_filing (financial_year);

-- ---------------------------------------------------------------- ITC allocations (claim / reversal / re-claim)
CREATE TABLE IF NOT EXISTS ap.itc_claim_allocation (
    allocation_id   SERIAL        NOT NULL,
    invoice_id      INTEGER       NOT NULL,
    filing_id       INTEGER,
    return_period   DATE          NOT NULL,
    entry_type      VARCHAR(10)   NOT NULL,
    igst            NUMERIC(18,2) NOT NULL DEFAULT 0,
    cgst            NUMERIC(18,2) NOT NULL DEFAULT 0,
    sgst            NUMERIC(18,2) NOT NULL DEFAULT 0,
    cess            NUMERIC(18,2) NOT NULL DEFAULT 0,
    reason          VARCHAR(500),
    created_by      VARCHAR(100)  NOT NULL,
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT itc_claim_allocation_pkey PRIMARY KEY (allocation_id),
    CONSTRAINT itc_allocation_invoice_fk FOREIGN KEY (invoice_id) REFERENCES ap.invoice_gst (invoice_id),
    CONSTRAINT itc_allocation_filing_fk FOREIGN KEY (filing_id) REFERENCES ap.gstr3b_filing (filing_id),
    CONSTRAINT itc_allocation_type_chk CHECK (entry_type IN ('CLAIM', 'REVERSAL', 'RECLAIM')),
    CONSTRAINT itc_allocation_amounts_chk CHECK (igst >= 0 AND cgst >= 0 AND sgst >= 0 AND cess >= 0
                                                 AND igst + cgst + sgst + cess > 0),
    CONSTRAINT itc_allocation_claim_filing_chk CHECK (entry_type = 'REVERSAL' OR filing_id IS NOT NULL)
);
-- The same invoice is claimed at most once per GSTR-3B return (a correction is a reversal + re-claim).
CREATE UNIQUE INDEX IF NOT EXISTS uq_itc_allocation_once_per_return
    ON ap.itc_claim_allocation (invoice_id, return_period, entry_type);
CREATE INDEX IF NOT EXISTS idx_itc_allocation_invoice ON ap.itc_claim_allocation (invoice_id);
CREATE INDEX IF NOT EXISTS idx_itc_allocation_filing ON ap.itc_claim_allocation (filing_id);

COMMIT;
