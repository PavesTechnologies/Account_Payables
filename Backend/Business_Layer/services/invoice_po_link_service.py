# Backend/Business_Layer/services/invoice_po_link_service.py
"""Invoice -> purchase order linking.

``invoice.po_id`` is the only thing that ties an invoice to a PO - matching, approval routing
(department / category come from the PO's requisition) and payment-term compliance (PO terms
are authoritative for a PO invoice) all read it. The PO number printed on the PDF is only a
reference; it is resolved here to an actual PO id, never trusted as-is.

Rules, applied to every link (automatic or manual):
  * the PO exists and belongs to the invoice's vendor
  * the PO is OPEN (CLOSED / CANCELLED orders cannot take new invoices)
  * the invoice has not entered approval yet (re-linking afterwards would change the approval
    routing and the terms that were approved)

Automatic linking (from the extracted PO number) never guesses: it uses the same exact,
vendor-scoped, OPEN-only, unique match as AP automation (APAutomationDAO.find_open_po), and
silently does nothing when there is no single match - the invoice then stays visibly
"not linked" for a person to resolve with link().

Never commits - callers own the transaction.
"""
from __future__ import annotations

import datetime
import logging
from typing import Any, Optional

from Backend.Business_Layer.utils import invoice_status
from Backend.Data_Access_Layer.dao.ap_automation_dao import APAutomationDAO
from Backend.Data_Access_Layer.models.audit import AuditLog
from Backend.Data_Access_Layer.models.invoice import Invoice, InvoiceLine
from Backend.Data_Access_Layer.models.master import StatusMaster
from Backend.Data_Access_Layer.models.purchase import PurchaseRequisition
from Backend.Data_Access_Layer.models.purchase_order import PurchaseOrder

logger = logging.getLogger(__name__)

INVOICE_TYPE_PO = "PO"
LINKABLE_PO_STATUS_CODES = frozenset({"OPEN"})
# Before approval only - see module docstring.
LINKABLE_INVOICE_STATUS_CODES = frozenset(
    invoice_status.EDITABLE_STATUSES_FOR_OCR_REVIEW | {invoice_status.STATUS_CODE_OCR_REVIEWED, "DRAFT"}
)

ACTION_PO_LINKED = "INVOICE_PO_LINKED"
SOURCE_EXTRACTED_REFERENCE = "EXTRACTED_REFERENCE"
SOURCE_MANUAL = "MANUAL"


class PurchaseOrderLinkError(ValueError):
    """A link that the rules above refuse. ValueError so existing route error mapping applies."""


def extracted_po_number(raw_extracted_data: Any) -> Optional[str]:
    """PO number read from the document (inbound_document.raw_extracted_data)."""
    if not isinstance(raw_extracted_data, dict):
        return None
    reference = raw_extracted_data.get("reference")
    value = reference.get("po_number") if isinstance(reference, dict) else None
    if value in (None, ""):
        value = raw_extracted_data.get("po_number")  # flatter shape of the older pipeline
    if isinstance(value, dict):
        value = value.get("value")
    value = str(value).strip() if value not in (None, "") else ""
    return value or None


