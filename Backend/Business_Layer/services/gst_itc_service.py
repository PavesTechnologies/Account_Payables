# Backend/Business_Layer/services/gst_itc_service.py
"""GST input tax credit (ITC) register (P2) - recover the GST paid to vendors, and keep it.

  sync_invoice      builds / refreshes an invoice's ITC row from the invoice, the vendor's GSTIN and the
                    OCR extraction (CGST / SGST / IGST split, IRN, reverse charge). Never raises.
  set_eligibility   Finance overrides ELIGIBLE / REVIEW / BLOCKED (section 17(5)) with a reason.
  claim             marks the period's claimable credit as taken in that month's GSTR-3B.
  reverse / reclaim the 180-day rule (section 16(2), second proviso): credit on an invoice not paid
                    within 180 days of its date is reversed; re-claimed once the vendor is paid.
  register / attention   the ITC page and the Action Center.

Claimable = ELIGIBLE, not yet claimed, invoice approved or later, and - for suppliers who must
e-invoice - an IRN on the invoice (credit on an e-invoice without IRN is not admissible).
Once a GSTR-2B (what the vendor actually filed) is imported for the invoice's month or later, the
invoice must also be MATCHED there (s.16(2)(aa)); before that the register says "not checked".
Every change is written to audit_log.
"""
from __future__ import annotations

import datetime
import logging
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from Backend.config.env_loader import get_env_var
from Backend.Data_Access_Layer.models.audit import AuditLog
from Backend.Data_Access_Layer.models.inbound_document import InboundDocument
from Backend.Data_Access_Layer.models.invoice import Invoice, InvoiceLine
from Backend.Data_Access_Layer.models.invoice_gst import (
    BLOCKED,
    ELIGIBLE,
    IRN_MISSING,
    IRN_NOT_REQUIRED,
    IRN_PRESENT,
    IRN_UNKNOWN,
    ALLOC_CLAIM,
    ALLOC_RECLAIM,
    ALLOC_REVERSAL,
    APPROVED_FOR_GSTR3B,
    FILING_FILED,
    FILING_VERIFIED,
    INELIGIBLE,
    ITC_CLAIMED,
    ITC_PARTIALLY_CLAIMED,
    ITC_PENDING,
    ITC_REVERSED,
    NOT_CLAIMABLE,
    NOT_REVIEWED,
    REJECTED_FOR_CLAIM,
    REQUIRES_CLARIFICATION,
    REVIEW,
    TAX_COMPONENTS,
    UNDER_REVIEW,
    Gstr3bFiling,
    InvoiceGst,
    ItcClaimAllocation,
)
from Backend.Data_Access_Layer.models.master import StatusMaster
from Backend.Data_Access_Layer.models.vendor import VendorAddress, VendorTax

logger = logging.getLogger(__name__)

VIEW_PERMISSIONS = ["GST_ITC_VIEW", "GST_ITC_MANAGE", "PAYMENT_VIEW", "PAYMENT_PROCESS", "AP_AUTOMATION_MANAGE"]
MANAGE_PERMISSIONS = ["GST_ITC_MANAGE", "AP_AUTOMATION_MANAGE"]

CLAIMABLE_INVOICE_STATUSES = ("APPROVED", "READY_FOR_PAYMENT", "PARTIALLY_PAID", "PAID")
DEAD_INVOICE_STATUSES = ("REJECTED",)
REVERSAL_DAYS = 180
AT_RISK_DAYS = 150
GSTR3B_DUE_DAY = 20
# How a GSTR-3B filing was verified (reported per filing and in the audit trail): by a different Finance user, or by
# the Finance Executive who recorded it (allowed - single-Finance-Executive organisation, 2026-11-18).
VERIFICATION_MAKER_CHECKER, VERIFICATION_SELF = "MAKER_CHECKER", "SELF_VERIFICATION"
# The database rules that used to refuse same-user verification - dropped by migration_gstr3b_same_user_verification.sql.
LEGACY_VERIFIER_CHECKS = ("gstr3b_filing_verifier_chk", "gstr3b_filing_self_verified_chk")
SAME_USER_MIGRATION = "migration_gstr3b_same_user_verification.sql"
# GSTR-2B outcomes that hold credit (see Gstr2bService.status_by_invoice): not reconciled, not filed by
# the supplier yet, or reconciled but the portal says the credit is not available (e.g. s.16(4) time limit).
GSTR2B_HELD = ("MISMATCH", "MISSING", "ITC_UNAVAILABLE")
GSTR2B_BLOCKERS = {"MISMATCH": "GSTR2B_NOT_RECONCILED", "MISSING": "GSTR2B_MISSING", "ITC_UNAVAILABLE": "GSTR2B_ITC_UNAVAILABLE"}
BLOCKER_LABELS = {
    "RETURN_NOT_OPEN": "Month not over - its GSTR-3B cannot be filed yet",
    "NOT_APPROVED": "Invoice not approved yet",
    "IRN_MISSING": "E-invoice IRN not recorded (s.31 / rule 48(5))",
    "GSTR2B_MISSING": "Not in the supplier's GSTR-2B yet (s.16(2)(aa))",
    "GSTR2B_NOT_RECONCILED": "GSTR-2B differs from the books - review the match",
    "GSTR2B_ITC_UNAVAILABLE": "GSTR-2B says ITC not available",
    "ELIGIBILITY_REVIEW": "Eligibility under review (s.17(5))",
    "ITC_INELIGIBLE": "Ineligible / blocked credit",
}
CENTS = Decimal("0.01")
ZERO = Decimal("0.00")

# Where an invoice's credit stands (itc_position): one bucket per component amount, never two.
ITC_ELIGIBLE, ITC_INELIGIBLE, ITC_PENDING_REVIEW, ITC_ALREADY_CLAIMED = (
    "ELIGIBLE", "INELIGIBLE", "PENDING_REVIEW", "ALREADY_CLAIMED")
ITC_POSITIONS = (ITC_ELIGIBLE, ITC_INELIGIBLE, ITC_PENDING_REVIEW, ITC_ALREADY_CLAIMED)
ITC_REASON_LABELS = {
    **BLOCKER_LABELS,
    "GSTR2B_NOT_CHECKED": "GSTR-2B of the invoice's month not imported yet (s.16(2)(aa))",
    "ELIGIBILITY_NOT_CONFIRMED": "System suggestion only - Finance has not confirmed the eligibility",
    "PARTIALLY_INELIGIBLE": "Part of the credit decided ineligible by Finance",
    "INVOICE_REJECTED": "Invoice rejected in AP",
    "REVERSED_AWAITING_PAYMENT": "Reversed - re-claimable once the vendor is paid (s.16(2), second proviso)",
}

# Section 17(5) blocked credits most often seen on AP invoices: SAC/HSN prefix or wording -> reason.
BLOCKED_HINTS = [
    (("9963",), ("food", "beverage", "catering", "canteen", "restaurant", "meal"), "Food, beverages or outdoor catering (s.17(5)(b)(i))"),
    (("996601", "996602", "996412"), ("cab", "taxi", "car rental", "rent-a-cab"), "Rent-a-cab / passenger transport (s.17(5)(b)(i))"),
    (("999721", "999722"), ("club", "health club", "gym", "fitness"), "Club / health & fitness membership (s.17(5)(b)(ii))"),
    (("9954",), ("construction of", "civil work"), "Works contract for immovable property (s.17(5)(c)/(d))"),
    ((), ("gift", "personal"), "Gifts / personal consumption (s.17(5)(h))"),
]

_einvoice_cache: Dict[str, Optional[bool]] = {}


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENTS, ROUND_HALF_UP)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def month_start(day: datetime.date) -> datetime.date:
    return day.replace(day=1)


def month_end(day: datetime.date) -> datetime.date:
    return (day.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)


def gstr3b_due(period: datetime.date) -> datetime.date:
    """GSTR-3B for a month is due on the 20th of the next month."""
    return (month_end(period) + datetime.timedelta(days=1)).replace(day=GSTR3B_DUE_DAY)


def self_verification_enabled() -> bool:
    """Always True: the Finance Executive who recorded a GSTR-3B filing may verify it. Verification stays a separate,
    explicit action, and every other check (eligibility, approval, duplicate claims, audit) applies unchanged."""
    return True


