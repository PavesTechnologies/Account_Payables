from Backend.Data_Access_Layer.models.invoice import Invoice, InvoiceAttachment
from Backend.Data_Access_Layer.models.inbound_document import InboundDocument
from Backend.Data_Access_Layer.models.master import StatusMaster
from Backend.Data_Access_Layer.models.purchase_order import PurchaseOrder
from Backend.Data_Access_Layer.models.vendor import Vendor

class InvoiceDetailsDAO:
    def __init__(self, db):
        self.db = db
    def get_invoice_details_by_id(
        self,
        invoice_id: int,
    ) -> Invoice | None:

        if invoice_id is None:
            return None

        return (
            self.db.query(Invoice)
            .filter(Invoice.invoice_id == invoice_id)
            .first()
        )
    def get_all_invoice_details(self, invoice_ids=None) -> list[Invoice]:
        """All invoices, or only ``invoice_ids`` (approver scoping) - filtered in SQL."""
        query = self.db.query(Invoice)
        if invoice_ids is not None:
            ids = list(invoice_ids)
            if not ids:
                return []
            query = query.filter(Invoice.invoice_id.in_(ids))
        return query.all()

    def invoice_id_by_inbound_document_id(self, inbound_document_id: int) -> int | None:
        if inbound_document_id is None:
            return None
        row = (
            self.db.query(InboundDocument.invoice_id)
            .filter(InboundDocument.inbound_document_id == inbound_document_id)
            .first()
        )
        return row[0] if row else None
    def get_status_master_by_id(self, status_id: int) -> StatusMaster | None:
        if status_id is None:
            return None

        result = self.db.query(StatusMaster).filter(StatusMaster.status_id == status_id).first()
        return result.status_code if result else None
    def get_status_codes_by_ids(self, status_ids) -> dict:
        """status_id -> status_code for many ids in one query (list views)."""
        ids = {s for s in status_ids if s is not None}
        if not ids:
            return {}
        rows = (
            self.db.query(StatusMaster.status_id, StatusMaster.status_code)
            .filter(StatusMaster.status_id.in_(ids))
            .all()
        )
        return {r.status_id: r.status_code for r in rows}

    def get_po_numbers_by_ids(self, po_ids) -> dict:
        """po_id -> po_number for many ids in one query."""
        ids = {p for p in po_ids if p is not None}
        if not ids:
            return {}
        rows = (
            self.db.query(PurchaseOrder.po_id, PurchaseOrder.po_number)
            .filter(PurchaseOrder.po_id.in_(ids))
            .all()
        )
        return {r.po_id: r.po_number for r in rows}

    def get_vendor_names_by_ids(self, vendor_ids) -> dict:
        """vendor_id -> vendor_name for many ids in one query (list views) - avoids
        loading each vendor with its addresses, tax and bank rows just for the name."""
        ids = {v for v in vendor_ids if v is not None}
        if not ids:
            return {}
        rows = (
            self.db.query(Vendor.vendor_id, Vendor.vendor_name)
            .filter(Vendor.vendor_id.in_(ids))
            .all()
        )
        return {r.vendor_id: r.vendor_name for r in rows}

    def file_name_by_inbound_document_id(self, inbound_document_id: int) -> str | None:
        if inbound_document_id is None:
            return None

        result = (
            self.db.query(InboundDocument)
            .filter(InboundDocument.inbound_document_id == inbound_document_id)
            .first()
        )
        return result.file_path if result else None