class InvoicePOLinkService:
    def __init__(self, db):
        self.db = db

    # ------------------------------------------------------------------
    # Lookups
    # ------------------------------------------------------------------
    def get_invoice(self, invoice_id: int) -> Optional[Invoice]:
        return self.db.query(Invoice).filter(Invoice.invoice_id == invoice_id).first()

    def get_purchase_order(self, po_id: int) -> Optional[PurchaseOrder]:
        return self.db.query(PurchaseOrder).filter(PurchaseOrder.po_id == po_id).first()

    def _status_code(self, status_id) -> Optional[str]:
        if status_id is None:
            return None
        return self.db.query(StatusMaster.status_code).filter(StatusMaster.status_id == status_id).scalar()

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def validate(self, invoice, po: Optional[PurchaseOrder], po_id: Optional[int] = None) -> PurchaseOrder:
        if po is None:
            raise PurchaseOrderLinkError(f"Purchase order {po_id} not found")
        if po.vendor_id != invoice.vendor_id:
            raise PurchaseOrderLinkError(
                f"Purchase order {po.po_number} belongs to a different vendor than invoice "
                f"{invoice.invoice_number}; an invoice can only be linked to its own vendor's purchase order"
            )
        po_status = self._status_code(po.status_id)
        if po_status not in LINKABLE_PO_STATUS_CODES:
            raise PurchaseOrderLinkError(
                f"Purchase order {po.po_number} is {po_status or 'in an unknown status'} and cannot be linked; "
                "only OPEN purchase orders accept invoices"
            )
        return po

    def validate_po_id(self, invoice, po_id: int) -> PurchaseOrder:
        return self.validate(invoice, self.get_purchase_order(po_id), po_id)

    # ------------------------------------------------------------------
    # Automatic link from the PO number printed on the invoice
    # ------------------------------------------------------------------
    def auto_link_from_reference(self, invoice, po_number: Optional[str], user_id=None) -> Optional[PurchaseOrder]:
        """Links an unlinked invoice to the vendor's single OPEN PO with this number.
        Returns the PO, or None (nothing changed) when already linked / no unique match."""
        if invoice.po_id is not None or not po_number or invoice.vendor_id is None:
            return None
        po = APAutomationDAO(self.db).find_open_po(invoice.vendor_id, po_number)
        if po is None:
            logger.info("Invoice %s: PO reference %r matches no single OPEN PO of vendor %s",
                        getattr(invoice, "invoice_id", None), po_number, invoice.vendor_id)
            return None
        self._apply(invoice, po, user_id, SOURCE_EXTRACTED_REFERENCE, previous_po_id=None)
        return po

    def auto_link_invoice_id(self, invoice_id: int, user_id=None) -> Optional[PurchaseOrder]:
        invoice = self.get_invoice(invoice_id)
        return self.auto_link_invoice(invoice, user_id) if invoice is not None else None

    def auto_link_invoice(self, invoice, user_id=None) -> Optional[PurchaseOrder]:
        """For an existing, still-editable PO invoice with no PO: resolve the document's PO number
        and also fill the approval context from the PO's requisition (re-check path)."""
        if invoice.po_id is not None or (invoice.invoice_type or "").upper() != INVOICE_TYPE_PO:
            return None
        if self._status_code(invoice.status_id) not in LINKABLE_INVOICE_STATUS_CODES:
            return None
        document = getattr(invoice, "inbound_document", None)
        po = self.auto_link_from_reference(
            invoice, extracted_po_number(getattr(document, "raw_extracted_data", None)), user_id
        )
        if po is not None:
            self._apply_approval_context(invoice, po)
        return po

    # ------------------------------------------------------------------
    # Manual link (by PO id)
    # ------------------------------------------------------------------
    def link(self, invoice_id: int, po_id: int, user_id=None):
        """Links an existing PO to an invoice by PO id, then re-evaluates payment terms against
        the PO. Returns (invoice, po, payment_term_record)."""
        invoice = self.get_invoice(invoice_id)
        if invoice is None:
            raise ValueError(f"Invoice {invoice_id} not found")
        status_code = self._status_code(invoice.status_id)
        if status_code not in LINKABLE_INVOICE_STATUS_CODES:
            raise PurchaseOrderLinkError(
                f"The purchase order of invoice {invoice.invoice_number} cannot be changed while it is "
                f"{status_code}; return it for review first"
            )
        po = self.validate_po_id(invoice, po_id)
        previous_po_id = invoice.po_id
        if previous_po_id != po.po_id:
            self._apply(invoice, po, user_id, SOURCE_MANUAL, previous_po_id=previous_po_id)
        self._apply_approval_context(invoice, po)

        # Lazy import: payment_term_compliance_service -> ... -> invoice_process_service imports us.
        from Backend.Business_Layer.services.payment_term_compliance_service import PaymentTermComplianceService
        record = PaymentTermComplianceService(self.db).evaluate_invoice(invoice, user_id)
        self.db.flush()
        return invoice, po, record

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _apply(self, invoice, po: PurchaseOrder, user_id, source: str, previous_po_id: Optional[int]) -> None:
        if previous_po_id is not None and previous_po_id != po.po_id:
            # Line links pointed at the old PO's lines - matching re-links them against the new PO.
            (self.db.query(InvoiceLine)
             .filter(InvoiceLine.invoice_id == invoice.invoice_id, InvoiceLine.po_line_id.isnot(None))
             .update({InvoiceLine.po_line_id: None}, synchronize_session="fetch"))
        invoice.po_id = po.po_id
        invoice.invoice_type = INVOICE_TYPE_PO
        if user_id is not None:
            invoice.updated_by = str(user_id)
        if hasattr(invoice, "updated_at"):
            invoice.updated_at = datetime.datetime.utcnow()
        self.db.add(AuditLog(
            table_name="invoice",
            record_id=invoice.invoice_id,
            action=ACTION_PO_LINKED,
            changed_by=str(user_id) if user_id is not None else None,
            old_values={"po_id": previous_po_id},
            new_values={"po_id": po.po_id, "po_number": po.po_number, "source": source},
        ))

    def _apply_approval_context(self, invoice, po: PurchaseOrder) -> None:
        """PO invoice: department / category always come from the PO's requisition (same rule as
        invoice_process_service._resolve_approval_context)."""
        pr = self.db.query(PurchaseRequisition).filter(PurchaseRequisition.id == po.pr_id).first()
        if pr is not None:
            invoice.department_id = pr.department_id
            invoice.purchase_category_id = pr.purchase_category_id
