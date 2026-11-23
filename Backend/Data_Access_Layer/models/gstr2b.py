# Backend/Data_Access_Layer/models/gstr2b.py
"""GSTR-2B reconciliation (P3) - what each supplier actually filed vs what is in the books.

  gstr2b_import  one downloaded GSTR-2B (JSON from the GST portal, or a CSV) for a return period
  gstr2b_entry   one document in it (invoice / credit note / debit note, or an amendment of one) and its
                 match (match_status; the API names are in parentheses):
                   MATCHED               found in the books, every compared field agrees
                   MISMATCH              (MISMATCHED) found, a field differs - see field_comparison / mismatch_reasons
                   NOT_IN_BOOKS          (MISSING_IN_BOOKS) the supplier filed it, we have not booked it
                   POTENTIAL_DUPLICATE   more than one candidate in the books, or the invoice is already
                                         mapped to another document of this import - never auto-picked
                   AMENDED               a supplier amendment (b2ba / cdnra) that agrees with the books
                   CREDIT_NOTE_MISMATCH  credit note found in the books but its tax / value differs
                   REVIEW_REQUIRED       e.g. the same document number is booked under another GSTIN
                 review_status (ACCEPTED / ON_HOLD) is Finance's decision on top - see gstr2b_review.
  gstr2b_review  every review decision, never overwritten.
Import modes: is_demo = false (OFFICIAL - GST portal Excel / JSON, or the CSV template) or true (DEMO - the AP demo
Excel template). Each mode has its own current import per period; entries carry their batch's flag (composite FK),
and official reconciliation / the ITC claim gate never read demo rows (migration_gstr2b_import_mode.sql).
Invoices in the books with no matching entry are "missing in 2B" (computed, not stored): the supplier
has not filed them, so the input credit cannot be claimed yet (s.16(2)(aa)).
Created by migration_gstr2b.sql (create_all also creates the tables).
"""
from typing import Optional
import datetime
from decimal import Decimal

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, ForeignKeyConstraint, Index, Integer, Numeric,
                        PrimaryKeyConstraint, String, UniqueConstraint, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from Backend.Data_Access_Layer.models.base import Base

MATCHED, MISMATCH, NOT_IN_BOOKS = "MATCHED", "MISMATCH", "NOT_IN_BOOKS"
POTENTIAL_DUPLICATE, AMENDED, CREDIT_NOTE_MISMATCH, REVIEW_REQUIRED = (
    "POTENTIAL_DUPLICATE", "AMENDED", "CREDIT_NOTE_MISMATCH", "REVIEW_REQUIRED")
PARTIALLY_MATCHED = "PARTIALLY_MATCHED"  # identity + every GST component agree; date / taxable value differ
MATCH_STATUSES = (MATCHED, PARTIALLY_MATCHED, MISMATCH, NOT_IN_BOOKS, POTENTIAL_DUPLICATE, AMENDED, CREDIT_NOTE_MISMATCH,
                  REVIEW_REQUIRED)
MAPPING_AUTO, MAPPING_MANUAL = "AUTO", "MANUAL"
REVIEW_ACCEPTED, REVIEW_ON_HOLD, REVIEW_CLEARED = "ACCEPTED", "ON_HOLD", "CLEARED"
IMPORT_COMPLETED, IMPORT_WITH_ERRORS, IMPORT_FAILED = "COMPLETED", "COMPLETED_WITH_ERRORS", "FAILED"
MODE_OFFICIAL, MODE_DEMO = "OFFICIAL", "DEMO"
IMPORT_MODES = (MODE_OFFICIAL, MODE_DEMO)


