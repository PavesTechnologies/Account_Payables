# Backend/API_Layer/routes/gstr2b_route.py
"""GSTR-2B reconciliation (mounted at /apm/gst/gstr2b).

View: the GST ITC view permissions (GST_ITC_VIEW / GST_ITC_MANAGE / PAYMENT_VIEW / PAYMENT_PROCESS /
AP_AUTOMATION_MANAGE). Import, re-match and review: GST_ITC_MANAGE or AP_AUTOMATION_MANAGE.

  GET    ""                          legacy page model (all current official imports; kept unchanged)
  GET    /template                   CSV template
  GET    /template/demo              AP demo Excel template (.xlsx, sheet B2B)
  GET    /periods                    purchase-invoice periods (by financial year) and their GSTR-2B imports
  POST   /import/preview             validate an upload and show what would be imported - nothing is written
  POST   /import                     upload the GSTR-2B Excel / JSON (or CSV) for a return period
  POST   /rematch                    re-run automatic matching (all, or one return period)
  GET    /imports                    import history (incl. failed attempts)
  GET    /records                    the period's imported GSTR-2B documents as filed
  GET    /matches/export             the period's reconciliation as Excel / CSV
  PUT    /matches/{match_id}/mapping Finance maps a document to an AP invoice (or clears the mapping)
  GET    /matches/summary            one period's reconciliation figures
  GET    /matches                    one period's documents + books invoices missing in GSTR-2B (paged)
  GET    /matches/{match_id}         one record, field-level comparison, review history
  PATCH  /matches/{match_id}/review  Finance decision: ACCEPTED / ON_HOLD / CLEARED, with remarks

import_mode: OFFICIAL (default - the GST portal Excel / JSON, or the CSV template) or DEMO (the AP demo Excel
template, demonstrations and tests only). Every read endpoint returns the OFFICIAL data unless import_mode=DEMO is
asked for; demo data is always labelled (is_demo) and never feeds the ITC claim gate.

Reconciliation never claims input credit - claiming stays POST /apm/gst/itc/claim (GSTR-3B).
"""
import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from Backend.API_Layer.middleware.permission_base_access import permission_based_access
from Backend.Business_Layer.services.gst_itc_service import MANAGE_PERMISSIONS, VIEW_PERMISSIONS
from Backend.Business_Layer.services.gstr2b_service import (
    CSV_COLUMNS,
    Gstr2bDuplicateImport,
    Gstr2bNotReady,
    Gstr2bReplaceRequired,
    Gstr2bService,
    demo_template_xlsx,
    normalize_mode,
    parse_period,
)

router = APIRouter()
MAX_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = (".json", ".csv", ".xlsx")
MODE_HELP = "OFFICIAL (GST portal Excel / JSON, or the CSV template) or DEMO (AP demo Excel template)"
UPLOAD_MODE_HELP = MODE_HELP + ", or AUTO (identified from the workbook's sheets and headers, never the file name)"


class MappingBody(BaseModel):
    invoice_id: Optional[int] = Field(None, description="AP invoice to map to; null clears a manual mapping")
    comments: str = Field(..., min_length=5, max_length=1000)


class ReviewBody(BaseModel):
    decision: str = Field(..., description="ACCEPTED, ON_HOLD or CLEARED")
    remarks: str = Field(..., min_length=5, max_length=1000)


def _user_id(request: Request) -> str:
    user = getattr(request.state, "user", None) or {}
    user_id = user.get("user_id") or user.get("sub")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Token payload missing user identifier")
    return str(user_id)


def _period(value, required: bool = True) -> Optional[datetime.date]:
    try:
        period = parse_period(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if period is None and required:
        raise HTTPException(status_code=422, detail="return_period is required (e.g. 2026-09)")
    return period


def _mode(value, allow_all: bool = False, allow_auto: bool = False) -> str:
    try:
        return normalize_mode(value, allow_all=allow_all, allow_auto=allow_auto)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _call(request: Request, fn, *args, **kwargs):
    try:
        return JSONResponse(jsonable_encoder(fn(*args, **kwargs)))
    except (Gstr2bDuplicateImport, Gstr2bReplaceRequired) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Gstr2bNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        request.state.db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


async def _upload(file: UploadFile) -> tuple:
    name = (file.filename or "gstr2b.json").strip()
    if not name.lower().endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(status_code=415, detail="Upload the GSTR-2B as .xlsx or .json (from the GST portal) or .csv, "
                                                    "or the AP demo template as .xlsx")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=422, detail="The file is empty")
    if len(content) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 10 MB")
    return name, content


