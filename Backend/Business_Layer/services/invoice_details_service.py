from Backend.Business_Layer.services.tds_determination_service import compute_payable_amount
from Backend.Business_Layer.services.vendor_note_service import applied_notes_total, applied_notes_totals
from Backend.Data_Access_Layer.dao.invoice_details_dao import InvoiceDetailsDAO
from Backend.Data_Access_Layer.dao.invoice_dao import InvoiceDAO
from Backend.Data_Access_Layer.dao.tds_dao import TdsDAO
from Backend.Data_Access_Layer.dao.vendor_dao import VendorDAO
from Backend.API_Layer.interface.invoice_details_interface import InvoiceDetailsResponse

class InvoiceDetailsService:
    def __init__(self, db):
        self.db = db
        self.invoice_details_dao = InvoiceDetailsDAO(db)
        self.vendor_dao = VendorDAO(db)
        self.invoice_dao = InvoiceDAO(db)
        self.tds_dao = TdsDAO(db)

    def get_invoice_history(self, invoice_id: int):
        """Chronological ap.audit_log trail for this invoice — see InvoiceHistoryEventDTO for
        which actions land here vs. under a different table_name."""
        if self.invoice_details_dao.get_invoice_details_by_id(invoice_id) is None:
            raise ValueError(f"Invoice {invoice_id} not found")
        return self.invoice_dao.get_audit_log_for_record("invoice", invoice_id)

    def get_invoice_details_by_id(self, invoice_id):
        try:
            result =self.invoice_details_dao.get_invoice_details_by_id(invoice_id)
            if result is None:
                raise ValueError(f"Invoice with ID {invoice_id} not found.")
            status_code = self.invoice_details_dao.get_status_master_by_id(result.status_id) if result.status_id else None
            vendor_details = self.vendor_dao.get_vendor_by_id(result.vendor_id) if result.vendor_id else None
            vendor_name = vendor_details.vendor_name if vendor_details else None
            tds = self.tds_dao.get_invoice_tds_by_invoice_id(result.invoice_id)
            po_number = self.invoice_details_dao.get_po_numbers_by_ids([result.po_id]).get(result.po_id)
            return InvoiceDetailsResponse(
                invoice_id=result.invoice_id,
                invoice_number=result.invoice_number,
                vendor_id=result.vendor_id,
                inbound_document_id=result.inbound_document_id,
                vendor_name=vendor_name,
                invoice_type=result.invoice_type,
                invoice_date=result.invoice_date,
                due_date=result.due_date,
                currency_id=result.currency_id,
                gross_amount=result.gross_amount,
                discount_amount=result.discount_amount,
                tax_amount=result.tax_amount,
                net_amount=result.net_amount,
                amount_paid=result.amount_paid,
                po_id=result.po_id,
                po_number=po_number,
                payment_term_id=result.payment_term_id,
                department_id=result.department_id,
                purchase_category_id=result.purchase_category_id,
                status_code=status_code,
                tds_applicable=tds.tds_applicable if tds else None,
                tds_amount=tds.tds_amount if tds else None,
                payable_amount=compute_payable_amount(result.net_amount, tds) - applied_notes_total(self.db, result.invoice_id),
            )
        except Exception as e:
            raise Exception(f"Error retrieving invoice details: {str(e)}")
    def get_all_invoice_details(self, invoice_ids=None):
        """Every invoice, or only ``invoice_ids`` in that order (approval queue / approver scope)."""
        try:
            if invoice_ids is None:
                results = self.invoice_details_dao.get_all_invoice_details()
            else:
                order = {invoice_id: i for i, invoice_id in enumerate(invoice_ids)}
                results = sorted(self.invoice_details_dao.get_all_invoice_details(list(order)),
                                 key=lambda r: order.get(r.invoice_id, len(order)))
            # One bulk query for every invoice_tds row on the page, instead of one
            # query per invoice - see TdsDAO.get_invoice_tds_by_invoice_ids.
            tds_by_invoice_id = self.tds_dao.get_invoice_tds_by_invoice_ids(
                [result.invoice_id for result in results]
            )
            notes = applied_notes_totals(self.db, [result.invoice_id for result in results])
            # Bulk lookups for status code and vendor name: per-row lookups made ~5
            # queries per invoice (vendor loaded with addresses/tax/banks).
            status_codes = self.invoice_details_dao.get_status_codes_by_ids(r.status_id for r in results)
            vendor_names = self.invoice_details_dao.get_vendor_names_by_ids(r.vendor_id for r in results)
            po_numbers = self.invoice_details_dao.get_po_numbers_by_ids(r.po_id for r in results)
            invoice_details_list = []
            for result in results:
                status_code = status_codes.get(result.status_id)
                vendor_name = vendor_names.get(result.vendor_id)
                tds = tds_by_invoice_id.get(result.invoice_id)
                invoice_details_list.append(
                    InvoiceDetailsResponse(
                        invoice_id=result.invoice_id,
                        invoice_number=result.invoice_number,
                        vendor_id=result.vendor_id,
                        inbound_document_id=result.inbound_document_id,
                        vendor_name=vendor_name,
                        invoice_type=result.invoice_type,
                        invoice_date=result.invoice_date,
                        due_date=result.due_date,
                        currency_id=result.currency_id,
                        gross_amount=result.gross_amount,
                        discount_amount=result.discount_amount,
                        tax_amount=result.tax_amount,
                        net_amount=result.net_amount,
                        amount_paid=result.amount_paid,
                        po_id=result.po_id,
                        po_number=po_numbers.get(result.po_id),
                        payment_term_id=result.payment_term_id,
                        department_id=result.department_id,
                        purchase_category_id=result.purchase_category_id,
                        status_code=status_code,
                        tds_applicable=tds.tds_applicable if tds else None,
                        tds_amount=tds.tds_amount if tds else None,
                        payable_amount=compute_payable_amount(result.net_amount, tds) - notes.get(result.invoice_id, 0),
                    )
                )
            return invoice_details_list
        except Exception as e:
            raise Exception(f"Error retrieving all invoice details: {str(e)}")
