# Backend/Business_Layer/services/approval_access_service.py
"""Who may see which invoices because they are an Approver.

Approval ownership lives in ap.invoice_approval_step_approver (user_uuid on the current step) -
never invoice.created_by, the AP Executive work assignment, or historical approver rows. The
authenticated user is resolved from the JWT (request.state.user) to that user_uuid; nothing a
client sends is used as the approver identity.

"Approver-scoped" user: holds an approval decision permission and none of the permissions that
already grant org-wide invoice visibility (AP intake/review, TDS, Finance/payments, management).
INVOICE_VIEW alone does not count - every AP invoice group (Intake / Approver / Finance) carries
it. Such a user sees only invoices they are, or were, an approver on; acting on one still needs
the current assignment (InvoiceApprovalService._require_assigned_approver).

Mixed-role users (e.g. an AP Executive who also approves, or Admin) keep their broader view; the
Approval Queue (queue=approval) is still strictly their own current assignments.
"""
from __future__ import annotations

from typing import List, Optional

from Backend.API_Layer.middleware.permission_base_access import has_permissions
from Backend.Business_Layer.services.approver_resolver_service import ApproverResolverService
from Backend.Data_Access_Layer.dao.invoice_approval_dao import InvoiceApprovalDAO

APPROVER_PERMISSIONS = ["INVOICE_APPROVE", "INVOICE_REJECT", "INVOICE_SEND_BACK"]

# Any of these = the user's role already sees invoices beyond their own approval tasks.
BROAD_INVOICE_ACCESS_PERMISSIONS = [
    "INVOICE_CREATE", "INVOICE_BULK_UPLOAD", "INVOICE_OCR_REVIEW", "INVOICE_SEND_FOR_APPROVAL",
    "INVOICE_TDS_VIEW", "INVOICE_TDS_DETERMINE", "INVOICE_TDS_EDIT", "INVOICE_TDS_VERIFY",
    "INVOICE_PAYMENT_TERM_VERIFY", "PAYMENT_VIEW", "PAYMENT_PROCESS",
    "AP_MANAGEMENT_DASHBOARD_VIEW", "AP_MANAGEMENT_REPORTS_VIEW", "AP_AUTOMATION_MANAGE",
]


class ApprovalAccessDenied(ValueError):
    """The user is not (or no longer) allowed to see / act on this invoice's approval.
    A ValueError so existing callers keep working; routes map it to HTTP 403."""


def is_approver_scoped(user) -> bool:
    return bool(user) and has_permissions(user, APPROVER_PERMISSIONS) \
        and not has_permissions(user, BROAD_INVOICE_ACCESS_PERMISSIONS)


def user_id_of(user) -> Optional[str]:
    if not user:
        return None
    value = user.get("user_id") or user.get("sub")
    return str(value) if value not in (None, "") else None


class ApprovalAccessService:
    def __init__(self, db):
        self.db = db
        self.dao = InvoiceApprovalDAO(db)
        self.resolver = ApproverResolverService(db)

    def user_uuid(self, user):
        user_id = user_id_of(user)
        return self.resolver.resolve_user_uuid(user_id) if user_id else None

    def approval_queue_invoice_ids(self, user) -> List[int]:
        """The authenticated user's current, actionable approval tasks (one per invoice)."""
        return self.dao.actionable_invoice_ids(self.user_uuid(user))

    def visible_invoice_ids(self, user) -> Optional[List[int]]:
        """None = no approver scoping (the user's role sees all invoices it already could)."""
        if not is_approver_scoped(user):
            return None
        return self.dao.invoice_ids_for_approver(self.user_uuid(user))

    def can_view_invoice(self, user, invoice_id: int) -> bool:
        if not is_approver_scoped(user):
            return True
        return self.dao.is_approver_of_invoice(invoice_id, self.user_uuid(user))

    def require_can_view_invoice(self, user, invoice_id: int) -> None:
        if not self.can_view_invoice(user, invoice_id):
            raise ApprovalAccessDenied(f"Invoice {invoice_id} is not assigned to you for approval")
