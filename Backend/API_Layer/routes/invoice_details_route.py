from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from Backend.Business_Layer.services.invoice_details_service import InvoiceDetailsService
from Backend.Business_Layer.services.approval_access_service import ApprovalAccessService, is_approver_scoped
from Backend.API_Layer.interface.invoice_details_interface import InvoiceDetailsResponse, InvoiceHistoryEventDTO
from Backend.API_Layer.middleware.permission_base_access import permission_based_access
from Backend.Data_Access_Layer.dao.invoice_details_dao import InvoiceDetailsDAO
from Backend.API_Layer.utils.s3_utils import view_from_s3, download_from_s3
import logging
router = APIRouter()

# Any permission that already implies invoice visibility — INVOICE_VIEW now exists as the real
# unifying "can view this invoice" permission, but is kept alongside the others (rather than
# replacing them) since a pure Approver/Finance user's group grants INVOICE_VIEW too, while a
# user who somehow only holds one of the narrower permissions below should still see history.
_HISTORY_VIEW_PERMISSIONS = [
    "INVOICE_VIEW",
    "INVOICE_APPROVAL_VIEW",
    "INVOICE_SEND_FOR_APPROVAL",
    "INVOICE_APPROVE",
    "INVOICE_REJECT",
    "PAYMENT_VIEW",
]

_VIEW_PERMISSIONS = ["INVOICE_VIEW"]

logger = logging.getLogger(__name__)

QUEUE_APPROVAL = "approval"


def _require_can_view(db, http_request: Request, invoice_id: int) -> None:
    """An Approver-only user may read only invoices they are / were an approver on
    (approval_access_service.py); everyone else keeps their existing access."""
    if not ApprovalAccessService(db).can_view_invoice(http_request.state.user, invoice_id):
        raise HTTPException(status_code=403, detail=f"Invoice {invoice_id} is not assigned to you for approval")

@router.get(
    "/invoice/{invoice_id}",
    response_model=InvoiceDetailsResponse,
    dependencies=[Depends(permission_based_access(_VIEW_PERMISSIONS))],
)
def get_invoice_details_by_id(
    invoice_id: int,
    http_request: Request,
):
    db = http_request.state.db

    try:
        _require_can_view(db, http_request, invoice_id)
        service = InvoiceDetailsService(db)

        invoice = service.get_invoice_details_by_id(invoice_id)

        if invoice is None:
            raise HTTPException(
                status_code=404,
                detail=f"Invoice {invoice_id} not found",
            )

        return invoice

    except HTTPException:
        raise

    except Exception:
        logger.exception(
            "Failed to fetch invoice details: invoice_id=%s",
            invoice_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve invoice details",
        )
@router.get(
    "/invoice",
    response_model = list[InvoiceDetailsResponse],
    dependencies=[Depends(permission_based_access(_VIEW_PERMISSIONS))],
)
def get_all_invoice_details(
    http_request: Request,
    queue: Optional[str] = Query(
        None,
        description="'approval' = only invoices whose current approval step is assigned to the "
                    "authenticated user and still awaits their decision (the Approval Queue)",
    ),
):
    """All invoices the caller may see. queue=approval returns the caller's own Approval Queue -
    derived from the JWT user, never from a client-supplied approver id. An Approver-only user
    sees only invoices they are / were an approver on, with or without queue."""
    db = http_request.state.db
    if queue is not None and queue.strip().lower() != QUEUE_APPROVAL:
        raise HTTPException(status_code=422, detail="queue must be 'approval'")
    try:
        access = ApprovalAccessService(db)
        user = http_request.state.user
        if queue is not None:
            invoice_ids = access.approval_queue_invoice_ids(user)
        else:
            invoice_ids = access.visible_invoice_ids(user)
        service = InvoiceDetailsService(db)
        invoices = service.get_all_invoice_details(invoice_ids)
        return invoices
    except Exception as e:
        logger.exception("Failed to fetch all invoice details: %s", str(e))
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve all invoice details",
        )
@router.get(
    "/invoice/{invoice_id}/history",
    response_model=List[InvoiceHistoryEventDTO],
    dependencies=[Depends(permission_based_access(_HISTORY_VIEW_PERMISSIONS))],
)
def get_invoice_history(invoice_id: int, http_request: Request):
    db = http_request.state.db
    try:
        _require_can_view(db, http_request, invoice_id)
        return InvoiceDetailsService(db).get_invoice_history(invoice_id)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception:
        logger.exception("Failed to fetch invoice history: invoice_id=%s", invoice_id)
        raise HTTPException(status_code=500, detail="Failed to retrieve invoice history")


@router.get(
    "/invoice/view/{inbound_document_id}",
    dependencies=[Depends(permission_based_access(_VIEW_PERMISSIONS))],
)
def view_invoice_from_s3(inbound_document_id: int, http_request: Request):
    db = http_request.state.db
    try:
        dao = InvoiceDetailsDAO(db)
        if is_approver_scoped(http_request.state.user):
            invoice_id = dao.invoice_id_by_inbound_document_id(inbound_document_id)
            if invoice_id is None or not ApprovalAccessService(db).can_view_invoice(http_request.state.user, invoice_id):
                raise HTTPException(status_code=403, detail="This document is not assigned to you for approval")
        file_path = dao.file_name_by_inbound_document_id(inbound_document_id)
        if file_path is None:
            raise HTTPException(
                status_code=404,
                detail=f"Invoice {inbound_document_id} not found",
            )
        return view_from_s3(file_path)
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.exception("Failed to view invoice from S3: %s", str(e))
        raise HTTPException(
            status_code=500,
            detail="Failed to view invoice from S3",
        )