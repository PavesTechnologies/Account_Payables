# Backend/API_Layer/routes/gst_itc_route.py
"""GST input tax credit register (mounted at /apm/gst/itc).

View: GST_ITC_VIEW / GST_ITC_MANAGE / PAYMENT_VIEW / PAYMENT_PROCESS / AP_AUTOMATION_MANAGE.
Manage (eligibility, IRN, approval for GSTR-3B, filings, reverse, re-claim, sync): GST_ITC_MANAGE or AP_AUTOMATION_MANAGE.

  GET  ""                               register for a month (+ period readiness)
  POST /sync                            rebuild ITC rows (GSTR-2B re-matched once at the end)
  GET  /workflow?return_period=YYYY-MM  the period's whole flow: import, matching, eligibility, approval, register,
                                        GSTR-3B (Table 4) and the next step - read only
  GET  /{invoice_id}                    one invoice's credit: suggestion vs decision, approval, allocations
  GET  /{invoice_id}/history            eligibility / approval / claim / reversal decisions (audit trail)
  PUT  /{invoice_id}/eligibility        Finance eligibility decision (optionally partial, per component)
  PUT  /{invoice_id}/irn                record the e-invoice IRN
  POST /{invoice_id}/approval           APPROVE / REJECT / UNDER_REVIEW / RESET for a GSTR-3B period (internal)
  GET  /gstr3b/filings                  GSTR-3B filing history
  POST /gstr3b/filings                  record a filed GSTR-3B (ARN, date) + invoice / component allocations
  GET  /gstr3b/filings/{filing_id}      one filing with its allocations
  POST /gstr3b/filings/{filing_id}/verify   Finance verifies (the recorder may) -> the credit counts as claimed
  POST /claim                           kept: records the period's filing (now needs ARN + filing date)
  POST /reverse | /reclaim              reversal / re-claim allocations (optionally partial)

Nothing here files a return on the GST portal - filings are recorded after they were filed there.
"""
import datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from Backend.API_Layer.middleware.permission_base_access import permission_based_access
from Backend.Business_Layer.services.gst_itc_service import MANAGE_PERMISSIONS, VIEW_PERMISSIONS, GstItcService

router = APIRouter()
Money = Optional[float]


class Components(BaseModel):
    igst: Optional[float] = Field(None, ge=0)
    cgst: Optional[float] = Field(None, ge=0)
    sgst: Optional[float] = Field(None, ge=0)
    cess: Optional[float] = Field(None, ge=0)

    def as_dict(self) -> Dict[str, object]:
        from decimal import Decimal
        return {k: (None if v is None else Decimal(str(v))) for k, v in self.model_dump().items()}


class EligibilityBody(BaseModel):
    eligibility: str = Field(..., description="ELIGIBLE, INELIGIBLE, BLOCKED, PENDING_REVIEW or REQUIRES_CLARIFICATION")
    reason: str = Field(..., min_length=5, max_length=1000)
    eligible_amounts: Optional[Components] = Field(None, description="Partial eligibility: eligible amount per component")
    comments: Optional[str] = Field(None, max_length=1000)


class IrnBody(BaseModel):
    irn: str = Field(..., min_length=64, max_length=64)
    ack_no: Optional[str] = Field(None, max_length=30)


class ApprovalBody(BaseModel):
    decision: str = Field(..., description="APPROVE, REJECT, UNDER_REVIEW or RESET")
    period: Optional[datetime.date] = Field(None, description="GSTR-3B period (any day of the month) - for APPROVE")
    amounts: Optional[Components] = Field(None, description="Approved amount per component (default: all eligible, unclaimed)")
    comments: Optional[str] = Field(None, max_length=1000)


class AllocationItem(Components):
    invoice_id: int


class FilingBody(BaseModel):
    period: datetime.date = Field(..., description="GSTR-3B return period (any day of the month)")
    filing_date: datetime.date
    arn: str = Field(..., min_length=10, max_length=20)
    evidence_reference: Optional[str] = Field(None, max_length=500)
    remarks: Optional[str] = Field(None, max_length=1000)
    allocations: Optional[List[AllocationItem]] = Field(None, description="ITC actually taken per invoice (default: approved)")
    nil_return: bool = False


class PeriodBody(BaseModel):
    period: datetime.date
    # The filed return - required by /claim since credit is only recorded against a filed GSTR-3B
    arn: Optional[str] = Field(None, max_length=20)
    filing_date: Optional[datetime.date] = None
    evidence_reference: Optional[str] = Field(None, max_length=500)
    remarks: Optional[str] = Field(None, max_length=1000)


class InvoiceAmounts(Components):
    invoice_id: int


class InvoicesPeriodBody(BaseModel):
    period: datetime.date
    invoice_ids: List[int] = Field(..., min_length=1)
    amounts: Optional[List[InvoiceAmounts]] = Field(None, description="Partial amounts per invoice (default: all)")
    reason: Optional[str] = Field(None, max_length=500)

    def amounts_by_invoice(self):
        return {a.invoice_id: a.as_dict() for a in self.amounts or []}


def _user_id(request: Request) -> str:
    user = getattr(request.state, "user", None) or {}
    user_id = user.get("user_id") or user.get("sub")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Token payload missing user identifier")
    return str(user_id)


