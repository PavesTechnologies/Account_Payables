# Backend/Data_Access_Layer/models/invoice_gst.py
"""GST input tax credit (ITC) register - one row per purchase invoice (P2).

The company pays vendors the GST-inclusive total; the GST part is recovered as input tax credit
in the monthly GSTR-3B return. This row records what can be claimed and whether it was:

  * the CGST / SGST / IGST / cess split (from the invoice), supply type and supplier GSTIN,
  * eligibility (ELIGIBLE / REVIEW / BLOCKED - section 17(5) - / NOT_CLAIMABLE - unregistered),
  * e-invoicing: whether the supplier must issue an IRN, and whether the invoice carries one,
  * the claim (GSTR-3B period) and the 180-day rule - credit on an invoice not paid within 180
    days of its date must be reversed, and can be re-claimed once paid (section 16(2)).

Created by migration_invoice_gst.sql (create_all also creates it).
"""
from typing import Optional
import datetime
from decimal import Decimal

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, ForeignKeyConstraint, Index, Integer, Numeric,
                        PrimaryKeyConstraint, String, Text, text)
from sqlalchemy.orm import Mapped, mapped_column

from Backend.Data_Access_Layer.models.base import Base

ELIGIBLE, REVIEW, BLOCKED, NOT_CLAIMABLE = "ELIGIBLE", "REVIEW", "BLOCKED", "NOT_CLAIMABLE"
# Finance-only decisions (migration_gst_itc_workflow.sql). REVIEW is shown as PENDING_REVIEW in the API.
INELIGIBLE, REQUIRES_CLARIFICATION = "INELIGIBLE", "REQUIRES_CLARIFICATION"
ELIGIBILITIES = (ELIGIBLE, REVIEW, BLOCKED, NOT_CLAIMABLE, INELIGIBLE, REQUIRES_CLARIFICATION)
ITC_PENDING, ITC_CLAIMED, ITC_REVERSED = "PENDING", "CLAIMED", "REVERSED"
ITC_PARTIALLY_CLAIMED = "PARTIALLY_CLAIMED"
ITC_STATUSES = (ITC_PENDING, ITC_CLAIMED, ITC_PARTIALLY_CLAIMED, ITC_REVERSED, NOT_CLAIMABLE)
# Internal approval for GSTR-3B - never proof that credit was claimed (that is a verified filing allocation).
NOT_REVIEWED, UNDER_REVIEW, APPROVED_FOR_GSTR3B, REJECTED_FOR_CLAIM = (
    "NOT_REVIEWED", "UNDER_REVIEW", "APPROVED_FOR_GSTR3B", "REJECTED_FOR_CLAIM")
APPROVAL_STATUSES = (NOT_REVIEWED, UNDER_REVIEW, APPROVED_FOR_GSTR3B, REJECTED_FOR_CLAIM)
FILING_FILED, FILING_VERIFIED = "FILED", "VERIFIED"
ALLOC_CLAIM, ALLOC_REVERSAL, ALLOC_RECLAIM = "CLAIM", "REVERSAL", "RECLAIM"
TAX_COMPONENTS = ("igst", "cgst", "sgst", "cess")
IRN_PRESENT, IRN_MISSING, IRN_NOT_REQUIRED, IRN_UNKNOWN = "PRESENT", "MISSING", "NOT_REQUIRED", "UNKNOWN"


class InvoiceGst(Base):
    __tablename__ = "invoice_gst"
    __table_args__ = (
        ForeignKeyConstraint(["invoice_id"], ["ap.invoice.invoice_id"], ondelete="CASCADE", name="invoice_gst_invoice_fk"),
        PrimaryKeyConstraint("invoice_id", name="invoice_gst_pkey"),
        CheckConstraint("itc_eligibility IN ('ELIGIBLE','REVIEW','BLOCKED','NOT_CLAIMABLE','INELIGIBLE','REQUIRES_CLARIFICATION')",
                        name="invoice_gst_eligibility_chk"),
        CheckConstraint("itc_status IN ('PENDING','CLAIMED','PARTIALLY_CLAIMED','REVERSED','NOT_CLAIMABLE')", name="invoice_gst_status_chk"),
        CheckConstraint("approval_status IN ('NOT_REVIEWED','UNDER_REVIEW','APPROVED_FOR_GSTR3B','REJECTED_FOR_CLAIM')",
                        name="invoice_gst_approval_chk"),
        Index("idx_invoice_gst_approval", "approval_status", "approval_period"),
        CheckConstraint("irn_status IN ('PRESENT','MISSING','NOT_REQUIRED','UNKNOWN')", name="invoice_gst_irn_chk"),
        Index("idx_invoice_gst_claim_period", "claim_period"),
        Index("idx_invoice_gst_supplier", "supplier_gstin"),
        {"schema": "ap"},
    )

    invoice_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    cgst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    sgst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    igst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    cess: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    itc_eligibility: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'ELIGIBLE'::character varying"))
    itc_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDING'::character varying"))
    irn_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'UNKNOWN'::character varying"))
    reverse_charge: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    eligibility_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
    supplier_gstin: Mapped[Optional[str]] = mapped_column(String(15))
    supply_type: Mapped[Optional[str]] = mapped_column(String(10))  # INTRA / INTER
    place_of_supply: Mapped[Optional[str]] = mapped_column(String(2))
    eligibility_reason: Mapped[Optional[str]] = mapped_column(Text)
    eligibility_set_by: Mapped[Optional[str]] = mapped_column(String(100))
    einvoice_applicable: Mapped[Optional[bool]] = mapped_column(Boolean)
    irn: Mapped[Optional[str]] = mapped_column(String(64))
    ack_no: Mapped[Optional[str]] = mapped_column(String(30))
    claim_period: Mapped[Optional[datetime.date]] = mapped_column(Date)
    claimed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    claimed_by: Mapped[Optional[str]] = mapped_column(String(100))
    reversal_due_date: Mapped[Optional[datetime.date]] = mapped_column(Date)
    reversal_period: Mapped[Optional[datetime.date]] = mapped_column(Date)
    reversed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    reversed_by: Mapped[Optional[str]] = mapped_column(String(100))
    reclaim_period: Mapped[Optional[datetime.date]] = mapped_column(Date)
    reclaimed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    # Eligibility review (Finance). eligible_* NULL = the whole component; set for partial eligibility.
    eligible_igst: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    eligible_cgst: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    eligible_sgst: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    eligible_cess: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    eligibility_reviewed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    eligibility_comments: Mapped[Optional[str]] = mapped_column(String(1000))
    # Internal approval for a GSTR-3B period (amounts per component).
    approval_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'NOT_REVIEWED'"))
    approval_period: Mapped[Optional[datetime.date]] = mapped_column(Date)
    approved_igst: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    approved_cgst: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    approved_sgst: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    approved_cess: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2))
    approved_by: Mapped[Optional[str]] = mapped_column(String(100))
    approved_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    approval_comments: Mapped[Optional[str]] = mapped_column(String(1000))


