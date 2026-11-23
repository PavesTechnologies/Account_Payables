# Backend/Business_Layer/services/invoice_approval_service.py
"""Runtime engine for the policy-driven, multi-level invoice approval
workflow: send_for_approval creates a one-time snapshot of whichever
ApprovalPolicy matches the invoice (see ApprovalPolicyService.match_policy
and ApproverResolverService.resolve); approve/reject then walk that
snapshot level by level, never re-consulting the policy again (spec
section 14 - a later policy edit must never affect an already-running
approval).

Follows the same shape as ProcurementService's PR approval flow
(Backend/Business_Layer/services/procurement_service.py): plain
ValueError for every business-rule violation, no internal
try/except/rollback (the route layer owns that, exactly like
procurement_route.py), an AuditLog row per meaningful transition.
"""
from __future__ import annotations

import datetime
from typing import List, Optional

from Backend.Data_Access_Layer.dao.approval_policy_dao import ApprovalPolicyDAO
from Backend.Data_Access_Layer.dao.invoice_approval_dao import InvoiceApprovalDAO
from Backend.Data_Access_Layer.dao.invoice_dao import InvoiceDAO
from Backend.Data_Access_Layer.dao.tds_dao import TdsDAO
from Backend.Data_Access_Layer.models.approval import (
    InvoiceApproval,
    InvoiceApprovalStep,
    InvoiceApprovalStepApprover,
)
from Backend.Data_Access_Layer.models.audit import AuditLog
from Backend.Business_Layer.services.approval_policy_service import ApprovalPolicyService
from Backend.Business_Layer.services.approval_access_service import ApprovalAccessDenied
from Backend.Business_Layer.services.approver_resolver_service import ApproverResolverService
from Backend.Business_Layer.services.tds_determination_service import require_tds_ready_for_approval
from Backend.Business_Layer.services.notification_events import APNotificationEvents
from Backend.Business_Layer.services.segregation_of_duties_service import SegregationOfDutiesService

STATUS_CODE_OCR_REVIEWED = "OCR_REVIEWED"
STATUS_CODE_PENDING_APPROVAL = "PENDING_APPROVAL"
STATUS_CODE_APPROVED = "APPROVED"
STATUS_CODE_REJECTED = "REJECTED"
STATUS_CODE_RETURNED_FOR_REVIEW = "RETURNED_FOR_REVIEW"