@router.get("", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def reconciliation(request: Request, period: Optional[datetime.date] = Query(None, description="Any day of the return month")):
    """The imported periods and, for the chosen one, every filed document with its match plus the
    invoices in the books the suppliers have not filed (missing in 2B)."""
    return JSONResponse(jsonable_encoder(Gstr2bService(request.state.db).reconciliation(period)))


@router.get("/template", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def template():
    """CSV layout for suppliers' documents when the portal JSON is not available."""
    return Response(",".join(CSV_COLUMNS) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="gstr2b_template.csv"'})


@router.get("/template/demo", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def demo_template():
    """The AP demo Excel template (sheet B2B) - imported with import_mode=DEMO only."""
    return Response(demo_template_xlsx(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="gstr2b_demo_template.xlsx"'})


@router.post("/import/preview", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
async def preview_import(
    request: Request,
    file: UploadFile = File(...),
    return_period: Optional[str] = Form(None, description="Return period, e.g. 2026-09"),
    import_mode: str = Form("OFFICIAL", description=UPLOAD_MODE_HELP),
):
    """Validates the upload exactly as POST /import would and returns the records it would import, the rejected
    ones with field-level errors, and whatever would block the import (can_import). Nothing is written. With
    import_mode=AUTO the response's import_mode is the detected one (mode_detected=true)."""
    name, content = await _upload(file)
    mode = _mode(import_mode, allow_auto=True)
    return _call(request, Gstr2bService(request.state.db).preview_file, name, content,
                 _period(return_period, required=False), mode)


@router.post("/import", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
async def import_file(
    request: Request,
    file: UploadFile = File(...),
    return_period: Optional[str] = Form(None, description="Return period, e.g. 2026-09 (the JSON carries it too)"),
    period: Optional[str] = Form(None, description="Deprecated alias of return_period (any day of the month)"),
    replace: bool = Form(False, description="Supersede the period's current import of the same mode (kept as history)"),
    import_mode: str = Form("OFFICIAL", description=UPLOAD_MODE_HELP),
):
    """Imports a GSTR-2B (portal Excel / JSON, or CSV) - or, with import_mode=DEMO, the AP demo Excel template - and
    reconciles it against the books. Re-importing a period replaces its current import of the same mode (history
    kept); the identical file is refused (409). A demo import never replaces or mixes with the official one."""
    name, content = await _upload(file)
    mode = _mode(import_mode, allow_auto=True)
    chosen = _period(return_period or period, required=False)
    return _call(request, Gstr2bService(request.state.db).import_file, name, content, _user_id(request), chosen, replace,
                 mode)


@router.post("/rematch", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def rematch(request: Request, return_period: Optional[str] = Query(None, description="Only this period, e.g. 2026-11")):
    """Re-runs automatic matching of the current imports against the books (manual mappings are kept). Each import
    is matched on its own - official and demo imports are never mixed."""
    period = _period(return_period, required=False)
    return {"changed": Gstr2bService(request.state.db).rematch(user_id=_user_id(request), period=period)}


@router.get("/periods", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def periods(request: Request, financial_year: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$", description="e.g. 2026-27")):
    return _call(request, Gstr2bService(request.state.db).periods, financial_year)


@router.get("/records", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def records(request: Request, return_period: str = Query(..., description="e.g. 2026-11"),
            page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
            import_mode: str = Query("OFFICIAL", description=MODE_HELP)):
    return _call(request, Gstr2bService(request.state.db).records, _period(return_period), page, page_size,
                 _mode(import_mode))


@router.get("/imports", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def imports(request: Request, return_period: Optional[str] = Query(None, description="e.g. 2026-09"),
            financial_year: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$", description="e.g. 2026-27"),
            import_mode: str = Query("OFFICIAL", description=MODE_HELP + ", or ALL")):
    """Import history: file, period, financial year, who / when, records imported / skipped / failed, status, mode."""
    return _call(request, Gstr2bService(request.state.db).import_history, _period(return_period, required=False),
                 financial_year, _mode(import_mode, allow_all=True))


@router.get("/matches/summary", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def matches_summary(request: Request, return_period: str = Query(..., description="e.g. 2026-09"),
                    import_mode: str = Query("OFFICIAL", description=MODE_HELP)):
    return _call(request, Gstr2bService(request.state.db).summary, _period(return_period), _mode(import_mode))


@router.get("/matches", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def matches(
    request: Request,
    return_period: str = Query(..., description="e.g. 2026-09"),
    status: Optional[str] = Query(None, description="MATCHED, MISMATCHED, MISSING_IN_GSTR2B, MISSING_IN_BOOKS, "
                                                    "POTENTIAL_DUPLICATE, AMENDED, CREDIT_NOTE_MISMATCH, REVIEW_REQUIRED "
                                                    "(comma-separated)"),
    search: Optional[str] = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    import_mode: str = Query("OFFICIAL", description=MODE_HELP),
    match_group: Optional[str] = Query(None, description="MATCHED, PARTIALLY_MATCHED, UNMATCHED or REVIEW_REQUIRED"),
):
    return _call(request, Gstr2bService(request.state.db).matches, _period(return_period), status, search, page, page_size,
                 _mode(import_mode), match_group)


@router.get("/matches/export", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def matches_export(request: Request, return_period: str = Query(..., description="e.g. 2026-11"),
                   status: Optional[str] = Query(None), search: Optional[str] = Query(None, max_length=100),
                   format: str = Query("xlsx", pattern="^(xlsx|csv)$"),
                   import_mode: str = Query("OFFICIAL", description=MODE_HELP)):
    mode = _mode(import_mode)
    try:
        content, media_type, name = Gstr2bService(request.state.db).export(_period(return_period), status, search, format,
                                                                           mode)
    except Gstr2bNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.put("/matches/{match_id}/mapping", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def map_match(match_id: int, body: MappingBody, request: Request):
    """Manual mapping (e.g. to resolve a DUPLICATE or a supplier's mistyped number): same supplier GSTIN only, one
    document per invoice; the record is then compared field by field again. Kept on re-match and re-import."""
    return _call(request, Gstr2bService(request.state.db).map_entry, match_id, body.invoice_id, body.comments, _user_id(request))


@router.get("/matches/{match_id}", dependencies=[Depends(permission_based_access(VIEW_PERMISSIONS))])
def match_detail(match_id: int, request: Request):
    return _call(request, Gstr2bService(request.state.db).detail, match_id)


@router.patch("/matches/{match_id}/review", dependencies=[Depends(permission_based_access(MANAGE_PERMISSIONS))])
def review(match_id: int, body: ReviewBody, request: Request):
    """Finance's decision on a record. ACCEPTED reconciles a verified difference but never lets credit exceed
    what the supplier reported, nor overrides 'ITC not available' or the ITC eligibility (s.17(5)) rules."""
    return _call(request, Gstr2bService(request.state.db).review, match_id, body.decision, body.remarks, _user_id(request))
