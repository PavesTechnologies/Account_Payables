# Backend/API_Layer/routes/dashboard_route.py
"""AP Dashboard (mounted at /apm/dashboard). Any authenticated user may call
it (JWTMiddleware already rejects unauthenticated requests); WHAT comes back
is decided server-side from the caller's own JWT permissions/roles by
DashboardService - a user with no AP permissions gets empty sections, never
someone else's data. No user id is accepted from the client."""
import logging
from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from Backend.API_Layer.middleware.permission_base_access import has_permissions
from Backend.Business_Layer.services.ap_reporting_service import FINANCE_PERMISSIONS, APReportingService
from Backend.Business_Layer.services.action_center_service import ActionCenterService
from Backend.Business_Layer.services.role_dashboard_service import RoleDashboardService

from Backend.API_Layer.interface.dashboard_interface import DashboardActivityPageDTO, DashboardSummaryDTO
from Backend.API_Layer.interface.finance_overview_interface import FinanceOverviewApDTO, FinanceOverviewOptionsDTO
from Backend.Business_Layer.services.dashboard_service import ACTIVITY_PAGE_SIZE, DashboardService
from Backend.Business_Layer.services.finance_overview_service import (
    DEFAULT_TREND_MONTHS,
    FINANCE_OVERVIEW_PERMISSIONS,
    FinanceOverviewService,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/summary", response_model=DashboardSummaryDTO)
def get_dashboard_summary(
    http_request: Request,
    from_date: Optional[date] = Query(None, description="Start of the period for trends / period amounts / recent activity (default: last 30 days)"),
    to_date: Optional[date] = Query(None, description="End of the period (default: today)"),
):
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    db = http_request.state.db
    try:
        return DashboardService(db).get_summary(user, from_date, to_date)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to build the dashboard")


@router.get("/activity", response_model=DashboardActivityPageDTO)
def get_dashboard_activity(
    http_request: Request,
    search: Optional[str] = Query(None, max_length=100, description="Matches invoice number, PR number, vendor name or activity type"),
    entity_type: Optional[str] = Query(None, description="invoice / purchase_requisition / vendor"),
    from_date: Optional[date] = Query(None, description="Start of the period (default: last 30 days)"),
    to_date: Optional[date] = Query(None, description="End of the period (default: today)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(ACTIVITY_PAGE_SIZE, ge=1, le=100),
):
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    db = http_request.state.db
    try:
        return DashboardService(db).get_activity(user, search, entity_type, from_date, to_date, page, page_size)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to load activity")


@router.get("/finance")
def get_finance_dashboard(http_request: Request):
    """Finance Executive operational dashboard: what needs paying, what is overdue, what is
    coming up, and payment-term / TDS / receipt follow-ups. PAYMENT_VIEW or PAYMENT_PROCESS
    required; the TDS block is included only for users holding a TDS permission."""
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not has_permissions(user, FINANCE_PERMISSIONS):
        raise HTTPException(status_code=403, detail="You do not have permission to access this resource")
    try:
        return JSONResponse(jsonable_encoder(APReportingService(http_request.state.db).finance_dashboard(user)))
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to build the finance dashboard")


@router.get("/finance-overview/ap", response_model=FinanceOverviewApDTO)
def get_finance_overview_ap(
    http_request: Request,
    from_date: date = Query(..., description="Start of the selected period (inclusive)"),
    to_date: date = Query(..., description="End of the selected period (inclusive). Balances are a snapshot AS AT this date."),
    prev_from_date: Optional[date] = Query(None, description="Comparison period start; omit to skip the period-on-period deltas"),
    prev_to_date: Optional[date] = Query(None, description="Comparison period end; must be given with prev_from_date"),
    vendor_id: Optional[int] = Query(None, description="Single vendor; omit for all vendors"),
    department_id: Optional[int] = Query(None, description="Single department; omit for all departments"),
    trend_min_months: int = Query(DEFAULT_TREND_MONTHS, ge=1, le=36, description="Least months of monthly series, extended back from to_date"),
):
    """The AP half of the cross-module Financial Overview page (/finance/dashboard):
    billed / paid for the period, payables and ageing as at its end, per-vendor and
    per-category breakdowns, and the live approval / overdue / upcoming queues.

    Same permission as /dashboard/finance (PAYMENT_VIEW or PAYMENT_PROCESS) - this is
    company-wide payables, not one user's work list."""
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not has_permissions(user, FINANCE_OVERVIEW_PERMISSIONS):
        raise HTTPException(status_code=403, detail="You do not have permission to access this resource")
    try:
        return FinanceOverviewService(http_request.state.db).ap_overview(
            from_date=from_date,
            to_date=to_date,
            prev_from_date=prev_from_date,
            prev_to_date=prev_to_date,
            vendor_id=vendor_id,
            department_id=department_id,
            trend_min_months=trend_min_months,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception:
        logger.exception("Failed to build the AP financial overview")
        raise HTTPException(status_code=500, detail="Failed to build the financial overview")


@router.get("/finance-overview/options", response_model=FinanceOverviewOptionsDTO)
def get_finance_overview_options(http_request: Request):
    """Choices for the Financial Overview's vendor and department filters: only
    vendors and departments that actually appear on an AP invoice."""
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not has_permissions(user, FINANCE_OVERVIEW_PERMISSIONS):
        raise HTTPException(status_code=403, detail="You do not have permission to access this resource")
    try:
        return FinanceOverviewService(http_request.state.db).options()
    except Exception:
        logger.exception("Failed to load the financial overview filter options")
        raise HTTPException(status_code=500, detail="Failed to load the filter options")


@router.get("/views")
def get_dashboard_views(http_request: Request):
    """The role dashboards this user may open (Management / Finance / Approvals / My work), in
    display order - decided from the JWT permissions, so the frontend never guesses."""
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return RoleDashboardService.views_for(user)


@router.get("/actions")
def get_action_center(http_request: Request):
    """Action Center: one prioritised to-do list across every AP area this user works in, each item
    linking to the filtered list where the work is done, plus "all clear" areas and quick actions.
    Built from the same role dashboards, so it always agrees with them."""
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        return JSONResponse(jsonable_encoder(ActionCenterService(http_request.state.db).build(user)))
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to build the action center")


@router.get("/view/{view_key}")
def get_role_dashboard(view_key: str, http_request: Request):
    """One role dashboard. Each view checks its own permissions server-side (403 otherwise)."""
    user = getattr(http_request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        return JSONResponse(jsonable_encoder(RoleDashboardService(http_request.state.db).build(view_key, user)))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to build the dashboard")