class InvoiceApprovalService:
    def __init__(self, db):
        self.db = db
        self.invoice_dao = InvoiceDAO(db)
        self.approval_dao = InvoiceApprovalDAO(db)
        self.policy_dao = ApprovalPolicyDAO(db)
        self.policy_service = ApprovalPolicyService(db)
        self.resolver = ApproverResolverService(db)
        self.tds_dao = TdsDAO(db)

    # =========================================================
    # Send for approval
    # =========================================================

    def send_for_approval(self, invoice_id: int, user_id) -> InvoiceApproval:
        """Performs the real OCR_REVIEWED -> PENDING_APPROVAL transition (see apply_ocr_review's
        docstring) — before this, PENDING_APPROVAL meant nothing more specific than "reviewed";
        after it, PENDING_APPROVAL means "sent, awaiting a decision" and nothing else does."""
        invoice = self.invoice_dao.get_invoice_by_id_locked(invoice_id)
        if invoice is None:
            raise ValueError(f"Invoice {invoice_id} not found")

        current_code = invoice.status.status_code if invoice.status else None
        if current_code != STATUS_CODE_OCR_REVIEWED:
            raise ValueError(
                f"Invoice {invoice_id} cannot be sent for approval while in status {current_code}"
            )

        if self.approval_dao.get_active_invoice_approval_for_invoice(invoice_id) is not None:
            raise ValueError(f"Invoice {invoice_id} already has an approval in progress")

        if invoice.department_id is None or invoice.purchase_category_id is None:
            raise ValueError(
                "Invoice is missing department/purchase category - required before it can be "
                "sent for approval"
            )

        require_tds_ready_for_approval(invoice_id, self.tds_dao.get_invoice_tds_by_invoice_id(invoice_id))

        # Configuration-caused failures (no matching policy, no active levels,
        # no eligible approver) are re-raised unchanged; the only addition is
        # an Admin WORKFLOW_CONFIGURATION_BLOCKED notification, written in its
        # own transaction because the route rolls this one back.
        try:
            policy = self.policy_service.match_policy(
                invoice.department_id, invoice.purchase_category_id, invoice.net_amount
            )
            levels = sorted(
                (level for level in self.policy_dao.get_levels_for_policy(policy.id) if level.is_active),
                key=lambda level: level.level_number,
            )
            if not levels:
                raise ValueError(f"Approval policy '{policy.name}' has no active levels configured")

            # Resolve every level's approvers up front - if any level can't be
            # resolved, abort with no side effects at all rather than creating
            # a partially initialized workflow (spec section 28).
            resolved_levels = []
            for level in levels:
                approver_uuids = self.resolver.resolve(
                    level.approver_type,
                    role_code=level.role_code,
                    user_uuid=level.user_uuid,
                    department_id=invoice.department_id,
                )
                if not approver_uuids:
                    descriptor = level.role_code or level.approver_type
                    raise ValueError(f"No active approver found for level {level.level_number} ({descriptor})")
                resolved_levels.append((level, approver_uuids))
        except ValueError as e:
            APNotificationEvents(self.db).workflow_configuration_blocked(invoice, str(e), user_id)
            raise

        instance = InvoiceApproval(
            invoice_id=invoice.invoice_id,
            approval_policy_id=policy.id,
            status="IN_PROGRESS",
        )
        self.approval_dao.create_invoice_approval(instance)
        self.db.flush()

        now = datetime.datetime.now(datetime.timezone.utc)
        first_step, first_approver_uuids = None, []
        for index, (level, approver_uuids) in enumerate(resolved_levels):
            is_first = index == 0
            step = InvoiceApprovalStep(
                invoice_approval_id=instance.invoice_approval_id,
                level_number=level.level_number,
                approver_type=level.approver_type,
                approval_rule=level.approval_rule,
                role_code=level.role_code,
                department_id=invoice.department_id if level.approver_type == "DEPARTMENT_APPROVER" else None,
                status="PENDING" if is_first else "WAITING",
                started_at=now if is_first else None,
            )
            self.approval_dao.create_step(step)
            self.db.flush()
            if is_first:
                first_step, first_approver_uuids = step, approver_uuids

            for approver_uuid in approver_uuids:
                self.approval_dao.create_step_approver(
                    InvoiceApprovalStepApprover(
                        approval_step_id=step.id,
                        user_uuid=approver_uuid,
                        status="PENDING" if is_first else "WAITING",
                    )
                )

        pending_approval_status = self._require_invoice_status(STATUS_CODE_PENDING_APPROVAL)
        invoice.status_id = pending_approval_status.status_id
        invoice.updated_by = str(user_id) if user_id is not None else None

        self._record_audit(
            invoice.invoice_id, "INVOICE_SENT_FOR_APPROVAL", user_id,
            {
                "invoice_approval_id": instance.invoice_approval_id,
                "approval_policy_id": policy.id,
                "status_code": STATUS_CODE_PENDING_APPROVAL,
            },
        )
        APNotificationEvents(self.db).approval_step_pending(invoice, first_step, first_approver_uuids, user_id)

        self.db.commit()
        # Recurring fast-track: an in-tolerance invoice under an active agreement is approved
        # without waiting (only for schedules the Finance Manager marked fast-track).
        from Backend.Business_Layer.services.recurring_service import RecurringService
        RecurringService(self.db).fast_track(instance.invoice_id)
        return self.approval_dao.get_invoice_approval_by_id(instance.invoice_approval_id)

    # =========================================================
    # Approve / Reject
    # =========================================================

    def approve(self, invoice_id: int, user_id, comments: Optional[str]) -> InvoiceApproval:
        instance = self._require_active_instance(invoice_id)
        step = self.approval_dao.get_active_step_locked(instance.invoice_approval_id)
        if step is None:
            raise ValueError("There is no active approval step for this invoice")

        step_approver = self._require_assigned_approver(step, user_id)
        SegregationOfDutiesService(self.db).check_approve(instance.invoice_id, user_id)

        now = datetime.datetime.now(datetime.timezone.utc)
        step_approver.status = "APPROVED"
        step_approver.decided_at = now
        step_approver.comments = comments

        self._record_audit(
            instance.invoice_id, "INVOICE_APPROVAL_STEP_DECISION", user_id,
            {
                "invoice_approval_id": instance.invoice_approval_id,
                "level_number": step.level_number,
                "decision": "APPROVED",
                "comments": comments,
            },
        )

        step_complete = self._is_step_complete(step)
        APNotificationEvents(self.db).approval_decided(step, step_approver.user_uuid, step_complete)
        if step_complete:
            self._advance_or_complete(instance, step, user_id)

        self.db.commit()
        return self.approval_dao.get_invoice_approval_by_id(instance.invoice_approval_id)

    def auto_approve(self, invoice_id: int, actor: str, reason: str, label: str = "AP automation") -> InvoiceApproval:
        """AP automation (ap_automation_service.py): completes an invoice's just-created approval
        workflow without a human decision - only for a PO invoice that passed every touchless
        control and is at or below the configured auto-approval amount. Every step is marked
        APPROVED and its assigned approvers SKIPPED (they never decided), the invoice moves to
        APPROVED and the same approved / TDS-verification notifications go out, so Finance still
        verifies TDS before the invoice can be marked ready for payment."""
        instance = self._require_active_instance(invoice_id)
        now = datetime.datetime.now(datetime.timezone.utc)
        for step in sorted(instance.steps, key=lambda s: s.level_number):
            for approver in self.approval_dao.get_approvers_for_step(step.id):
                approver.status = "SKIPPED"
                approver.decided_at = now
                approver.comments = f"Auto-approved by {label}: {reason}"[:500]
            step.status = "APPROVED"
            step.started_at = step.started_at or now
            step.completed_at = now

        instance.status = "APPROVED"
        instance.completed_at = now
        approved_status = self._require_invoice_status(STATUS_CODE_APPROVED)
        invoice = self.invoice_dao.get_invoice_by_id_locked(instance.invoice_id)
        invoice.status_id = approved_status.status_id
        invoice.updated_by = str(actor)

        self._record_audit(
            instance.invoice_id, "INVOICE_AUTO_APPROVED", actor,
            {"invoice_approval_id": instance.invoice_approval_id, "reason": reason},
        )
        events = APNotificationEvents(self.db)
        events.invoice_approved(invoice, actor)
        events.tds_verification_required(invoice, actor)
        self.db.commit()
        return self.approval_dao.get_invoice_approval_by_id(instance.invoice_approval_id)

    def reject(self, invoice_id: int, user_id, comments: str) -> InvoiceApproval:
        if not comments or not comments.strip():
            raise ValueError("A comment is required to reject an invoice")
        comments = comments.strip()

        instance = self._require_active_instance(invoice_id)
        step = self.approval_dao.get_active_step_locked(instance.invoice_approval_id)
        if step is None:
            raise ValueError("There is no active approval step for this invoice")

        step_approver = self._require_assigned_approver(step, user_id)

        now = datetime.datetime.now(datetime.timezone.utc)
        step_approver.status = "REJECTED"
        step_approver.decided_at = now
        step_approver.comments = comments

        for other in self.approval_dao.get_approvers_for_step(step.id):
            if other.id != step_approver.id and other.status == "PENDING":
                other.status = "SKIPPED"

        step.status = "REJECTED"
        step.completed_at = now

        instance.status = "REJECTED"
        instance.completed_at = now

        rejected_status = self._require_invoice_status(STATUS_CODE_REJECTED)
        invoice = self.invoice_dao.get_invoice_by_id_locked(instance.invoice_id)
        invoice.status_id = rejected_status.status_id
        invoice.updated_by = str(user_id)

        APNotificationEvents(self.db).approval_decided(step, step_approver.user_uuid, True)

        self._record_audit(
            instance.invoice_id, "INVOICE_REJECTED", user_id,
            {
                "invoice_approval_id": instance.invoice_approval_id,
                "level_number": step.level_number,
                "comments": comments,
            },
        )

        self.db.commit()
        return self.approval_dao.get_invoice_approval_by_id(instance.invoice_approval_id)

    def send_back(self, invoice_id: int, user_id, comments: str) -> InvoiceApproval:
        """An eligible approver returns the invoice to the AP Executive for correction instead
        of approving/rejecting it outright (spec section 8-10: distinct from reject() — REJECTED
        is a terminal outcome, RETURNED_FOR_REVIEW lets the AP Executive edit and resubmit).

        Cancels this approval cycle (status="CANCELLED", a valid chk_invoice_approval_status
        value — no schema change needed) rather than reusing or deleting it, so it stays in
        history. Resubmission is just the existing apply_ocr_review flow (which already always
        ends at OCR_REVIEWED) followed by calling send_for_approval again — that already creates
        a brand new InvoiceApproval row for the same invoice_id once this one is no longer
        "active" (get_active_invoice_approval_for_invoice filters to PENDING/IN_PROGRESS only),
        so no separate resubmit method is needed here.

        Neither InvoiceApprovalStep nor InvoiceApprovalStepApprover has a distinct
        "returned"/"sent back" value in their CHECK constraints (step: WAITING/PENDING/APPROVED/
        REJECTED/SKIPPED/CANCELLED; approver: WAITING/PENDING/APPROVED/REJECTED/SKIPPED) — adding
        one would be a schema change beyond this task's scope. The step itself uses the existing
        CANCELLED value (matching the instance); the acting approver's own decision row uses
        REJECTED (closest existing semantic: this approver did not clear the invoice at this
        step) — the real distinction from an outright reject lives in the AuditLog action
        (INVOICE_SENT_BACK) and the instance/invoice status (CANCELLED / RETURNED_FOR_REVIEW),
        not in this one row's status value.
        """
        if not comments or not comments.strip():
            raise ValueError("A reason is required to send an invoice back for review")
        comments = comments.strip()

        instance = self._require_active_instance(invoice_id)
        step = self.approval_dao.get_active_step_locked(instance.invoice_approval_id)
        if step is None:
            raise ValueError("There is no active approval step for this invoice")

        step_approver = self._require_assigned_approver(step, user_id)

        now = datetime.datetime.now(datetime.timezone.utc)
        step_approver.status = "REJECTED"
        step_approver.decided_at = now
        step_approver.comments = comments

        for other in self.approval_dao.get_approvers_for_step(step.id):
            if other.id != step_approver.id and other.status == "PENDING":
                other.status = "SKIPPED"

        step.status = "CANCELLED"
        step.completed_at = now

        instance.status = "CANCELLED"
        instance.completed_at = now

        returned_status = self._require_invoice_status(STATUS_CODE_RETURNED_FOR_REVIEW)
        invoice = self.invoice_dao.get_invoice_by_id_locked(instance.invoice_id)
        invoice.status_id = returned_status.status_id
        invoice.updated_by = str(user_id)

        notification_events = APNotificationEvents(self.db)
        notification_events.approval_decided(step, step_approver.user_uuid, True)
        notification_events.invoice_returned(invoice, comments, user_id)

        self._record_audit(
            instance.invoice_id, "INVOICE_SENT_BACK", user_id,
            {
                "invoice_approval_id": instance.invoice_approval_id,
                "level_number": step.level_number,
                "comments": comments,
            },
        )

        self.db.commit()
        return self.approval_dao.get_invoice_approval_by_id(instance.invoice_approval_id)

    # =========================================================
    # Read
    # =========================================================

    def get_approval_detail(self, invoice_id: int) -> InvoiceApproval:
        # Message must contain "not found" — invoice_approval_route.py's _status_code_for maps
        # on that substring to decide 404 vs 422, and the frontend's useInvoiceApproval in turn
        # treats a 404 here as "not sent for approval yet" (a normal, expected state for any
        # invoice that hasn't been sent), not a real error. The previous wording ("has no
        # approval history") didn't contain that substring, so this 422'd instead — surfacing as
        # a scary red error banner on every invoice that simply hasn't been sent yet.
        instance = self.approval_dao.get_latest_invoice_approval_for_invoice(invoice_id)
        if instance is None:
            raise ValueError(f"Invoice {invoice_id} approval not found - it has not been sent for approval yet")
        return instance

    def get_steps(self, invoice_id: int) -> List[InvoiceApprovalStep]:
        return self.get_approval_detail(invoice_id).steps

    def get_all_statuses(self):
        return self.invoice_dao.get_all_statuses()

    # =========================================================
    # Internal helpers
    # =========================================================

    def _require_active_instance(self, invoice_id: int) -> InvoiceApproval:
        instance = self.approval_dao.get_active_invoice_approval_for_invoice(invoice_id)
        if instance is None:
            raise ValueError(f"Invoice {invoice_id} has no approval in progress")
        return instance

    def _require_assigned_approver(self, step: InvoiceApprovalStep, user_id) -> InvoiceApprovalStepApprover:
        user_uuid = self.resolver.resolve_user_uuid(user_id)
        if user_uuid is None:
            raise ApprovalAccessDenied("Could not resolve the current user's identity for approval purposes")

        step_approver = self.approval_dao.get_step_approver(step.id, user_uuid)
        if step_approver is None:
            raise ApprovalAccessDenied("You are not an assigned approver for the current approval step")
        if step_approver.status in ("APPROVED", "REJECTED"):
            raise ValueError(f"Your decision on this step has already been recorded ({step_approver.status})")
        if step_approver.status != "PENDING":  # e.g. SKIPPED: the task was withdrawn / taken by another approver
            raise ApprovalAccessDenied("This approval step is no longer assigned to you")
        if not self.resolver.is_eligible_now(user_uuid, step.approver_type, step.role_code, step.department_id):
            raise ApprovalAccessDenied("You are no longer an active/eligible approver for this step")
        return step_approver

    def _is_step_complete(self, step: InvoiceApprovalStep) -> bool:
        approvers = self.approval_dao.get_approvers_for_step(step.id)
        if step.approval_rule == "ANY_ONE":
            if any(a.status == "APPROVED" for a in approvers):
                for a in approvers:
                    if a.status == "PENDING":
                        a.status = "SKIPPED"
                return True
            return False
        # ALL
        return all(a.status == "APPROVED" for a in approvers)

    def _advance_or_complete(self, instance: InvoiceApproval, current_step: InvoiceApprovalStep, user_id) -> None:
        now = datetime.datetime.now(datetime.timezone.utc)
        current_step.status = "APPROVED"
        current_step.completed_at = now

        remaining = [s for s in instance.steps if s.level_number > current_step.level_number]
        next_step = min(remaining, key=lambda s: s.level_number) if remaining else None

        if next_step is not None:
            next_step.status = "PENDING"
            next_step.started_at = now
            next_approvers = self.approval_dao.get_approvers_for_step(next_step.id)
            for approver in next_approvers:
                approver.status = "PENDING"
            APNotificationEvents(self.db).approval_step_pending(
                lambda: self.invoice_dao.get_invoice_by_id(instance.invoice_id),
                next_step, [a.user_uuid for a in next_approvers], user_id,
            )
            return

        instance.status = "APPROVED"
        instance.completed_at = now

        approved_status = self._require_invoice_status(STATUS_CODE_APPROVED)
        invoice = self.invoice_dao.get_invoice_by_id_locked(instance.invoice_id)
        invoice.status_id = approved_status.status_id
        invoice.updated_by = str(user_id)

        self._record_audit(
            instance.invoice_id, "INVOICE_APPROVED", user_id,
            {"invoice_approval_id": instance.invoice_approval_id},
        )
        events = APNotificationEvents(self.db)
        events.invoice_approved(invoice, user_id)
        events.tds_verification_required(invoice, user_id)

    def _require_invoice_status(self, status_code: str):
        status = self.invoice_dao.get_status_by_code(status_code)
        if status is None:
            raise ValueError(f"Status '{status_code}' is not configured for the INVOICE module")
        return status

    def _record_audit(self, invoice_id: int, action: str, user_id, values: dict) -> None:
        self.approval_dao.create_audit_log(
            AuditLog(
                table_name="invoice",
                record_id=invoice_id,
                action=action,
                changed_by=str(user_id) if user_id is not None else None,
                new_values={k: v for k, v in values.items() if v is not None} or None,
            )
        )