class Gstr2bImport(Base):
    __tablename__ = "gstr2b_import"
    __table_args__ = (
        PrimaryKeyConstraint("import_id", name="gstr2b_import_pkey"),
        Index("idx_gstr2b_import_period", "return_period"),
        CheckConstraint("import_status IN ('COMPLETED','COMPLETED_WITH_ERRORS','FAILED')", name="gstr2b_import_status_chk"),
        Index("uq_gstr2b_import_current_period", "return_period", "is_demo", unique=True, postgresql_where=text("is_current")),
        Index("idx_gstr2b_import_file", "return_period", "file_sha256"),
        UniqueConstraint("import_id", "is_demo", name="uq_gstr2b_import_id_mode"),
        {"schema": "ap"},
    )

    import_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    return_period: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    uploaded_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    file_name: Mapped[Optional[str]] = mapped_column(String(255))
    file_path: Mapped[Optional[str]] = mapped_column(String(500))
    source_format: Mapped[Optional[str]] = mapped_column(String(10))  # JSON / CSV
    buyer_gstin: Mapped[Optional[str]] = mapped_column(String(15))
    generated_on: Mapped[Optional[datetime.date]] = mapped_column(Date)
    uploaded_by: Mapped[Optional[str]] = mapped_column(String(100))
    file_sha256: Mapped[Optional[str]] = mapped_column(String(64))
    import_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'COMPLETED'"))
    total_records: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    success_records: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    failed_records: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    errors: Mapped[Optional[list]] = mapped_column(JSONB)
    financial_year: Mapped[Optional[str]] = mapped_column(String(7))
    skipped_records: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class Gstr2bEntry(Base):
    __tablename__ = "gstr2b_entry"
    __table_args__ = (
        ForeignKeyConstraint(["import_id"], ["ap.gstr2b_import.import_id"], ondelete="CASCADE", name="gstr2b_entry_import_fk"),
        ForeignKeyConstraint(["import_id", "is_demo"], ["ap.gstr2b_import.import_id", "ap.gstr2b_import.is_demo"],
                             ondelete="CASCADE", name="gstr2b_entry_import_mode_fk"),
        ForeignKeyConstraint(["matched_invoice_id"], ["ap.invoice.invoice_id"], name="gstr2b_entry_invoice_fk"),
        PrimaryKeyConstraint("entry_id", name="gstr2b_entry_pkey"),
        ForeignKeyConstraint(["matched_note_id"], ["ap.vendor_note.note_id"], name="gstr2b_entry_note_fk"),
        CheckConstraint("mapping_source IN ('AUTO','MANUAL')", name="gstr2b_entry_mapping_chk"),
        CheckConstraint("match_status IN ('MATCHED','PARTIALLY_MATCHED','MISMATCH','NOT_IN_BOOKS','POTENTIAL_DUPLICATE','AMENDED',"
                        "'CREDIT_NOTE_MISMATCH','REVIEW_REQUIRED')", name="gstr2b_entry_status_chk"),
        CheckConstraint("review_status IS NULL OR review_status IN ('ACCEPTED','ON_HOLD')", name="gstr2b_entry_review_chk"),
        Index("idx_gstr2b_entry_import", "import_id"),
        Index("idx_gstr2b_entry_invoice", "matched_invoice_id"),
        Index("idx_gstr2b_entry_status", "import_id", "match_status"),
        Index("idx_gstr2b_entry_supplier", "supplier_gstin", "doc_key"),
        Index("uq_gstr2b_entry_doc", "import_id", "supplier_gstin", "doc_type", "doc_key", "is_amendment", unique=True),
        {"schema": "ap"},
    )

    entry_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    import_id: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(5), nullable=False)  # INV / CN / DN
    doc_number: Mapped[str] = mapped_column(String(60), nullable=False)
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    igst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    cgst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    sgst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    cess: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    match_status: Mapped[str] = mapped_column(String(20), nullable=False)
    supplier_name: Mapped[Optional[str]] = mapped_column(String(200))
    doc_date: Mapped[Optional[datetime.date]] = mapped_column(Date)
    itc_available: Mapped[Optional[bool]] = mapped_column(Boolean)
    itc_unavailable_reason: Mapped[Optional[str]] = mapped_column(String(200))
    supplier_filed_on: Mapped[Optional[datetime.date]] = mapped_column(Date)
    matched_invoice_id: Mapped[Optional[int]] = mapped_column(Integer)
    tax_difference: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    note: Mapped[Optional[str]] = mapped_column(String(300))
    doc_key: Mapped[Optional[str]] = mapped_column(String(80))  # normalised doc_number (doc_number keeps the original)
    is_amendment: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    original_doc_number: Mapped[Optional[str]] = mapped_column(String(60))
    original_doc_date: Mapped[Optional[datetime.date]] = mapped_column(Date)
    place_of_supply: Mapped[Optional[str]] = mapped_column(String(2))
    reverse_charge: Mapped[Optional[bool]] = mapped_column(Boolean)
    matched_note_id: Mapped[Optional[int]] = mapped_column(Integer)
    field_comparison: Mapped[Optional[dict]] = mapped_column(JSONB)
    mismatch_reasons: Mapped[Optional[list]] = mapped_column(JSONB)
    review_status: Mapped[Optional[str]] = mapped_column(String(20))
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100))
    reviewed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    review_remarks: Mapped[Optional[str]] = mapped_column(String(1000))
    # Source references (portal Excel / JSON), kept as filed
    section: Mapped[Optional[str]] = mapped_column(String(40))
    source_row: Mapped[Optional[int]] = mapped_column(Integer)
    irn: Mapped[Optional[str]] = mapped_column(String(64))
    irn_date: Mapped[Optional[datetime.date]] = mapped_column(Date)
    source_type: Mapped[Optional[str]] = mapped_column(String(30))
    supplier_return_period: Mapped[Optional[str]] = mapped_column(String(10))
    applicable_tax_rate_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    itc_reversal: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    source_values: Mapped[Optional[dict]] = mapped_column(JSONB)
    # Manual mapping by Finance survives re-matching and is carried into a corrected re-import
    mapping_source: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'AUTO'"))
    mapped_by: Mapped[Optional[str]] = mapped_column(String(100))
    mapped_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    mapping_comments: Mapped[Optional[str]] = mapped_column(String(1000))
    # DEMO record (AP demo Excel template) - never a supplier filing; always equal to its import's is_demo
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class Gstr2bReview(Base):
    """One Finance review decision on a GSTR-2B entry - history is append-only."""
    __tablename__ = "gstr2b_review"
    __table_args__ = (
        ForeignKeyConstraint(["entry_id"], ["ap.gstr2b_entry.entry_id"], ondelete="CASCADE", name="gstr2b_review_entry_fk"),
        PrimaryKeyConstraint("review_id", name="gstr2b_review_pkey"),
        CheckConstraint("decision IN ('ACCEPTED','ON_HOLD','CLEARED')", name="gstr2b_review_decision_chk"),
        Index("idx_gstr2b_review_entry", "entry_id"),
        {"schema": "ap"},
    )

    review_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_id: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    remarks: Mapped[str] = mapped_column(String(1000), nullable=False)
    match_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(100), nullable=False)
    reviewed_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
    previous_review: Mapped[Optional[str]] = mapped_column(String(20))
