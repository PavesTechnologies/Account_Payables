# Backend/Data_Access_Layer/dao/finance_overview_dao.py
"""Row-level queries behind the AP block of the Financial Overview dashboard
(Business_Layer/services/finance_overview_service.py).

Unlike ap_reporting_dao, which reports on TODAY, these queries are written for a
chosen point in time: `invoice_rows_upto` returns every invoice raised on or
before a date, and `cleared_allocations` returns payments by the date they
cleared, so the service can rebuild an invoice's balance AS AT the end of the
selected period instead of using invoice.amount_paid (which is only ever the
balance right now).

Each method is one query returning plain tuples; every amount rule is applied in
the service, with the same definitions as ap_reporting_service, so a figure on
the Financial Overview equals the same figure on the AP dashboard.
"""
import datetime
from typing import Iterable, List, Optional

from sqlalchemy import func

from Backend.Data_Access_Layer.models.approval import InvoiceApproval
from Backend.Data_Access_Layer.models.inbound_document import InboundDocument
from Backend.Data_Access_Layer.models.invoice import Invoice, InvoiceIssue
from Backend.Data_Access_Layer.models.master import Currency, PaymentTerm, StatusMaster
from Backend.Data_Access_Layer.models.payment import Payment, PaymentInvoice
from Backend.Data_Access_Layer.models.payment_terms import InvoicePaymentTerm
from Backend.Data_Access_Layer.models.purchase import Department, PurchaseCategory
from Backend.Data_Access_Layer.models.tds import InvoiceTds
from Backend.Data_Access_Layer.models.vendor import Vendor

CLEARED_PAYMENT_CODE = "CLEARED"
#: Allocations on a payment that is raised but has not cleared: the money is
#: committed and is no longer payable, though it has not left the bank.
PENDING_PAYMENT_CODES = ("SCHEDULED", "SENT")
#: An approval row is a *decision* only once it has finished one way or the other.
DECIDED_APPROVAL_STATUSES = ("APPROVED", "REJECTED")