class Gstr3bFiling(Base):
    """A GSTR-3B return as actually filed on the GST portal - recorded by Finance (never submitted from
    here), then verified in a separate step. Only allocations of a VERIFIED filing count as claimed.

    The recorder may verify their own filing (migration_gstr3b_same_user_verification.sql). ``self_verified`` records
    that fact and the database keeps it honest: it is true exactly when verified_by = recorded_by
    (gstr3b_filing_self_verified_flag_chk)."""
    __tablename__ = "gstr3b_filing"
    __table_args__ = (
        PrimaryKeyConstraint("filing_id", name="gstr3b_filing_pkey"),
        CheckConstraint("filing_status IN ('FILED','VERIFIED')", name="gstr3b_filing_status_chk"),
        CheckConstraint("EXTRACT(DAY FROM return_period) = 1", name="gstr3b_filing_period_first_chk"),
        CheckConstraint("self_verified = (verified_by IS NOT NULL AND verified_by = recorded_by)",
                        name="gstr3b_filing_self_verified_flag_chk"),
        Index("uq_gstr3b_filing_period", "return_period", unique=True),
        Index("uq_gstr3b_filing_arn", "arn", unique=True),
        Index("idx_gstr3b_filing_fy", "financial_year"),
        {"schema": "ap"},
    )

    filing_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    return_period: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    financial_year: Mapped[str] = mapped_column(String(7), nullable=False)
    filing_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'FILED'"))
    filing_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    arn: Mapped[str] = mapped_column(String(20), nullable=False)
    recorded_by: Mapped[str] = mapped_column(String(100), nullable=False)
    recorded_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
    evidence_reference: Mapped[Optional[str]] = mapped_column(String(500))
    remarks: Mapped[Optional[str]] = mapped_column(String(1000))
    verified_by: Mapped[Optional[str]] = mapped_column(String(100))
    verified_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    self_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class ItcClaimAllocation(Base):
    """ITC of one invoice taken (CLAIM / RECLAIM) or given back (REVERSAL) in one GSTR-3B return, per component."""
    __tablename__ = "itc_claim_allocation"
    __table_args__ = (
        ForeignKeyConstraint(["invoice_id"], ["ap.invoice_gst.invoice_id"], name="itc_allocation_invoice_fk"),
        ForeignKeyConstraint(["filing_id"], ["ap.gstr3b_filing.filing_id"], name="itc_allocation_filing_fk"),
        PrimaryKeyConstraint("allocation_id", name="itc_claim_allocation_pkey"),
        CheckConstraint("entry_type IN ('CLAIM','REVERSAL','RECLAIM')", name="itc_allocation_type_chk"),
        CheckConstraint("igst >= 0 AND cgst >= 0 AND sgst >= 0 AND cess >= 0 AND igst + cgst + sgst + cess > 0",
                        name="itc_allocation_amounts_chk"),
        CheckConstraint("entry_type = 'REVERSAL' OR filing_id IS NOT NULL", name="itc_allocation_claim_filing_chk"),
        Index("uq_itc_allocation_once_per_return", "invoice_id", "return_period", "entry_type", unique=True),
        Index("idx_itc_allocation_invoice", "invoice_id"),
        Index("idx_itc_allocation_filing", "filing_id"),
        {"schema": "ap"},
    )

    allocation_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(Integer, nullable=False)
    return_period: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    entry_type: Mapped[str] = mapped_column(String(10), nullable=False)
    igst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    cgst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    sgst: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    cess: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, server_default=text("0"))
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
    filing_id: Mapped[Optional[int]] = mapped_column(Integer)
    reason: Mapped[Optional[str]] = mapped_column(String(500))