def _call(fn, *args, request: Optional[Request] = None):
    try:
        return JSONResponse(jsonable_encoder(fn(*args)))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        if request is not None:
            request.state.db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _row(g) -> dict:
    return {"invoice_id": g.invoice_id, "itc_eligibility": g.itc_eligibility, "itc_status": g.itc_status, "irn_status": g.irn_status}


def _svc(request: Request) -> GstItcService:
    return GstItcService(request.state.db)


@router.get("", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def register(request: Request, month: Optional[datetime.date] = Query(None, description="Any day of the month to list")):
    """The month's purchase invoices with their GST split and ITC status, what needs attention
    (IRN missing, eligibility review, 180-day risk) and the last six returns' claimed credit."""
    return _call(_svc(request).register, month)


@router.post("/sync", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def sync(request: Request):
    """Builds / refreshes the ITC row of every invoice (e.g. right after the migration)."""
    return {"synced": _svc(request).sync_all()}


@router.get("/workflow", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def workflow(request: Request, return_period: str = Query(..., description="Return period, e.g. 2026-11")):
    """The whole flow of one return period in one read: GSTR-2B import -> AP invoice matching -> ITC eligibility ->
    approval -> ITC register -> GSTR-3B claim (incl. Table 4), and the next step. Read only; OFFICIAL GSTR-2B only."""
    from Backend.Business_Layer.services.gst_itc_workflow_service import GstItcWorkflowService
    from Backend.Business_Layer.services.gstr2b_service import Gstr2bNotReady, parse_period
    try:
        period = parse_period(return_period)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if period is None:
        raise HTTPException(status_code=422, detail="return_period is required (e.g. 2026-11)")
    try:
        return _call(GstItcWorkflowService(request.state.db).summary, period)
    except Gstr2bNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# --------------------------------------------------------------------------- GSTR-3B filings
@router.get("/gstr3b/filings", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def filings(request: Request, financial_year: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
            page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    return _call(_svc(request).filings, financial_year, page, page_size)


@router.post("/gstr3b/filings", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def record_filing(body: FilingBody, request: Request):
    """Records a GSTR-3B already filed on the GST portal and the ITC each invoice took in it. The credit counts
    as claimed only after the filing is verified (a separate call; the recorder may verify)."""
    allocations = None if body.allocations is None else [{"invoice_id": a.invoice_id, **a.as_dict()} for a in body.allocations]
    return _call(lambda: _svc(request).record_filing(body.period, body.filing_date, body.arn, _user_id(request),
                                                     body.evidence_reference, body.remarks, allocations, body.nil_return),
                 request=request)


@router.get("/gstr3b/filings/{filing_id}", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def filing_detail(filing_id: int, request: Request):
    return _call(_svc(request).filing_detail, filing_id)


@router.post("/gstr3b/filings/{filing_id}/verify", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def verify_filing(filing_id: int, request: Request):
    return _call(lambda: _svc(request).verify_filing(filing_id, _user_id(request)), request=request)


# --------------------------------------------------------------------------- claim / reverse / re-claim (kept)
@router.post("/claim", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def claim(body: PeriodBody, request: Request):
    """Records the period's filed GSTR-3B with its approved credit (ARN + filing date required); verified separately."""
    return _call(lambda: _svc(request).claim(body.period, _user_id(request), body.arn, body.filing_date,
                                             body.evidence_reference, body.remarks), request=request)


@router.post("/reverse", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def reverse(body: InvoicesPeriodBody, request: Request):
    return _call(lambda: {"reversed": _svc(request).reverse(body.invoice_ids, body.period, _user_id(request),
                                                            body.amounts_by_invoice(), body.reason)}, request=request)


@router.post("/reclaim", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def reclaim(body: InvoicesPeriodBody, request: Request):
    return _call(lambda: {"reclaimed": _svc(request).reclaim(body.invoice_ids, body.period, _user_id(request),
                                                             body.amounts_by_invoice())}, request=request)


# --------------------------------------------------------------------------- per invoice
@router.get("/{invoice_id}", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def itc_detail(invoice_id: int, request: Request):
    return _call(_svc(request).itc_detail, invoice_id)


@router.get("/{invoice_id}/history", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def history(invoice_id: int, request: Request):
    return _call(_svc(request).history, invoice_id)


@router.put("/{invoice_id}/eligibility", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def set_eligibility(invoice_id: int, body: EligibilityBody, request: Request):
    amounts = body.eligible_amounts.as_dict() if body.eligible_amounts else None
    return _call(lambda: _row(_svc(request).set_eligibility(invoice_id, body.eligibility, body.reason, _user_id(request),
                                                            amounts, body.comments)), request=request)


@router.put("/{invoice_id}/irn", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def set_irn(invoice_id: int, body: IrnBody, request: Request):
    return _call(lambda: _row(_svc(request).set_irn(invoice_id, body.irn, body.ack_no, _user_id(request))), request=request)


@router.post("/{invoice_id}/approval", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def approval(invoice_id: int, body: ApprovalBody, request: Request):
    """Internal approval of eligible, reconciled, Finance-reviewed credit for a GSTR-3B period. Never marks
    the credit as claimed - that needs a recorded and verified filing."""
    amounts = body.amounts.as_dict() if body.amounts else None
    return _call(lambda: _svc(request).decide_approval(invoice_id, body.decision, _user_id(request), body.period,
                                                       amounts, body.comments), request=request)