class FinanceOverviewDAO:
    def __init__(self, db):
        self.db = db

    # -----------------------------------------------------------------
    # Invoices
    # -----------------------------------------------------------------
    def invoice_rows_upto(
        self,
        to_date: datetime.date,
        vendor_id: Optional[int] = None,
        department_id: Optional[int] = None,
    ) -> List[tuple]:
        """Every invoice raised on or before `to_date`, with the master data the
        overview needs.

        The ageing snapshot and the "outstanding" figure are both taken as at
        `to_date`, so this deliberately does NOT filter by the start of the
        period - an invoice raised two years ago and still unpaid is part of
        today's payables.

        Returns (Invoice, vendor_id, vendor_name, status_code, status_name,
        currency_code, currency_symbol, department_name, category_name,
        InvoicePaymentTerm|None, term_name, InvoiceTds|None).
        """
        query = (
            self.db.query(
                Invoice,
                Vendor.vendor_id,
                Vendor.vendor_name,
                StatusMaster.status_code,
                StatusMaster.status_name,
                Currency.currency_code,
                Currency.symbol,
                Department.name,
                PurchaseCategory.name,
                InvoicePaymentTerm,
                PaymentTerm.term_name,
                InvoiceTds,
            )
            .join(Vendor, Vendor.vendor_id == Invoice.vendor_id)
            .outerjoin(StatusMaster, StatusMaster.status_id == Invoice.status_id)
            .outerjoin(Currency, Currency.currency_id == Invoice.currency_id)
            .outerjoin(Department, Department.id == Invoice.department_id)
            .outerjoin(PurchaseCategory, PurchaseCategory.id == Invoice.purchase_category_id)
            .outerjoin(InvoicePaymentTerm, InvoicePaymentTerm.invoice_id == Invoice.invoice_id)
            .outerjoin(PaymentTerm, PaymentTerm.payment_term_id == Invoice.payment_term_id)
            .outerjoin(InvoiceTds, InvoiceTds.invoice_id == Invoice.invoice_id)
            .filter(Invoice.invoice_date <= to_date)
        )
        if vendor_id is not None:
            query = query.filter(Invoice.vendor_id == vendor_id)
        if department_id is not None:
            query = query.filter(Invoice.department_id == department_id)
        return query.order_by(Invoice.invoice_date.asc(), Invoice.invoice_id.asc()).all()

    # -----------------------------------------------------------------
    # Payments
    # -----------------------------------------------------------------
    def cleared_allocations(
        self,
        paid_from: Optional[datetime.date] = None,
        paid_to: Optional[datetime.date] = None,
        vendor_id: Optional[int] = None,
        department_id: Optional[int] = None,
    ) -> List[tuple]:
        """One row per CLEARED allocation, dated by the day the money actually
        moved: (invoice_id, vendor_id, paid_on, allocated_amount, currency_code).

        `paid_from` is optional on purpose - the "paid as at a date" calculation
        needs every allocation up to a date, with no lower bound.
        """
        paid_on = func.coalesce(Payment.payment_date, Payment.scheduled_date).label("paid_on")
        query = (
            self.db.query(
                PaymentInvoice.invoice_id,
                Invoice.vendor_id,
                paid_on,
                PaymentInvoice.allocated_amount,
                Currency.currency_code,
            )
            .select_from(PaymentInvoice)
            .join(Payment, Payment.payment_id == PaymentInvoice.payment_id)
            .join(StatusMaster, StatusMaster.status_id == Payment.status_id)
            .join(Invoice, Invoice.invoice_id == PaymentInvoice.invoice_id)
            .outerjoin(Currency, Currency.currency_id == Payment.currency_id)
            .filter(StatusMaster.status_code == CLEARED_PAYMENT_CODE)
        )
        if paid_from is not None:
            query = query.filter(paid_on >= paid_from)
        if paid_to is not None:
            query = query.filter(paid_on <= paid_to)
        if vendor_id is not None:
            query = query.filter(Invoice.vendor_id == vendor_id)
        if department_id is not None:
            query = query.filter(Invoice.department_id == department_id)
        return query.order_by(paid_on.asc()).all()

    def reserved_by_invoice(self, invoice_ids: Iterable[int]) -> dict:
        """{invoice_id: amount committed by payments raised but not yet cleared}.

        Same rule as ap_reporting_dao: a SCHEDULED or SENT payment has taken the
        money out of what is still payable, even though it is not in
        amount_paid yet, so a part-paid invoice is never counted twice.
        """
        ids = list(invoice_ids)
        if not ids:
            return {}
        rows = (
            self.db.query(PaymentInvoice.invoice_id, func.coalesce(func.sum(PaymentInvoice.allocated_amount), 0))
            .join(Payment, Payment.payment_id == PaymentInvoice.payment_id)
            .join(StatusMaster, StatusMaster.status_id == Payment.status_id)
            .filter(PaymentInvoice.invoice_id.in_(ids), StatusMaster.status_code.in_(PENDING_PAYMENT_CODES))
            .group_by(PaymentInvoice.invoice_id)
            .all()
        )
        return {invoice_id: amount for invoice_id, amount in rows}

    # -----------------------------------------------------------------
    # Processing timeline
    # -----------------------------------------------------------------
    def decision_dates(self, invoice_ids: Iterable[int]) -> dict:
        """{invoice_id: date the approve/reject decision was taken}.

        Taken from invoice_approval.completed_at on a finished approval run. An
        invoice still in the queue has no entry, which is what makes it count as
        "pending approval" in the overview.
        """
        ids = list(invoice_ids)
        if not ids:
            return {}
        rows = (
            self.db.query(InvoiceApproval.invoice_id, func.max(InvoiceApproval.completed_at))
            .filter(
                InvoiceApproval.invoice_id.in_(ids),
                InvoiceApproval.status.in_(DECIDED_APPROVAL_STATUSES),
                InvoiceApproval.completed_at.isnot(None),
            )
            .group_by(InvoiceApproval.invoice_id)
            .all()
        )
        return {invoice_id: completed.date() for invoice_id, completed in rows if completed is not None}

    def received_dates(self, invoice_ids: Iterable[int]) -> dict:
        """{invoice_id: date the document reached AP}.

        inbound_document.received_at is the real arrival date for e-mail / scan
        intake. Invoices keyed in by hand have no inbound document; the service
        falls back to invoice.created_at for those.
        """
        ids = list(invoice_ids)
        if not ids:
            return {}
        rows = (
            self.db.query(InboundDocument.invoice_id, func.min(InboundDocument.received_at))
            .filter(InboundDocument.invoice_id.in_(ids))
            .group_by(InboundDocument.invoice_id)
            .all()
        )
        return {invoice_id: received.date() for invoice_id, received in rows if received is not None}

    def open_issues(self, invoice_ids: Iterable[int]) -> dict:
        """{invoice_id: description of its newest unresolved issue} - the
        "exception" line the overview shows against an invoice in a queue."""
        ids = list(invoice_ids)
        if not ids:
            return {}
        rows = (
            self.db.query(InvoiceIssue.invoice_id, InvoiceIssue.description, InvoiceIssue.issue_type)
            .filter(
                InvoiceIssue.invoice_id.in_(ids),
                InvoiceIssue.resolved_at.is_(None),
                InvoiceIssue.severity.in_(("WARNING", "ERROR")),
            )
            .order_by(InvoiceIssue.invoice_id, InvoiceIssue.created_at.desc())
            .all()
        )
        out = {}
        for invoice_id, description, issue_type in rows:
            out.setdefault(invoice_id, description or issue_type)
        return out

    # -----------------------------------------------------------------
    # Filter options
    # -----------------------------------------------------------------
    def vendors_with_invoices(self) -> List[tuple]:
        """(vendor_id, vendor_name) for vendors that have at least one invoice -
        the vendor filter only ever needs to offer these."""
        return (
            self.db.query(Vendor.vendor_id, Vendor.vendor_name)
            .join(Invoice, Invoice.vendor_id == Vendor.vendor_id)
            .group_by(Vendor.vendor_id, Vendor.vendor_name)
            .order_by(Vendor.vendor_name)
            .all()
        )

    def departments(self) -> List[tuple]:
        """(id, name) for departments that appear on at least one invoice."""
        return (
            self.db.query(Department.id, Department.name)
            .join(Invoice, Invoice.department_id == Department.id)
            .group_by(Department.id, Department.name)
            .order_by(Department.name)
            .all()
        )