def financial_year_of(day: datetime.date) -> str:
    """Indian financial year label (April - March): 2026-11 -> '2026-27', 2027-02 -> '2026-27'."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


# Eligibility in the API vocabulary (stored REVIEW predates it; NOT_CLAIMABLE is the system's "no GSTIN / no GST").
ELIGIBILITY_API = {ELIGIBLE: "ELIGIBLE", REVIEW: "PENDING_REVIEW", BLOCKED: "BLOCKED", NOT_CLAIMABLE: "INELIGIBLE",
                   INELIGIBLE: "INELIGIBLE", REQUIRES_CLARIFICATION: "REQUIRES_CLARIFICATION"}
ELIGIBILITY_INPUT = {"ELIGIBLE": ELIGIBLE, "INELIGIBLE": INELIGIBLE, "BLOCKED": BLOCKED, "PENDING_REVIEW": REVIEW,
                     "REVIEW": REVIEW, "REQUIRES_CLARIFICATION": REQUIRES_CLARIFICATION}
UNDER_ELIGIBILITY_REVIEW = (REVIEW, REQUIRES_CLARIFICATION)
NO_CREDIT = (BLOCKED, NOT_CLAIMABLE, INELIGIBLE)
CLAIMED_STATES = (ITC_CLAIMED, ITC_PARTIALLY_CLAIMED, ITC_REVERSED)
ARN_RE = re.compile(r"^[A-Z0-9]{10,20}$")
CENT = Decimal("0.005")


def _components(obj, prefix: str = "") -> Dict[str, Decimal]:
    return {c: _money(getattr(obj, f"{prefix}{c}", None)) for c in TAX_COMPONENTS}


def _total(parts: Dict[str, Decimal]) -> Decimal:
    return sum((parts[c] for c in TAX_COMPONENTS), ZERO)


def _with_total(parts: Dict[str, Decimal]) -> Dict[str, Decimal]:
    return {**{c: parts[c] for c in TAX_COMPONENTS}, "total": _total(parts)}


def eligible_components(g) -> Dict[str, Decimal]:
    """Credit treated as eligible: the whole component unless Finance recorded a partial amount; nothing unless ELIGIBLE."""
    if g.itc_eligibility != ELIGIBLE:
        return {c: ZERO for c in TAX_COMPONENTS}
    out = {}
    for c in TAX_COMPONENTS:
        part = getattr(g, f"eligible_{c}", None)
        out[c] = _money(part) if part is not None else _money(getattr(g, c, None))
    return out


def itc_review_state(g) -> Dict[str, Any]:
    """Eligibility decision vs system suggestion, and the internal GSTR-3B approval - for list / detail views."""
    eligible = eligible_components(g)
    full = _components(g)
    approved = g.approval_status == APPROVED_FOR_GSTR3B
    return {
        "itc_eligibility_api_status": ELIGIBILITY_API.get(g.itc_eligibility, g.itc_eligibility),
        "itc_eligibility_basis": "FINANCE_DECISION" if g.eligibility_locked else "SYSTEM_SUGGESTION",
        "itc_eligible": _with_total(eligible),
        "itc_ineligible": _with_total({c: full[c] - eligible[c] for c in TAX_COMPONENTS}),
        "itc_eligibility_reviewed_by": g.eligibility_set_by if g.eligibility_locked else None,
        "itc_eligibility_reviewed_at": getattr(g, "eligibility_reviewed_at", None),
        "itc_approval_status": g.approval_status or NOT_REVIEWED,
        "itc_approval_period": g.approval_period,
        "itc_approved": _with_total(_components(g, "approved_")) if approved else None,
    }


def split_tax(tax: Decimal, supplier_state: Optional[str], place_of_supply: Optional[str],
              extracted: Optional[dict] = None) -> Dict[str, Any]:
    """CGST / SGST / IGST for an invoice: the OCR split when it adds up to the invoice's tax,
    otherwise derived from the states (same state -> half CGST, half SGST; else IGST)."""
    tax = _money(tax)
    amounts = (extracted or {}).get("amounts") or {}
    parts = {k: _money(amounts.get(f"{k}_amount")) for k in ("cgst", "sgst", "igst", "cess")}
    parts["sgst"] += _money(amounts.get("ugst_amount"))
    if sum(parts.values()) > 0 and abs(sum(parts.values()) - tax) <= Decimal("1"):
        supply = "INTER" if parts["igst"] > 0 else "INTRA"
        return {**parts, "supply_type": supply}
    if supplier_state and place_of_supply and supplier_state != place_of_supply:
        return {"cgst": ZERO, "sgst": ZERO, "igst": tax, "cess": ZERO, "supply_type": "INTER"}
    half = (tax / 2).quantize(CENTS, ROUND_HALF_UP)
    return {"cgst": half, "sgst": tax - half, "igst": ZERO, "cess": ZERO, "supply_type": "INTRA"}


def eligibility_hint(lines: Iterable[tuple]) -> Optional[str]:
    """A section 17(5) reason when a line looks like a blocked credit (for Finance to review)."""
    for sac, description in lines:
        code = re.sub(r"\D", "", sac or "")
        text = (description or "").lower()
        for prefixes, words, reason in BLOCKED_HINTS:
            if (code and any(code.startswith(p) for p in prefixes)) or any(w in text for w in words):
                return reason
    return None


def _state_code(place: Optional[str]) -> Optional[str]:
    match = re.search(r"\b(\d{2})\b", place or "")
    return match.group(1) if match else None


class GstItcService:
    def __init__(self, db, today: Optional[datetime.date] = None, einvoice_lookup=None, gstr2b_lookup=None,
                 allow_self_verification: Optional[bool] = None):
        self.db = db
        self.today = today or datetime.date.today()
        self._lookup = einvoice_lookup or self._einvoice_from_gst_portal
        self._gstr2b_lookup = gstr2b_lookup
        self._gstr2b_cache = None
        self.buyer_state = str(get_env_var("BUYER_CODE", "36") or "36").zfill(2)[:2]
        # The argument is kept for callers that pass it; the recorder may always verify their own filing.
        self.allow_self_verification = self_verification_enabled()

    # ------------------------------------------------------------------ inputs
    def _status_code(self, invoice: Invoice) -> Optional[str]:
        status = self.db.get(StatusMaster, invoice.status_id) if invoice.status_id else None
        return status.status_code if status else None

    def _supplier_gstin(self, vendor_id: int) -> Optional[str]:
        row = self.db.execute(select(VendorTax.registration_number).join(
            VendorAddress, VendorAddress.vendor_address_id == VendorTax.vendor_address_id).where(
            VendorAddress.vendor_id == vendor_id, VendorTax.registration_type == "GST").order_by(
            VendorAddress.is_primary.desc())).first()
        if row is None or not row[0]:
            return None
        return row[0].strip().upper() or None

    def _extraction(self, invoice: Invoice) -> dict:
        if not invoice.inbound_document_id:
            return {}
        doc = self.db.get(InboundDocument, invoice.inbound_document_id)
        return doc.raw_extracted_data if doc is not None and isinstance(doc.raw_extracted_data, dict) else {}

    @staticmethod
    def _einvoice_from_gst_portal(gstin: str) -> Optional[bool]:
        """Whether the supplier is e-invoice enabled, from the GST portal (Sandbox) - None if unknown."""
        from Backend.Business_Layer.utils.gst_service import search_gstin
        result = search_gstin(gstin)
        data = (result or {}).get("data") or {}
        data = data.get("data", data)
        status = str(data.get("einvoiceStatus") or "").strip().lower()
        return True if status == "yes" else False if status == "no" else None

    def einvoice_applicable(self, gstin: Optional[str]) -> Optional[bool]:
        if not gstin:
            return None
        if gstin in _einvoice_cache:
            return _einvoice_cache[gstin]
        known = self.db.execute(select(InvoiceGst.einvoice_applicable).where(
            InvoiceGst.supplier_gstin == gstin, InvoiceGst.einvoice_applicable.is_not(None),
            InvoiceGst.updated_at >= _now() - datetime.timedelta(days=30)).limit(1)).scalar()
        if known is None:
            try:
                known = self._lookup(gstin)
            except Exception:
                logger.info("e-invoice status lookup failed for %s", gstin)
                known = None
        _einvoice_cache[gstin] = known
        return known

    # ------------------------------------------------------------------ build the row
    def sync_invoice(self, invoice_id: int) -> Optional[InvoiceGst]:
        try:
            row = self._sync(invoice_id)
        except Exception:
            try:
                self.db.rollback()
            except Exception:
                pass
            logger.exception("GST ITC sync failed for invoice %s", invoice_id)
            return None
        if row is not None:
            self._rematch_gstr2b(invoice_id)
        return row

    def _rematch_gstr2b(self, invoice_id: Optional[int]) -> None:
        """A supplier's filing imported before the invoice was booked (or corrected) now matches it (all current
        imports when invoice_id is None)."""
        try:
            from Backend.Business_Layer.services.gstr2b_service import Gstr2bService, _table_exists
            if _table_exists(self.db):
                Gstr2bService(self.db).rematch(invoice_id)
                self._gstr2b_cache = None
        except Exception:
            try:
                self.db.rollback()
            except Exception:
                pass
            logger.exception("GSTR-2B re-match failed for invoice %s", invoice_id)

    def _sync(self, invoice_id: int) -> Optional[InvoiceGst]:
        invoice = self.db.get(Invoice, invoice_id)
        if invoice is None:
            return None
        row = self.db.get(InvoiceGst, invoice_id) or InvoiceGst(invoice_id=invoice_id)
        extracted = self._extraction(invoice)
        compliance = extracted.get("compliance") or {}
        irn = (compliance.get("irn") or "").strip() or None
        if row.itc_status in CLAIMED_STATES:  # amounts are frozen once in a return
            if irn and not row.irn:
                row.irn, row.irn_status = irn[:64], IRN_PRESENT
                row.updated_at = _now()
                self.db.commit()
            return row
        gstin = self._supplier_gstin(invoice.vendor_id) if invoice.vendor_id else None
        supplier_state = gstin[:2] if gstin else None
        place = _state_code((extracted.get("tax") or {}).get("place_of_supply")) or self.buyer_state
        tax = _money(invoice.tax_amount)
        parts = split_tax(tax, supplier_state, place, extracted)
        row.supplier_gstin, row.place_of_supply, row.supply_type = gstin, place, parts["supply_type"]
        row.cgst, row.sgst, row.igst, row.cess = parts["cgst"], parts["sgst"], parts["igst"], parts["cess"]
        row.taxable_value = _money(invoice.net_amount) - tax
        row.reverse_charge = bool(compliance.get("reverse_charge") or (extracted.get("tax") or {}).get("reverse_charge"))
        row.reversal_due_date = invoice.invoice_date + datetime.timedelta(days=REVERSAL_DAYS) if invoice.invoice_date else None

        applicable = self.einvoice_applicable(gstin)
        row.einvoice_applicable = applicable
        row.irn = irn[:64] if irn else row.irn
        row.ack_no = (str(compliance.get("acknowledgement_number") or "").strip() or row.ack_no or None)
        row.irn_status = (IRN_PRESENT if row.irn else IRN_MISSING if applicable else
                          IRN_NOT_REQUIRED if applicable is False else IRN_UNKNOWN)

        status = self._status_code(invoice)
        if not row.eligibility_locked:
            if not gstin:
                row.itc_eligibility, row.eligibility_reason = NOT_CLAIMABLE, "Supplier has no GSTIN on the vendor master"
            elif tax <= 0:
                row.itc_eligibility, row.eligibility_reason = NOT_CLAIMABLE, "No GST charged on this invoice"
            else:
                lines = [(None, l.description) for l in self.db.execute(
                    select(InvoiceLine).where(InvoiceLine.invoice_id == invoice_id)).scalars()]
                hint = eligibility_hint(lines)
                row.itc_eligibility, row.eligibility_reason = (REVIEW, hint) if hint else (ELIGIBLE, None)
        if any(getattr(row, f"eligible_{c}", None) is not None and _money(getattr(row, f"eligible_{c}")) > _money(getattr(row, c))
               for c in TAX_COMPONENTS):
            for c in TAX_COMPONENTS:
                setattr(row, f"eligible_{c}", None)
            row.itc_eligibility = REQUIRES_CLARIFICATION
            row.eligibility_reason = "The invoice's GST changed after a partial eligibility review - review it again"
            if (row.approval_status or NOT_REVIEWED) == APPROVED_FOR_GSTR3B:
                self._clear_approval(row)
        row.itc_status = NOT_CLAIMABLE if (status in DEAD_INVOICE_STATUSES or row.itc_eligibility in NO_CREDIT) else ITC_PENDING
        row.updated_at = _now()
        self.db.add(row)
        self.db.commit()
        return row

    def sync_all(self) -> int:
        """Rebuilds every ITC row, then re-matches the GSTR-2B imports once - not once per invoice."""
        synced = 0
        for (invoice_id,) in self.db.execute(select(Invoice.invoice_id).order_by(Invoice.invoice_id)).all():
            try:
                synced += self._sync(invoice_id) is not None
            except Exception:
                try:
                    self.db.rollback()
                except Exception:
                    pass
                logger.exception("GST ITC sync failed for invoice %s", invoice_id)
        self._rematch_gstr2b(None)
        return synced

    # ------------------------------------------------------------------ Finance actions
    def _audit(self, invoice_id: int, action: str, user_id, new: dict, old: Optional[dict] = None):
        self.db.add(AuditLog(table_name="invoice", record_id=invoice_id, action=action, changed_by=str(user_id),
                             old_values=old, new_values=new))

    def set_eligibility(self, invoice_id: int, eligibility: str, reason: str, user_id,
                        eligible_amounts: Optional[Dict[str, Any]] = None, comments: Optional[str] = None) -> InvoiceGst:
        """Finance's eligibility decision (ss.16 / 17): ELIGIBLE (optionally partial, per component), INELIGIBLE,
        BLOCKED (s.17(5)), PENDING_REVIEW or REQUIRES_CLARIFICATION. Locks the row against system suggestions; the
        before / after values go to audit_log (the decision history)."""
        key = (eligibility or "").strip().upper()
        if key not in ELIGIBILITY_INPUT:
            raise ValueError("Eligibility must be ELIGIBLE, INELIGIBLE, BLOCKED, PENDING_REVIEW or REQUIRES_CLARIFICATION")
        new = ELIGIBILITY_INPUT[key]
        if len((reason or "").strip()) < 5:
            raise ValueError("Give a reason (at least 5 characters)")
        row = self.db.get(InvoiceGst, invoice_id) or self._sync(invoice_id)
        if row is None:
            raise LookupError(f"Invoice {invoice_id} not found")
        if row.itc_status in CLAIMED_STATES:
            raise ValueError("Credit already claimed in a return - correct it through the next return instead")
        partial: Dict[str, Optional[Decimal]] = {c: None for c in TAX_COMPONENTS}
        if eligible_amounts:
            if new != ELIGIBLE:
                raise ValueError("Partial amounts apply to an ELIGIBLE decision only")
            for c in TAX_COMPONENTS:
                value = eligible_amounts.get(c)
                if value is None:
                    continue
                amount, whole = _money(value), _money(getattr(row, c))
                if amount < 0 or amount > whole:
                    raise ValueError(f"Eligible {c.upper()} must be between 0 and {whole}")
                partial[c] = None if amount == whole else amount
        old = {"itc_eligibility": row.itc_eligibility, "reason": row.eligibility_reason, "locked": bool(row.eligibility_locked),
               **{f"eligible_{c}": str(getattr(row, f"eligible_{c}")) if getattr(row, f"eligible_{c}", None) is not None
                  else None for c in TAX_COMPONENTS}}
        if (row.approval_status or NOT_REVIEWED) == APPROVED_FOR_GSTR3B:
            self._require_no_pending_allocation(row.invoice_id)
            self._clear_approval(row)
        row.itc_eligibility, row.eligibility_reason, row.eligibility_locked = new, reason.strip(), True
        for c in TAX_COMPONENTS:
            setattr(row, f"eligible_{c}", partial[c])
        row.eligibility_set_by, row.eligibility_reviewed_at = str(user_id), _now()
        row.eligibility_comments = (comments or "").strip()[:1000] or None
        row.itc_status = NOT_CLAIMABLE if new in NO_CREDIT else ITC_PENDING
        row.updated_at = _now()
        eligible = eligible_components(row)
        self._audit(invoice_id, "GST_ITC_ELIGIBILITY_SET", user_id, {
            "itc_eligibility": new, "api_status": ELIGIBILITY_API[new], "reason": row.eligibility_reason,
            "comments": row.eligibility_comments, "eligible": {c: str(eligible[c]) for c in TAX_COMPONENTS},
            "partial": any(v is not None for v in partial.values())}, old)
        self.db.commit()
        return row

    def history(self, invoice_id: int) -> List[Dict[str, Any]]:
        """Eligibility, approval, claim, reversal and re-claim decisions of an invoice's credit (audit_log)."""
        if self.db.get(InvoiceGst, invoice_id) is None:
            raise LookupError(f"Invoice {invoice_id} has no ITC record")
        rows = self.db.execute(select(AuditLog).where(
            AuditLog.table_name == "invoice", AuditLog.record_id == invoice_id, AuditLog.action.like("GST_%"))
            .order_by(AuditLog.changed_at, AuditLog.audit_log_id)).scalars().all()
        return [{"action": r.action, "changed_by": r.changed_by, "changed_at": r.changed_at, "old_values": r.old_values,
                 "new_values": r.new_values} for r in rows]

    def set_irn(self, invoice_id: int, irn: str, ack_no: Optional[str], user_id) -> InvoiceGst:
        """Record the e-invoice IRN (64 hex characters, from the invoice's QR code) when OCR missed it."""
        irn = (irn or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", irn):
            raise ValueError("An IRN is 64 characters (0-9, a-f) - copy it from the e-invoice or its QR code")
        row = self.db.get(InvoiceGst, invoice_id) or self._sync(invoice_id)
        if row is None:
            raise LookupError(f"Invoice {invoice_id} not found")
        old = {"irn": row.irn}
        row.irn, row.irn_status = irn, IRN_PRESENT
        if ack_no:
            row.ack_no = ack_no.strip()[:30]
        row.updated_at = _now()
        self._audit(invoice_id, "GST_IRN_RECORDED", user_id, {"irn": irn, "ack_no": row.ack_no}, old)
        self.db.commit()
        return row

    def _gstr2b(self):
        if self._gstr2b_cache is None:
            if self._gstr2b_lookup is not None:
                self._gstr2b_cache = self._gstr2b_lookup()
            else:
                from Backend.Business_Layer.services.gstr2b_service import gstr2b_state
                self._gstr2b_cache = gstr2b_state(self.db)
        return self._gstr2b_cache

    def gstr2b_status(self, invoice) -> Optional[str]:
        """MATCHED / MISMATCH / ITC_UNAVAILABLE / MISSING once a GSTR-2B covering the invoice's month is
        imported, else None. Only MATCHED (or None = not checked yet) lets ELIGIBLE credit be claimed."""
        statuses, first, latest = self._gstr2b()
        if latest is None or not invoice.invoice_date or not first <= month_start(invoice.invoice_date) <= latest:
            return None
        return statuses.get(invoice.invoice_id, "MISSING")

    def _rows_with_invoices(self, *conditions):
        stmt = (select(InvoiceGst, Invoice, StatusMaster.status_code)
                .join(Invoice, Invoice.invoice_id == InvoiceGst.invoice_id)
                .join(StatusMaster, StatusMaster.status_id == Invoice.status_id, isouter=True))
        for c in conditions:
            stmt = stmt.where(c)
        return self.db.execute(stmt.order_by(Invoice.invoice_date, Invoice.invoice_id)).all()

    def claimable(self, period: datetime.date) -> List[tuple]:
        return [(g, i, s) for g, i, s in self._rows_with_invoices(
            InvoiceGst.itc_status == ITC_PENDING, InvoiceGst.itc_eligibility == ELIGIBLE,
            Invoice.invoice_date <= month_end(period))
            if s in CLAIMABLE_INVOICE_STATUSES and g.irn_status != IRN_MISSING and self.gstr2b_status(i) in (None, "MATCHED")]

    def pending_credit_notes(self, period: datetime.date) -> list:
        """Vendor credit notes up to the period whose GST has not yet reduced a claim (s.34)."""
        from Backend.Business_Layer.services.vendor_note_service import _notes_table_exists
        from Backend.Data_Access_Layer.models.vendor_note import CREDIT_NOTE, NOTE_CANCELLED, VendorNote
        try:
            if not _notes_table_exists(self.db):
                return []
        except (AttributeError, TypeError):
            return []
        notes = self.db.execute(select(VendorNote).where(
            VendorNote.note_type == CREDIT_NOTE, VendorNote.status != NOTE_CANCELLED, VendorNote.itc_period.is_(None),
            VendorNote.note_date <= month_end(period))).scalars().all()
        return [n for n in notes if (n.cgst + n.sgst + n.igst) > 0]

    # ------------------------------------------------------------------ allocations (what a filed return took)
    def _allocations(self, invoice_ids: Iterable[int]) -> Dict[int, List[tuple]]:
        """invoice -> [(allocation, filing_status)] (filing_status None for a reversal recorded without a filing)."""
        ids = [i for i in set(invoice_ids) if i is not None]
        if not ids:
            return {}
        rows = self.db.execute(
            select(ItcClaimAllocation, Gstr3bFiling.filing_status)
            .join(Gstr3bFiling, Gstr3bFiling.filing_id == ItcClaimAllocation.filing_id, isouter=True)
            .where(ItcClaimAllocation.invoice_id.in_(ids)).order_by(ItcClaimAllocation.allocation_id)).all()
        out: Dict[int, List[tuple]] = {}
        for allocation, status in rows:
            out.setdefault(allocation.invoice_id, []).append((allocation, status))
        return out

    @staticmethod
    def _is_legacy_claim(g, allocations: List[tuple]) -> bool:
        """Claimed before filings were recorded (one-click claim): no CLAIM allocation, but a claim date."""
        return g.claimed_at is not None and not any(a.entry_type == ALLOC_CLAIM for a, _s in allocations)

    def _net_claimed(self, g, allocations: List[tuple], include_pending: bool = False) -> Dict[str, Decimal]:
        """Credit actually standing in filed returns, per component: verified claims + verified re-claims -
        reversals (a legacy one-click claim counts as the whole credit). ``include_pending`` adds claims of
        recorded-but-unverified filings (to stop the same amount being allocated twice)."""
        net = _components(g) if self._is_legacy_claim(g, allocations) else {c: ZERO for c in TAX_COMPONENTS}
        for a, status in allocations:
            if a.entry_type == ALLOC_REVERSAL:
                sign = -1
            elif status == FILING_VERIFIED or (include_pending and status == FILING_FILED):
                sign = 1
            else:
                continue
            for c in TAX_COMPONENTS:
                net[c] += sign * _money(getattr(a, c))
        return net

    def _require_no_pending_allocation(self, invoice_id: int) -> None:
        pending = self.db.execute(
            select(Gstr3bFiling.return_period, Gstr3bFiling.arn).join(
                ItcClaimAllocation, ItcClaimAllocation.filing_id == Gstr3bFiling.filing_id)
            .where(ItcClaimAllocation.invoice_id == invoice_id, Gstr3bFiling.filing_status == FILING_FILED)).first()
        if pending is not None:
            raise ValueError(f"The credit is in the GSTR-3B for {pending.return_period:%b %Y} (ARN {pending.arn}) that is "
                             "awaiting verification - verify that filing first")

    def _refresh_claim_status(self, g, allocations: List[tuple]) -> None:
        """invoice_gst.itc_status from the allocations (kept for the existing register / reports)."""
        net = self._net_claimed(g, allocations)
        total = _total(net)
        if total <= CENT:
            if g.claimed_at is not None and any(a.entry_type == ALLOC_REVERSAL for a, _s in allocations):
                g.itc_status = ITC_REVERSED
            return
        eligible = eligible_components(g) if g.itc_eligibility == ELIGIBLE else _components(g)
        full = all(net[c] + CENT >= eligible[c] for c in TAX_COMPONENTS)
        g.itc_status = ITC_CLAIMED if full else ITC_PARTIALLY_CLAIMED

    @staticmethod
    def _clear_approval(g) -> None:
        g.approval_status, g.approval_period, g.approved_by, g.approved_at = NOT_REVIEWED, None, None, None
        for c in TAX_COMPONENTS:
            setattr(g, f"approved_{c}", None)

    # ------------------------------------------------------------------ internal approval for GSTR-3B
    def decide_approval(self, invoice_id: int, decision: str, user_id, period: Optional[datetime.date] = None,
                        amounts: Optional[Dict[str, Any]] = None, comments: Optional[str] = None) -> Dict[str, Any]:
        """APPROVE (eligible, reconciled, Finance-reviewed credit for a GSTR-3B period - per component, may be partial),
        REJECT (not to be claimed), UNDER_REVIEW, RESET. An approval is internal: it never marks credit as claimed."""
        decision = (decision or "").strip().upper()
        if decision not in ("APPROVE", "REJECT", "UNDER_REVIEW", "RESET"):
            raise ValueError("decision must be APPROVE, REJECT, UNDER_REVIEW or RESET")
        comments = (comments or "").strip()
        if decision in ("APPROVE", "REJECT") and len(comments) < 5:
            raise ValueError("Comments are required (at least 5 characters)")
        found = self._rows_with_invoices(InvoiceGst.invoice_id == invoice_id)
        if not found:
            raise LookupError(f"Invoice {invoice_id} has no ITC record")
        g, invoice, status = found[0]
        if g.itc_status == ITC_CLAIMED:
            raise ValueError("This credit is already claimed in a filed GSTR-3B - reverse it instead")
        current = g.approval_status or NOT_REVIEWED
        before = {"approval_status": current, "approval_period": g.approval_period.isoformat() if g.approval_period else None,
                  "approved": {c: str(getattr(g, f"approved_{c}")) for c in TAX_COMPONENTS
                               if getattr(g, f"approved_{c}", None) is not None}}
        if decision != "APPROVE" and current == APPROVED_FOR_GSTR3B:
            self._require_no_pending_allocation(invoice_id)
        now = _now()
        if decision == "APPROVE":
            if current == APPROVED_FOR_GSTR3B:
                raise ValueError(f"Already approved for the GSTR-3B of {g.approval_period:%b %Y} - reset or reject that "
                                 "approval first (one approval at a time, so the same credit cannot be allocated twice)")
            period = month_start(period) if period else None
            if period is None:
                raise ValueError("Choose the GSTR-3B period to approve the credit for")
            if period > month_start(self.today):
                raise ValueError("A return period cannot be in the future")
            if invoice.invoice_date and period < month_start(invoice.invoice_date):
                raise ValueError("Credit cannot be approved for a return before the invoice's month")
            blockers = self._blockers(g, status, self.gstr2b_status(invoice) if g.itc_eligibility == ELIGIBLE else None)
            if g.itc_status not in (ITC_PENDING, ITC_PARTIALLY_CLAIMED):
                blockers = blockers or ["ITC_INELIGIBLE"]
            if blockers:
                raise ValueError("Not approvable: " + "; ".join(BLOCKER_LABELS.get(b, b) for b in blockers))
            if not g.eligibility_locked:
                raise ValueError("Eligibility is only a system suggestion - record Finance's eligibility review first")
            allocations = self._allocations([invoice_id]).get(invoice_id, [])
            taken = self._net_claimed(g, allocations, include_pending=True)
            eligible = eligible_components(g)
            remaining = {c: max(eligible[c] - taken[c], ZERO) for c in TAX_COMPONENTS}
            chosen = {}
            for c in TAX_COMPONENTS:
                value = (amounts or {}).get(c)
                chosen[c] = remaining[c] if value is None else _money(value)
                if chosen[c] < 0 or chosen[c] > remaining[c]:
                    raise ValueError(f"Approved {c.upper()} must be between 0 and {remaining[c]} (eligible, not yet claimed)")
            if _total(chosen) <= 0:
                raise ValueError("Nothing left to approve - the eligible credit is already claimed or zero")
            g.approval_status, g.approval_period, g.approved_by, g.approved_at = APPROVED_FOR_GSTR3B, period, str(user_id), now
            for c in TAX_COMPONENTS:
                setattr(g, f"approved_{c}", chosen[c])
            action = "GST_ITC_APPROVED_FOR_GSTR3B"
        elif decision == "REJECT":
            self._clear_approval(g)
            g.approval_status = REJECTED_FOR_CLAIM
            action = "GST_ITC_REJECTED_FOR_CLAIM"
        elif decision == "UNDER_REVIEW":
            self._clear_approval(g)
            g.approval_status = UNDER_REVIEW
            action = "GST_ITC_APPROVAL_UNDER_REVIEW"
        else:
            self._clear_approval(g)
            action = "GST_ITC_APPROVAL_RESET"
        g.approval_comments = comments[:1000] or None
        g.updated_at = now
        self._audit(invoice_id, action, user_id, {
            "approval_status": g.approval_status, "approval_period": g.approval_period.isoformat() if g.approval_period else None,
            "approved": {c: str(getattr(g, f"approved_{c}")) for c in TAX_COMPONENTS if getattr(g, f"approved_{c}", None) is not None},
            "comments": g.approval_comments}, before)
        self.db.commit()
        return self.itc_detail(invoice_id)

    # ------------------------------------------------------------------ GSTR-3B filings
    def _require_closed_period(self, period: datetime.date) -> datetime.date:
        period = month_start(period)
        if period > month_start(self.today):
            raise ValueError("A return period cannot be in the future")
        if period == month_start(self.today):
            raise ValueError(f"The GSTR-3B for {period:%b %Y} can only be filed once the month is over "
                             f"(from {month_end(period) + datetime.timedelta(days=1):%d %b %Y})")
        return period

    def record_filing(self, period: datetime.date, filing_date: datetime.date, arn: str, user_id,
                      evidence_reference: Optional[str] = None, remarks: Optional[str] = None,
                      allocations: Optional[List[Dict[str, Any]]] = None, nil_return: bool = False) -> Dict[str, Any]:
        """Records a GSTR-3B as actually filed on the portal (nothing is submitted from here) with the ITC each
        invoice took in it - by default each approved invoice's approved amounts; ``allocations`` records what was
        really filed (per component, may be partial). Status FILED: credit counts as claimed only once the filing is
        verified (verify_filing) - a separate, explicit action, which the recorder may take."""
        period = self._require_closed_period(period)
        if filing_date is None:
            raise ValueError("filing_date is required")
        if filing_date > self.today:
            raise ValueError("The filing date cannot be in the future")
        if filing_date <= month_end(period):
            raise ValueError(f"A GSTR-3B for {period:%b %Y} is filed after the month ends (from "
                             f"{month_end(period) + datetime.timedelta(days=1):%d %b %Y})")
        arn = re.sub(r"\s+", "", (arn or "").upper())
        if not ARN_RE.match(arn):
            raise ValueError("ARN must be the 10-20 letters / digits shown on the filed GSTR-3B acknowledgement")
        clash = self.db.execute(select(Gstr3bFiling).where(
            (Gstr3bFiling.return_period == period) | (Gstr3bFiling.arn == arn))).scalars().first()
        if clash is not None:
            raise ValueError(f"A GSTR-3B is already recorded for {clash.return_period:%b %Y} with ARN {clash.arn} "
                             f"(filing {clash.filing_id}) - a return period and an ARN are recorded once")
        approved = {g.invoice_id: (g, i) for g, i, _s in self._rows_with_invoices(
            InvoiceGst.approval_status == APPROVED_FOR_GSTR3B, InvoiceGst.approval_period == period)}
        if allocations is None:
            plan = {inv: _components(g, "approved_") for inv, (g, _i) in approved.items()}
        else:
            plan = {}
            for item in allocations:
                inv = int(item.get("invoice_id"))
                if inv in plan:
                    raise ValueError(f"Invoice {inv} appears twice in the allocations")
                if inv not in approved:
                    raise ValueError(f"Invoice {inv} is not approved for the GSTR-3B of {period:%b %Y}")
                g = approved[inv][0]
                parts = {c: _money(item.get(c)) for c in TAX_COMPONENTS}
                for c in TAX_COMPONENTS:
                    cap = _money(getattr(g, f"approved_{c}"))
                    if parts[c] < 0 or parts[c] > cap:
                        raise ValueError(f"Invoice {approved[inv][1].invoice_number}: {c.upper()} {parts[c]} is more than "
                                         f"the approved {cap}")
                plan[inv] = parts
        plan = {inv: parts for inv, parts in plan.items() if _total(parts) > 0}
        if not plan and not nil_return:
            raise ValueError(f"Nothing is approved for the GSTR-3B of {period:%b %Y} - approve eligible credit first "
                             "(or record it as a nil-ITC filing)")
        existing = self._allocations(plan.keys())
        for inv, parts in plan.items():  # never allocate the same credit twice
            g = approved[inv][0]
            taken = self._net_claimed(g, existing.get(inv, []), include_pending=True)
            eligible = eligible_components(g)
            over = [c.upper() for c in TAX_COMPONENTS if taken[c] + parts[c] > eligible[c] + CENT]
            if over:
                raise ValueError(f"Invoice {approved[inv][1].invoice_number}: {', '.join(over)} would be claimed beyond "
                                 "the eligible credit (already claimed or in another filing)")
        filing = Gstr3bFiling(return_period=period, financial_year=financial_year_of(period), filing_status=FILING_FILED,
                              filing_date=filing_date, arn=arn, evidence_reference=(evidence_reference or "").strip()[:500] or None,
                              remarks=(remarks or "").strip()[:1000] or None, recorded_by=str(user_id))
        self.db.add(filing)
        self.db.flush()
        for inv, parts in plan.items():
            self.db.add(ItcClaimAllocation(invoice_id=inv, filing_id=filing.filing_id, return_period=period,
                                           entry_type=ALLOC_CLAIM, created_by=str(user_id), **parts))
        totals = {c: sum((p[c] for p in plan.values()), ZERO) for c in TAX_COMPONENTS}
        self.db.add(AuditLog(table_name="gstr3b_filing", record_id=filing.filing_id, action="GSTR3B_FILING_RECORDED",
                             changed_by=str(user_id), new_values={
                                 "period": period.isoformat(), "arn": arn, "filing_date": filing_date.isoformat(),
                                 "invoices": len(plan), "itc": {c: str(v) for c, v in totals.items()},
                                 "nil_return": not plan}))
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ValueError("This GSTR-3B (period / ARN) or one of its allocations is already recorded") from exc
        return self.filing_detail(filing.filing_id)

    def verify_filing(self, filing_id: int, user_id) -> Dict[str, Any]:
        """Finance confirms the recorded filing against the portal; only then do its allocations count as claimed
        (invoice credit -> CLAIMED / PARTIALLY_CLAIMED) and pending credit notes reduce it.

        Any user allowed to manage GST ITC may verify - including the Finance Executive who recorded the filing. That
        is recorded, never hidden: verified_by may equal recorded_by, ``self_verified`` is set (the database keeps the
        flag consistent with the two user ids) and the audit trail says SELF_VERIFICATION. Verification remains a
        separate action: recording a filing never verifies it or claims anything."""
        filing = self.db.execute(select(Gstr3bFiling).where(Gstr3bFiling.filing_id == filing_id).with_for_update()).scalars().first()
        if filing is None:
            raise LookupError(f"GSTR-3B filing {filing_id} not found")
        if filing.filing_status == FILING_VERIFIED:
            raise ValueError("This filing is already verified")
        same_user = str(user_id) == filing.recorded_by
        mode = VERIFICATION_SELF if same_user else VERIFICATION_MAKER_CHECKER
        now = _now()
        filing.filing_status, filing.verified_by, filing.verified_at, filing.updated_at = FILING_VERIFIED, str(user_id), now, now
        filing.self_verified = same_user
        try:
            self.db.flush()  # database checks fire here - before any credit is marked claimed
        except IntegrityError as exc:
            self.db.rollback()
            if same_user and any(name in str(exc.orig) for name in LEGACY_VERIFIER_CHECKS):
                raise ValueError("The database still refuses verification by the user who recorded the filing - "
                                 f"apply {SAME_USER_MIGRATION}") from exc
            raise
        mine = self.db.execute(select(ItcClaimAllocation).where(ItcClaimAllocation.filing_id == filing_id)).scalars().all()
        allocations = self._allocations(a.invoice_id for a in mine)
        for a in mine:
            g = self.db.get(InvoiceGst, a.invoice_id)
            if a.entry_type == ALLOC_CLAIM:
                if g.claimed_at is None:
                    g.claimed_at, g.claimed_by = now, filing.recorded_by
                g.claim_period = filing.return_period
            else:
                g.reclaim_period, g.reclaimed_at = filing.return_period, now
            self._refresh_claim_status(g, allocations.get(a.invoice_id, []))
            if g.itc_status == ITC_PARTIALLY_CLAIMED and (g.approval_status or NOT_REVIEWED) == APPROVED_FOR_GSTR3B:
                self._clear_approval(g)  # the rest needs a fresh approval for a later return
            g.updated_at = now
            parts = _components(a)
            self._audit(a.invoice_id, "GST_ITC_CLAIMED" if a.entry_type == ALLOC_CLAIM else "GST_ITC_RECLAIMED", user_id, {
                "return": "GSTR-3B", "period": filing.return_period.isoformat(), "arn": filing.arn,
                "filing_id": filing.filing_id, "itc": str(_total(parts)), **{c: str(v) for c, v in parts.items()},
                "itc_status": g.itc_status, "verification_mode": mode})
        note_gst = ZERO
        for note in self.pending_credit_notes(filing.return_period):  # a credit note's GST comes off this return
            gst = note.cgst + note.sgst + note.igst
            note.itc_period, note.updated_at = filing.return_period, now
            note_gst += gst
            self.db.add(AuditLog(table_name="vendor_note", record_id=note.note_id, action="GST_ITC_REDUCED_BY_CREDIT_NOTE",
                                 changed_by=str(user_id), new_values={"period": filing.return_period.isoformat(),
                                                                      "gst": str(gst), "filing_id": filing.filing_id}))
        verified = {"filing_status": FILING_VERIFIED, "allocations": len(mine), "credit_note_gst": str(note_gst),
                    "verification_mode": mode, "recorded_by": filing.recorded_by, "verified_by": str(user_id),
                    "recorded_at": filing.recorded_at.isoformat() if filing.recorded_at else None,
                    "verified_at": now.isoformat(), "same_user_as_recorder": same_user}
        self.db.add(AuditLog(table_name="gstr3b_filing", record_id=filing.filing_id, action="GSTR3B_FILING_VERIFIED",
                             changed_by=str(user_id), old_values={"filing_status": FILING_FILED}, new_values=verified))
        self.db.commit()
        return self.filing_detail(filing_id)

    def claim(self, period: datetime.date, user_id, arn: Optional[str] = None, filing_date: Optional[datetime.date] = None,
              evidence_reference: Optional[str] = None, remarks: Optional[str] = None) -> Dict[str, Any]:
        """Kept for the existing endpoint: credit is no longer marked claimed in one click - this records the
        period's filed GSTR-3B (ARN + filing date) with its approved credit, to be verified separately."""
        period = self._require_closed_period(period)
        if not arn or filing_date is None:
            raise ValueError("Record the actual GSTR-3B filing: the ARN and filing date are required - credit is only "
                             "marked claimed against a filed and verified return")
        return self.record_filing(period, filing_date, arn, user_id, evidence_reference, remarks)

    def reverse(self, invoice_ids: List[int], period: datetime.date, user_id,
                amounts: Optional[Dict[int, Dict[str, Any]]] = None, reason: Optional[str] = None) -> int:
        """Reverses claimed credit in a return (default: all of it, for the 180-day rule - not for a paid invoice).
        Partial amounts per invoice / component; recorded as REVERSAL allocations."""
        period, now, done = month_start(period), _now(), 0
        if period > month_start(self.today):
            raise ValueError("A return period cannot be in the future")
        rows = self._rows_with_invoices(InvoiceGst.invoice_id.in_(invoice_ids))
        allocations = self._allocations(g.invoice_id for g, _i, _s in rows)
        filing = self.db.execute(select(Gstr3bFiling).where(Gstr3bFiling.return_period == period)).scalars().first()
        for g, invoice, status in rows:
            mine = allocations.get(g.invoice_id, [])
            net = self._net_claimed(g, mine)
            if g.itc_status not in (ITC_CLAIMED, ITC_PARTIALLY_CLAIMED) or _total(net) <= 0:
                raise ValueError(f"Invoice {invoice.invoice_number}: only claimed credit can be reversed")
            if status == "PAID" and not reason:
                raise ValueError(f"Invoice {invoice.invoice_number} is paid - no reversal needed")
            if any(a.entry_type == ALLOC_REVERSAL and a.return_period == period for a, _s in mine):
                raise ValueError(f"Invoice {invoice.invoice_number}: a reversal is already recorded for {period:%b %Y}")
            wanted = (amounts or {}).get(g.invoice_id)
            parts = {c: (net[c] if wanted is None or wanted.get(c) is None else _money(wanted.get(c))) for c in TAX_COMPONENTS}
            for c in TAX_COMPONENTS:
                if parts[c] < 0 or parts[c] > net[c] + CENT:
                    raise ValueError(f"Invoice {invoice.invoice_number}: {c.upper()} reversal must be between 0 and {net[c]}")
            if _total(parts) <= 0:
                raise ValueError(f"Invoice {invoice.invoice_number}: nothing to reverse")
            text = (reason or f"Not paid within {REVERSAL_DAYS} days of the invoice date").strip()[:500]
            allocation = ItcClaimAllocation(invoice_id=g.invoice_id, filing_id=filing.filing_id if filing else None,
                                            return_period=period, entry_type=ALLOC_REVERSAL, reason=text,
                                            created_by=str(user_id), **parts)
            self.db.add(allocation)
            self._refresh_claim_status(g, mine + [(allocation, filing.filing_status if filing else None)])
            g.reversal_period, g.reversed_at, g.reversed_by, g.updated_at = period, now, str(user_id), now
            self._audit(invoice.invoice_id, "GST_ITC_REVERSED", user_id, {
                "period": period.isoformat(), "reason": text, "itc": str(_total(parts)),
                **{c: str(v) for c, v in parts.items()}, "itc_status": g.itc_status})
            done += 1
        self.db.commit()
        return done

    def reclaim(self, invoice_ids: List[int], period: datetime.date, user_id,
                amounts: Optional[Dict[int, Dict[str, Any]]] = None) -> int:
        """Re-claims reversed credit of a paid invoice in the GSTR-3B of ``period`` - which must be recorded; it
        counts once that filing is verified (immediately if it already is)."""
        period, now, done = month_start(period), _now(), 0
        filing = self.db.execute(select(Gstr3bFiling).where(Gstr3bFiling.return_period == period)).scalars().first()
        if filing is None:
            raise ValueError(f"Record the GSTR-3B filing of {period:%b %Y} first - a re-claim is part of that return")
        rows = self._rows_with_invoices(InvoiceGst.invoice_id.in_(invoice_ids))
        allocations = self._allocations(g.invoice_id for g, _i, _s in rows)
        for g, invoice, status in rows:
            mine = allocations.get(g.invoice_id, [])
            reversed_open = {c: ZERO for c in TAX_COMPONENTS}
            for a, st in mine:
                if a.entry_type == ALLOC_REVERSAL:
                    sign = 1
                elif a.entry_type == ALLOC_RECLAIM:
                    sign = -1
                else:
                    continue
                for c in TAX_COMPONENTS:
                    reversed_open[c] += sign * _money(getattr(a, c))
            legacy_reversal = g.itc_status == ITC_REVERSED and not mine  # reversed by the old one-click flow
            if legacy_reversal:
                reversed_open = _components(g)
            if status != "PAID" or _total(reversed_open) <= 0:
                raise ValueError(f"Invoice {invoice.invoice_number}: only reversed credit of a paid invoice can be re-claimed")
            if any(a.entry_type == ALLOC_RECLAIM and a.return_period == period for a, _s in mine):
                raise ValueError(f"Invoice {invoice.invoice_number}: a re-claim is already recorded for {period:%b %Y}")
            wanted = (amounts or {}).get(g.invoice_id)
            parts = {c: (reversed_open[c] if wanted is None or wanted.get(c) is None else _money(wanted.get(c)))
                     for c in TAX_COMPONENTS}
            for c in TAX_COMPONENTS:
                if parts[c] < 0 or parts[c] > reversed_open[c] + CENT:
                    raise ValueError(f"Invoice {invoice.invoice_number}: {c.upper()} re-claim must be between 0 and {reversed_open[c]}")
            allocation = ItcClaimAllocation(invoice_id=g.invoice_id, filing_id=filing.filing_id, return_period=period,
                                            entry_type=ALLOC_RECLAIM, created_by=str(user_id), **parts)
            self.db.add(allocation)
            if filing.filing_status == FILING_VERIFIED:
                if legacy_reversal:  # the old flow left no REVERSAL row: record it so the net stays right
                    self.db.add(ItcClaimAllocation(invoice_id=g.invoice_id, return_period=g.reversal_period or period,
                                                   entry_type=ALLOC_REVERSAL, created_by=str(user_id),
                                                   reason="Reversal recorded before allocations existed", **_components(g)))
                g.reclaim_period, g.reclaimed_at = period, now
                self._refresh_claim_status(g, mine + [(allocation, FILING_VERIFIED)])
            g.updated_at = now
            self._audit(invoice.invoice_id, "GST_ITC_RECLAIM_RECORDED", user_id, {
                "period": period.isoformat(), "filing_id": filing.filing_id, "filing_status": filing.filing_status,
                "itc": str(_total(parts)), **{c: str(v) for c, v in parts.items()}})
            done += 1
        self.db.commit()
        return done

    # ------------------------------------------------------------------ read models
    def _filing_dict(self, f: Gstr3bFiling, allocations: Optional[List[ItcClaimAllocation]] = None) -> Dict[str, Any]:
        out = {"filing_id": f.filing_id, "return_period": f"{f.return_period:%Y-%m}", "financial_year": f.financial_year,
               "filing_status": f.filing_status, "filing_date": f.filing_date, "arn": f.arn,
               "evidence_reference": f.evidence_reference, "remarks": f.remarks, "recorded_by": f.recorded_by,
               "recorded_at": f.recorded_at, "verified_by": f.verified_by, "verified_at": f.verified_at,
               "claims_effective": f.filing_status == FILING_VERIFIED, "self_verified": bool(f.self_verified),
               "verification_mode": None if f.filing_status != FILING_VERIFIED
               else VERIFICATION_SELF if f.self_verified else VERIFICATION_MAKER_CHECKER}
        if allocations is not None:
            numbers = dict(self.db.execute(select(Invoice.invoice_id, Invoice.invoice_number).where(
                Invoice.invoice_id.in_([a.invoice_id for a in allocations] or [0]))).all())
            totals = {t: {c: ZERO for c in TAX_COMPONENTS} for t in (ALLOC_CLAIM, ALLOC_REVERSAL, ALLOC_RECLAIM)}
            for a in allocations:
                for c in TAX_COMPONENTS:
                    totals[a.entry_type][c] += _money(getattr(a, c))
            out["allocations"] = [{"allocation_id": a.allocation_id, "invoice_id": a.invoice_id,
                                   "invoice_number": numbers.get(a.invoice_id), "entry_type": a.entry_type,
                                   **_with_total(_components(a)), "reason": a.reason, "created_by": a.created_by,
                                   "created_at": a.created_at} for a in allocations]
            out["totals"] = {t.lower(): _with_total(v) for t, v in totals.items()}
        return out

    def filing_detail(self, filing_id: int) -> Dict[str, Any]:
        f = self.db.get(Gstr3bFiling, filing_id)
        if f is None:
            raise LookupError(f"GSTR-3B filing {filing_id} not found")
        allocations = self.db.execute(select(ItcClaimAllocation).where(ItcClaimAllocation.filing_id == filing_id)
                                      .order_by(ItcClaimAllocation.allocation_id)).scalars().all()
        # Kept in the contract: the recorder may verify their own filing (always true now).
        return {**self._filing_dict(f, allocations), "self_verification_enabled": self.allow_self_verification}

    def filings(self, financial_year: Optional[str] = None, page: int = 1, page_size: int = 50) -> Dict[str, Any]:
        page, page_size = max(1, int(page)), min(max(1, int(page_size)), 200)
        stmt = select(Gstr3bFiling)
        if financial_year:
            stmt = stmt.where(Gstr3bFiling.financial_year == financial_year)
        rows = self.db.execute(stmt.order_by(Gstr3bFiling.return_period.desc())).scalars().all()
        sums = {}
        for a in self.db.execute(select(ItcClaimAllocation).where(
                ItcClaimAllocation.filing_id.in_([f.filing_id for f in rows] or [0]))).scalars():
            slot = sums.setdefault(a.filing_id, {t: {c: ZERO for c in TAX_COMPONENTS} for t in (ALLOC_CLAIM, ALLOC_REVERSAL, ALLOC_RECLAIM)})
            for c in TAX_COMPONENTS:
                slot[a.entry_type][c] += _money(getattr(a, c))
        items = []
        for f in rows[(page - 1) * page_size: page * page_size]:
            d = self._filing_dict(f)
            slot = sums.get(f.filing_id)
            d["totals"] = {t.lower(): _with_total(v) for t, v in slot.items()} if slot else None
            items.append(d)
        return {"items": items, "total": len(rows), "page": page, "page_size": page_size,
                "self_verification_enabled": self.allow_self_verification}

    def itc_detail(self, invoice_id: int) -> Dict[str, Any]:
        """One invoice's credit: register view, system suggestion vs Finance decision, approval, allocations."""
        found = self._rows_with_invoices(InvoiceGst.invoice_id == invoice_id)
        if not found:
            raise LookupError(f"Invoice {invoice_id} has no ITC record")
        g, invoice, status = found[0]
        from Backend.Data_Access_Layer.models.vendor import Vendor
        vendor = self.db.get(Vendor, invoice.vendor_id) if invoice.vendor_id else None
        allocations = self._allocations([invoice_id]).get(invoice_id, [])
        view = self._view(g, invoice, status, vendor.vendor_name if vendor else None,
                          has_claim_allocation=any(a.entry_type == ALLOC_CLAIM for a, _s in allocations))
        view.update(itc_review_state(g))
        view["eligibility_suggestion"] = self._suggestion(g, view.get("gstr2b"))
        view["net_claimed"] = _with_total(self._net_claimed(g, allocations))
        view["claim_status"] = self._claim_status(g, allocations)
        view["itc_position"] = self.itc_position(g, status, self.gstr2b_status(invoice), allocations)
        view["allocations"] = [{"allocation_id": a.allocation_id, "entry_type": a.entry_type,
                                "return_period": f"{a.return_period:%Y-%m}", "filing_id": a.filing_id, "filing_status": s,
                                "effective": a.entry_type == ALLOC_REVERSAL or s == FILING_VERIFIED,
                                **_with_total(_components(a)), "reason": a.reason, "created_by": a.created_by,
                                "created_at": a.created_at} for a, s in allocations]
        return view

    def _suggestion(self, g, twob: Optional[str]) -> Dict[str, Any]:
        """What the system would conclude - shown next to (never in place of) Finance's decision."""
        reasons = []
        status = ELIGIBLE
        if not g.supplier_gstin:
            status = INELIGIBLE
            reasons.append("Supplier has no GSTIN on the vendor master (s.16(2)(a))")
        elif _total(_components(g)) <= 0:
            status = INELIGIBLE
            reasons.append("No GST charged on the invoice")
        if twob == "ITC_UNAVAILABLE":
            status = INELIGIBLE
            reasons.append("GSTR-2B reports the credit as not available")
        elif twob in ("MISSING", "MISMATCH"):
            status = REVIEW if status == ELIGIBLE else status
            reasons.append("Not reconciled with the supplier's GSTR-2B (s.16(2)(aa))")
        hint = g.eligibility_reason if (not g.eligibility_locked and g.itc_eligibility == REVIEW) else None
        if hint:
            status = REVIEW if status == ELIGIBLE else status
            reasons.append(hint)
        if g.irn_status == IRN_MISSING:
            status = REVIEW if status == ELIGIBLE else status
            reasons.append("E-invoice IRN not recorded for an e-invoicing supplier")
        reasons.append("Receipt of goods / services (s.16(2)(b)) is confirmed by Finance - not checked automatically")
        return {"status": ELIGIBILITY_API[status], "reasons": reasons}

    @staticmethod
    def _claim_status(g, allocations: List[tuple]) -> str:
        """NOT_CLAIMED / APPROVED_FOR_GSTR3B / CLAIMED_IN_GSTR3B / PARTIALLY_CLAIMED / REVERSED / RECLAIMED."""
        if g.itc_status == ITC_REVERSED:
            return "REVERSED"
        if g.itc_status in (ITC_CLAIMED, ITC_PARTIALLY_CLAIMED):
            if any(a.entry_type == ALLOC_RECLAIM and s == FILING_VERIFIED for a, s in allocations):
                return "RECLAIMED"
            return "CLAIMED_IN_GSTR3B" if g.itc_status == ITC_CLAIMED else "PARTIALLY_CLAIMED"
        if (g.approval_status or NOT_REVIEWED) == APPROVED_FOR_GSTR3B:
            return APPROVED_FOR_GSTR3B
        return "NOT_CLAIMED"

    def itc_position(self, g, status: Optional[str], twob: Optional[str], allocations: List[tuple]) -> Dict[str, Any]:
        """The invoice's credit split, per component, into ALREADY_CLAIMED (verified returns, net of reversals) and -
        for the rest - ELIGIBLE, INELIGIBLE or PENDING_REVIEW, with the reasons. ``twob`` is gstr2b_status(invoice).

        ELIGIBLE (approvable for GSTR-3B now) needs every condition: Finance confirmed the credit ELIGIBLE (a system
        suggestion or a GSTR-2B match alone never is), the invoice is approved in AP, the supplier's GSTR-2B is imported
        and reconciled with the credit available, the IRN is on file when the supplier must e-invoice, and reversed
        credit is re-claimable (vendor paid). Read only - the existing rules decide, nothing is stored."""
        full = _components(g)
        claimed = {c: max(v, ZERO) for c, v in self._net_claimed(g, allocations).items()}
        rest = {c: max(full[c] - claimed[c], ZERO) for c in TAX_COMPONENTS}
        buckets = {p: {c: ZERO for c in TAX_COMPONENTS} for p in ITC_POSITIONS}
        buckets[ITC_ALREADY_CLAIMED] = claimed
        reasons: List[dict] = []

        def put(position: str, parts: Dict[str, Decimal], codes: List[str], detail: Optional[str] = None) -> None:
            if _total(parts) <= 0:
                return
            for c in TAX_COMPONENTS:
                buckets[position][c] += parts[c]
            # an amount held for several reasons is listed under each (the buckets count it once)
            reasons.extend({"position": position, "code": code, "label": ITC_REASON_LABELS.get(code, code),
                            "detail": detail, "itc": _total(parts)} for code in codes)

        if status in DEAD_INVOICE_STATUSES:
            put(ITC_INELIGIBLE, rest, ["INVOICE_REJECTED"])
        elif g.itc_eligibility in NO_CREDIT:
            put(ITC_INELIGIBLE, rest, ["ITC_INELIGIBLE"], g.eligibility_reason)
        elif g.itc_eligibility in UNDER_ELIGIBILITY_REVIEW:
            put(ITC_PENDING_REVIEW, rest, ["ELIGIBILITY_REVIEW"], g.eligibility_reason)
        else:
            eligible = eligible_components(g)
            open_ = {c: min(max(eligible[c] - claimed[c], ZERO), rest[c]) for c in TAX_COMPONENTS}
            put(ITC_INELIGIBLE, {c: rest[c] - open_[c] for c in TAX_COMPONENTS}, ["PARTIALLY_INELIGIBLE"],
                g.eligibility_reason)
            if twob == "ITC_UNAVAILABLE":
                put(ITC_INELIGIBLE, open_, ["GSTR2B_ITC_UNAVAILABLE"])
            else:
                holds = []
                if not g.eligibility_locked:
                    holds.append("ELIGIBILITY_NOT_CONFIRMED")
                if status not in CLAIMABLE_INVOICE_STATUSES:
                    holds.append("NOT_APPROVED")
                if g.irn_status == IRN_MISSING:
                    holds.append("IRN_MISSING")
                if twob is None:
                    holds.append("GSTR2B_NOT_CHECKED")
                elif twob in GSTR2B_BLOCKERS:
                    holds.append(GSTR2B_BLOCKERS[twob])
                reversed_open = sum((_total(_components(a)) * (1 if a.entry_type == ALLOC_REVERSAL else -1)
                                     for a, _s in allocations if a.entry_type in (ALLOC_REVERSAL, ALLOC_RECLAIM)), ZERO)
                if (reversed_open > 0 or g.itc_status == ITC_REVERSED) and status != "PAID":
                    holds.append("REVERSED_AWAITING_PAYMENT")
                put(ITC_PENDING_REVIEW if holds else ITC_ELIGIBLE, open_, holds)
        totals = {p: _total(b) for p, b in buckets.items()}
        position = (ITC_PENDING_REVIEW if totals[ITC_PENDING_REVIEW] > 0 else ITC_ELIGIBLE if totals[ITC_ELIGIBLE] > 0
                    else ITC_ALREADY_CLAIMED if totals[ITC_ALREADY_CLAIMED] > 0 else ITC_INELIGIBLE)
        return {"position": position, **{p.lower(): _with_total(b) for p, b in buckets.items()}, "reasons": reasons}

    def period_totals(self, invoice_ids: Iterable[int]) -> Dict[str, Any]:
        """Per-component ITC of a set of invoices: eligible (decision or suggestion; unconfirmed shown apart),
        ineligible, pending review, approved and not yet claimed, and claimed in verified returns (net of reversals)."""
        ids = [i for i in set(invoice_ids) if i is not None]
        rows = self.db.execute(select(InvoiceGst).where(InvoiceGst.invoice_id.in_(ids))).scalars().all() if ids else []
        allocations = self._allocations([g.invoice_id for g in rows])
        keys = ("eligible", "eligible_unconfirmed", "ineligible", "pending_review", "approved_awaiting_claim", "claimed")
        totals = {k: {c: ZERO for c in TAX_COMPONENTS} for k in keys}
        counts = {k: 0 for k in keys}

        def add(key, parts):
            if _total(parts) > 0:
                counts[key] += 1
            for c in TAX_COMPONENTS:
                totals[key][c] += parts[c]

        for g in rows:
            full, eligible = _components(g), eligible_components(g)
            mine = allocations.get(g.invoice_id, [])
            if g.itc_eligibility == ELIGIBLE:
                add("eligible", eligible)
                add("ineligible", {c: full[c] - eligible[c] for c in TAX_COMPONENTS})
                if not g.eligibility_locked:
                    add("eligible_unconfirmed", eligible)
            elif g.itc_eligibility in UNDER_ELIGIBILITY_REVIEW:
                add("pending_review", full)
            else:
                add("ineligible", full)
            net = self._net_claimed(g, mine)
            add("claimed", {c: max(net[c], ZERO) for c in TAX_COMPONENTS})
            if (g.approval_status or NOT_REVIEWED) == APPROVED_FOR_GSTR3B and not any(
                    a.entry_type == ALLOC_CLAIM and a.return_period == g.approval_period and s == FILING_VERIFIED
                    for a, s in mine):
                add("approved_awaiting_claim", _components(g, "approved_"))
        return {**{k: _with_total(v) for k, v in totals.items()}, "counts": counts}

    # ------------------------------------------------------------------ views
    @staticmethod
    def _blockers(g: InvoiceGst, status: Optional[str], twob: Optional[str]) -> List[str]:
        """Why pending credit cannot be claimed yet (empty = claimable, period aside). Same rules as
        "claimable" - kept next to it so the two never drift apart."""
        if g.itc_status != ITC_PENDING:
            return []
        out = []
        if g.itc_eligibility in UNDER_ELIGIBILITY_REVIEW:
            out.append("ELIGIBILITY_REVIEW")
        elif g.itc_eligibility != ELIGIBLE:
            out.append("ITC_INELIGIBLE")
        if status not in CLAIMABLE_INVOICE_STATUSES:
            out.append("NOT_APPROVED")
        if g.irn_status == IRN_MISSING:
            out.append("IRN_MISSING")
        if twob in GSTR2B_BLOCKERS:
            out.append(GSTR2B_BLOCKERS[twob])
        return out

    def period_readiness(self, period: datetime.date, views: Optional[List[dict]] = None) -> Dict[str, Any]:
        """Credit of invoices dated in one month: what its GSTR-3B can take now, and why the rest is held.
        Each month is reported on its own; 'Ready to claim' (claimable_now) stays the open return's figure."""
        period = month_start(period)
        views = self._all_views() if views is None else views
        last_closed = month_start(month_start(self.today) - datetime.timedelta(days=1))
        return_open = period <= last_closed
        rows = [v for v in views if v["invoice_date"] and month_start(v["invoice_date"]) == period]
        pending = [v for v in rows if v["itc_status"] == ITC_PENDING and v["itc_eligibility"] in (ELIGIBLE, REVIEW)]
        itc = lambda items: sum((v["itc"] for v in items), ZERO)
        ready = [v for v in pending if v["claimable"]] if return_open else []
        held_by: Dict[str, List[dict]] = {}
        for v in pending:
            reasons = list(v["claim_blockers"]) + ([] if return_open else ["RETURN_NOT_OPEN"])
            for reason in reasons:
                held_by.setdefault(reason, []).append(v)
        held = [v for v in pending if v not in ready]
        latest = self._gstr2b()[2]
        checked = latest is not None and any(v["gstr2b"] is not None for v in rows)
        return {
            "period": period, "return_open": return_open,
            "return_opens_on": None if return_open else month_end(period) + datetime.timedelta(days=1),
            "gstr2b": "CHECKED" if checked else "NOT_CHECKED",
            "pending_itc": itc(pending), "pending_count": len(pending),
            "gstr2b_matched_itc": itc([v for v in pending if v["gstr2b"] == "MATCHED"]),
            "ready_to_claim": itc(ready), "ready_count": len(ready),
            "held_itc": itc(held), "held_count": len(held),
            # an invoice is listed under every reason that applies, so these may add up to more than held_itc
            "held_by_reason": [{"reason": r, "label": BLOCKER_LABELS.get(r, r), "count": len(vs), "itc": itc(vs)}
                               for r, vs in sorted(held_by.items(), key=lambda kv: list(BLOCKER_LABELS).index(kv[0])
                                                   if kv[0] in BLOCKER_LABELS else 99)],
            "claimed_in_period": itc([v for v in views if v["claim_period"] == period and v["itc_status"] == ITC_CLAIMED]),
        }

    def _view(self, g: InvoiceGst, invoice: Invoice, status: Optional[str], vendor_name: Optional[str],
              has_claim_allocation: Optional[bool] = None) -> dict:
        unpaid = status != "PAID"
        age = (self.today - invoice.invoice_date).days if invoice.invoice_date else None
        risk = None
        claimed = g.itc_status in (ITC_CLAIMED, ITC_PARTIALLY_CLAIMED)
        if unpaid and (g.itc_status == ITC_PENDING or claimed) and age is not None and g.itc_eligibility == ELIGIBLE:
            risk = "REVERSAL_DUE" if age > REVERSAL_DAYS and claimed else "AT_RISK" if age >= AT_RISK_DAYS else None
        if g.itc_status == ITC_REVERSED and not unpaid:
            risk = "RECLAIM"
        twob = self.gstr2b_status(invoice) if g.itc_eligibility == ELIGIBLE else None
        return {
            "invoice_id": invoice.invoice_id, "invoice_number": invoice.invoice_number, "invoice_date": invoice.invoice_date,
            "vendor_name": vendor_name, "supplier_gstin": g.supplier_gstin, "supply_type": g.supply_type,
            "invoice_status": status, "taxable_value": g.taxable_value, "cgst": g.cgst, "sgst": g.sgst, "igst": g.igst,
            "cess": g.cess, "itc": g.cgst + g.sgst + g.igst + g.cess, "itc_eligibility": g.itc_eligibility,
            "eligibility_reason": g.eligibility_reason, "itc_status": g.itc_status, "claim_period": g.claim_period,
            "irn_status": g.irn_status, "irn": g.irn, "reverse_charge": g.reverse_charge,
            "reversal_due_date": g.reversal_due_date, "days_since_invoice": age, "risk": risk, "gstr2b": twob,
            "claimable": (g.itc_status == ITC_PENDING and g.itc_eligibility == ELIGIBLE and status in CLAIMABLE_INVOICE_STATUSES
                          and g.irn_status != IRN_MISSING and twob in (None, "MATCHED")),
            "claim_blockers": self._blockers(g, status, twob),
            "itc_eligibility_api_status": ELIGIBILITY_API.get(g.itc_eligibility, g.itc_eligibility),
            "eligibility_basis": "FINANCE_DECISION" if g.eligibility_locked else "SYSTEM_SUGGESTION",
            "approval_status": g.approval_status or NOT_REVIEWED, "approval_period": g.approval_period,
            # LEGACY = claimed with the old one-click claim, before GSTR-3B filings were recorded (no ARN on file)
            "claim_source": (None if has_claim_allocation is None or g.itc_status not in CLAIMED_STATES or g.claimed_at is None
                             else "GSTR3B_FILING" if has_claim_allocation else "LEGACY"),
        }

    def _all_views(self) -> List[dict]:
        from Backend.Data_Access_Layer.models.vendor import Vendor
        names = dict(self.db.execute(select(Vendor.vendor_id, Vendor.vendor_name)).all())
        with_claims = set(self.db.execute(select(ItcClaimAllocation.invoice_id).where(
            ItcClaimAllocation.entry_type == ALLOC_CLAIM)).scalars())
        return [self._view(g, i, s, names.get(i.vendor_id), has_claim_allocation=g.invoice_id in with_claims)
                for g, i, s in self._rows_with_invoices()]

    def register(self, month: Optional[datetime.date] = None) -> Dict[str, Any]:
        month = month_start(month or self.today)
        views = self._all_views()
        in_month = [v for v in views if v["invoice_date"] and month_start(v["invoice_date"]) == month]
        sum_itc = lambda rows: sum((v["itc"] for v in rows), ZERO)
        last_closed = month_start(month_start(self.today) - datetime.timedelta(days=1))
        open_claim = [v for v in views if v["claimable"] and v["invoice_date"] <= month_end(last_closed)]
        note_gst = sum((n.cgst + n.sgst + n.igst for n in self.pending_credit_notes(last_closed)), ZERO)
        periods = []
        cursor = month_start(self.today)
        for _ in range(6):
            claimed = [v for v in views if v["claim_period"] == cursor]
            periods.append({"period": cursor, "label": cursor.strftime("%b %Y"), "claimed": sum_itc(claimed),
                            "invoices": len(claimed), "due_date": gstr3b_due(cursor)})
            cursor = month_start(cursor - datetime.timedelta(days=1))
        return {
            "as_of": self.today, "month": month,
            "summary": {
                "itc_in_month": sum_itc([v for v in in_month if v["itc_eligibility"] == ELIGIBLE]),
                "claimable_now": sum_itc(open_claim) - note_gst, "claimable_count": len(open_claim),
                "credit_note_gst": note_gst,
                "claim_period": last_closed, "claim_due": gstr3b_due(last_closed),
                "irn_missing": sum(1 for v in views if v["irn_status"] == IRN_MISSING and v["itc_status"] == ITC_PENDING),
                "review": sum(1 for v in views if v["itc_eligibility"] == REVIEW),
                "blocked_itc": sum_itc([v for v in views if v["itc_eligibility"] == BLOCKED]),
                "at_risk": sum(1 for v in views if v["risk"] == "AT_RISK"),
                "reversal_due": sum(1 for v in views if v["risk"] == "REVERSAL_DUE"),
                "reclaim": sum(1 for v in views if v["risk"] == "RECLAIM"),
                "gstr2b": "CHECKED" if self._gstr2b()[2] else "NOT_CHECKED",
                "gstr2b_period": self._gstr2b()[2],
                "gstr2b_held": sum(1 for v in views if v["itc_status"] == ITC_PENDING and v["gstr2b"] in GSTR2B_HELD
                                   and v["invoice_status"] in CLAIMABLE_INVOICE_STATUSES),
            },
            "period_readiness": self.period_readiness(month, views),
            "invoices": in_month,
            "attention": [v for v in views if v["risk"] or v["irn_status"] == IRN_MISSING or v["itc_eligibility"] == REVIEW][:50],
            "periods": periods,
        }

    def position(self) -> Dict[str, Any]:
        """For management: credit to claim in the open return, and credit at risk of being lost
        (180-day rule, IRN missing, not matched in GSTR-2B), with the year's claimed credit."""
        views = self._all_views()
        last_closed = month_start(month_start(self.today) - datetime.timedelta(days=1))
        fy_start = datetime.date(self.today.year if self.today.month >= 4 else self.today.year - 1, 4, 1)
        claimable = [v for v in views if v["claimable"] and v["invoice_date"] <= month_end(last_closed)]
        note_gst = sum((n.cgst + n.sgst + n.igst for n in self.pending_credit_notes(last_closed)), ZERO)
        at_risk = [v for v in views if v["itc_eligibility"] == ELIGIBLE and v["itc_status"] in (ITC_PENDING, ITC_CLAIMED) and (
            v["risk"] in ("AT_RISK", "REVERSAL_DUE") or (v["itc_status"] == ITC_PENDING and (
                v["irn_status"] == IRN_MISSING or v["gstr2b"] in GSTR2B_HELD)))]
        total = lambda rows: sum((v["itc"] for v in rows), ZERO)
        return {"claim_period": last_closed, "claim_due": gstr3b_due(last_closed),
                "claimable": total(claimable) - note_gst, "claimable_count": len(claimable),
                "at_risk": total(at_risk), "at_risk_count": len(at_risk),
                "blocked": total([v for v in views if v["itc_eligibility"] == BLOCKED]),
                "claimed_fy": total([v for v in views if v["claim_period"] and v["claim_period"] >= fy_start and v["itc_status"] == ITC_CLAIMED])}

    def attention(self) -> Dict[str, Any]:
        data = self.register()
        s = data["summary"]
        return {"summary": s, "claim_due": s["claim_due"], "claim_period": s["claim_period"]}
