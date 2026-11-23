# Backend/Business_Layer/services/gstr2b_service.py
"""GSTR-2B reconciliation - claim input credit only on what each supplier actually filed.

  import_file      a GSTR-2B for one return period: the JSON downloaded from the GST portal or a CSV
                   with the template columns. Every document is validated (GSTIN, number, date, amounts);
                   bad records are reported, never turned into zeros. The whole import is one transaction;
                   a failure rolls it back and is recorded as a FAILED import. Re-importing a period
                   replaces the current import (history kept); re-importing the very same file is refused.
  reconcile        each document against the books - supplier GSTIN + normalised document number, never
                   amounts alone - then field by field (taxable value, IGST, CGST, SGST, cess within
                   GSTR2B_TOLERANCE, default Rs 1; document date exact). See reconcile_document().
  rematch          a supplier's entries are re-checked when an invoice is booked / its GST changes (suppliers
                   often file before the invoice reaches AP), and a period on demand (POST /rematch). An import
                   reconciles only its own documents. Matching reads only the AP invoices / credit notes whose
                   normalised number can match the documents (norm_doc_sql), never the whole ledger.
  match_group      MATCHED / PARTIALLY_MATCHED / UNMATCHED / REVIEW_REQUIRED - the four outcomes Finance acts on
                   (MATCH_GROUP); the stored match_status keeps the detail.
  review           Finance ACCEPTs a mismatch, puts an entry ON_HOLD, or CLEARs its review - append-only
                   history; acceptance can never make credit claimable beyond what the supplier reported
  status_by_invoice  invoice -> MATCHED / MISMATCH / ITC_UNAVAILABLE for the ITC register: once a period's
                   GSTR-2B is imported only MATCHED invoices are claimable (s.16(2)(aa)). Reconciliation
                   never claims credit - that stays GstItcService.claim (GSTR-3B), with its eligibility rules.

Import modes (import_mode): OFFICIAL - the GST portal Excel / JSON (or the CSV template) - is the production
reconciliation. DEMO - the AP demo Excel template (sheet B2B, columns gstr2b_excel.DEMO_COLUMNS) - is for controlled
demonstrations and tests: the batch and every record are flagged is_demo, each mode has its own current import per
period (a demo import never supersedes an official one), and the ITC claim gate (status_by_invoice / gstr2b_state),
missing-in-2B and every default read model use OFFICIAL imports only. Demo data is read only when asked for
(import_mode=DEMO) and is always labelled. A workbook in the other mode's layout is refused with a message naming
the mode to use. preview_file validates an upload without writing anything.

Portal JSON layout read here (GSTN GSTR-2B): data.rtnprd 'MMYYYY', data.gstin, data.gendt 'DD-MM-YYYY',
data.docdata.{b2b, b2ba, cdnr, cdnra}[] = {ctin, trdnm, supfildt, inv[] / nt[]}; a document carries
inum / ntnum, dt, typ (C/D for notes), pos, rev, itcavl (Y/N), rsn, txval, igst, cgst, sgst, cess (amounts
are on the document; an 'items' list, if present, is summed). Amendments add oinum/oidt or ontnum/ontdt.
Other sections (isd, impg, impgsez, ...) are reported as not reconciled.
"""
from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import logging
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, or_, select, update

from Backend.Data_Access_Layer.models.audit import AuditLog
from Backend.Data_Access_Layer.models.gstr2b import (
    AMENDED,
    CREDIT_NOTE_MISMATCH,
    IMPORT_COMPLETED,
    IMPORT_FAILED,
    IMPORT_WITH_ERRORS,
    IMPORT_MODES,
    MAPPING_AUTO,
    MAPPING_MANUAL,
    MATCHED,
    MODE_DEMO,
    MODE_OFFICIAL,
    PARTIALLY_MATCHED,
    MISMATCH,
    NOT_IN_BOOKS,
    POTENTIAL_DUPLICATE,
    REVIEW_ACCEPTED,
    REVIEW_CLEARED,
    REVIEW_ON_HOLD,
    REVIEW_REQUIRED,
    Gstr2bEntry,
    Gstr2bImport,
    Gstr2bReview,
)
from Backend.Data_Access_Layer.models.invoice import Invoice
from Backend.Data_Access_Layer.models.invoice_gst import InvoiceGst
from Backend.Business_Layer.services.gst_itc_service import financial_year_of, itc_review_state

logger = logging.getLogger(__name__)

CENTS = Decimal("0.01")
ZERO = Decimal("0.00")
TOLERANCE_KEY = "GSTR2B_TOLERANCE"
CSV_COLUMNS = ["Supplier GSTIN", "Supplier Name", "Document Type", "Document Number", "Document Date",
               "Taxable Value", "IGST", "CGST", "SGST", "Cess", "ITC Available", "Reason"]
TAX_HEADS = ("igst", "cgst", "sgst", "cess")
AMOUNT_FIELDS = ("taxable_value",) + TAX_HEADS
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]Z[0-9A-Z]$")
SUPPORTED_SECTIONS = ("b2b", "b2ba", "cdnr", "cdnra")

# Reconciled = the supplier's filing agrees with the books (MATCHED / AMENDED), or Finance accepted it.
RECONCILED_STATUSES = (MATCHED, AMENDED)
# API vocabulary (stored codes MISMATCH / NOT_IN_BOOKS predate it and stay for compatibility).
API_STATUS = {MATCHED: "MATCHED", PARTIALLY_MATCHED: "PARTIALLY_MATCHED", MISMATCH: "MISMATCHED",
              NOT_IN_BOOKS: "MISSING_IN_AP", POTENTIAL_DUPLICATE: "DUPLICATE", AMENDED: "AMENDED",
              CREDIT_NOTE_MISMATCH: "CREDIT_NOTE_MISMATCH", REVIEW_REQUIRED: "REQUIRES_REVIEW"}
# Names used by the earlier API revision are still accepted as filters.
STATUS_ALIASES = {"MISSING_IN_BOOKS": "MISSING_IN_AP", "POTENTIAL_DUPLICATE": "DUPLICATE", "REVIEW_REQUIRED": "REQUIRES_REVIEW"}
MISSING_IN_GSTR2B = "MISSING_IN_GSTR2B"
API_STATUSES = tuple(API_STATUS.values()) + (MISSING_IN_GSTR2B,)
STORED_STATUS = {v: k for k, v in API_STATUS.items()}
# The four outcomes Finance works with (match_group). The stored status keeps the detail; the group only says what
# to do next: nothing (MATCHED), check the differences (PARTIALLY_MATCHED), book the document (UNMATCHED) or
# resolve an ambiguity by hand (REVIEW_REQUIRED). An amendment that agrees with the books is MATCHED.
GROUP_MATCHED, GROUP_PARTIAL, GROUP_UNMATCHED, GROUP_REVIEW = "MATCHED", "PARTIALLY_MATCHED", "UNMATCHED", "REVIEW_REQUIRED"
MATCH_GROUPS = (GROUP_MATCHED, GROUP_PARTIAL, GROUP_UNMATCHED, GROUP_REVIEW)
MATCH_GROUP = {MATCHED: GROUP_MATCHED, AMENDED: GROUP_MATCHED, PARTIALLY_MATCHED: GROUP_PARTIAL, MISMATCH: GROUP_PARTIAL,
               CREDIT_NOTE_MISMATCH: GROUP_PARTIAL, NOT_IN_BOOKS: GROUP_UNMATCHED, POTENTIAL_DUPLICATE: GROUP_REVIEW,
               REVIEW_REQUIRED: GROUP_REVIEW}
# Serialises imports of one return period and mode (pg_advisory_xact_lock key space)
IMPORT_LOCK_NAMESPACE = 2_202_602
# GSTR-2B 'rsn' (why ITC is not available) - the raw code is always kept too.
ITC_REASONS = {"P": "Place of supply is in the supplier's state but the recipient is in another state",
               "C": "Return filed after the time limit for availing this credit (s.16(4))"}
DEAD_BOOK_STATUSES = ("REJECTED",)

# Where an import came from (API source_type); a demo batch is never reported as portal data.
SOURCE_TYPES = {(MODE_OFFICIAL, "XLSX"): "GST_PORTAL_EXCEL", (MODE_OFFICIAL, "JSON"): "GST_PORTAL_JSON",
                (MODE_OFFICIAL, "CSV"): "CSV_TEMPLATE", (MODE_DEMO, "XLSX"): "AP_DEMO_EXCEL"}
DEMO_SOURCE_TYPE = "AP_DEMO_EXCEL"  # also stored as each demo record's source_type
DEMO_NOTICE = ("DEMO data from the AP demo Excel template - not a supplier filing and not an official GSTR-2B. It is "
               "kept apart from official reconciliation and never used for ITC eligibility, GSTR-3B approval or claims.")
IMPORT_MODE_ALL = "ALL"
# Uploads only: the mode is identified from the file's structure (gstr2b_excel.detect_layout), never its name
IMPORT_MODE_AUTO = "AUTO"
PREVIEW_LIMIT = 200
# record field -> API field name used in field-level validation errors (the demo template's mapping names)
API_FIELDS = {"taxable_value": "taxable_value", "igst": "igst_amount", "cgst": "cgst_amount", "sgst": "sgst_amount",
              "cess": "cess_amount"}
# AP demo template "Document Type" values
DEMO_DOC_TYPES = {"INV": "INV", "INVOICE": "INV", "TAX INVOICE": "INV", "REGULAR": "INV",
                  "CN": "CN", "CREDIT NOTE": "CN", "CREDIT": "CN", "C": "CN",
                  "DN": "DN", "DEBIT NOTE": "DN", "DEBIT": "DN", "D": "DN"}
DEMO_YES, DEMO_NO = ("Y", "YES", "TRUE", "1"), ("N", "NO", "FALSE", "0")


def normalize_mode(value, allow_all: bool = False, allow_auto: bool = False) -> str:
    """'official' / 'Demo' / None -> OFFICIAL / DEMO (ALL too when allow_all, AUTO when allow_auto); anything else is
    a ValueError."""
    mode = str(value or MODE_OFFICIAL).strip().upper()
    allowed = IMPORT_MODES + ((IMPORT_MODE_ALL,) if allow_all else ()) + ((IMPORT_MODE_AUTO,) if allow_auto else ())
    if mode not in allowed:
        raise ValueError(f"import_mode must be one of {', '.join(allowed)}")
    return mode


def resolve_import_mode(mode: str, source: str, content: bytes) -> Tuple[str, bool]:
    """(OFFICIAL / DEMO, detected). An explicit mode is kept as given. AUTO: an Excel workbook is classified by its
    worksheets and header rows (gstr2b_excel.detect_layout - never the file name; a workbook in neither layout is
    refused, not treated as official); a JSON / CSV upload is always OFFICIAL - the demo template is Excel only."""
    if mode != IMPORT_MODE_AUTO:
        return mode, False
    if source != "XLSX":
        return MODE_OFFICIAL, True
    from Backend.Business_Layer.utils import gstr2b_excel as xl
    return xl.detect_layout(content), True


def _mode_of(is_demo) -> str:
    return MODE_DEMO if is_demo else MODE_OFFICIAL


class Gstr2bDuplicateImport(ValueError):
    """The same file is already the current GSTR-2B import of the period (route: HTTP 409)."""


class Gstr2bReplaceRequired(ValueError):
    """The period already has a different current import; replacing it must be asked for (route: HTTP 409)."""


class Gstr2bNotReady(RuntimeError):
    """The reconciliation migration has not been applied (route: HTTP 503)."""


# ======================================================================
# Parsing (pure)
# ======================================================================
def _money(value) -> Decimal:
    """Lenient - for values the books already hold. Imported values go through _amount()."""
    try:
        return Decimal(str(value if value not in (None, "") else 0).replace(",", "")).quantize(CENTS, ROUND_HALF_UP)
    except InvalidOperation:
        return ZERO


def _amount(value, field: str, errors: List[str]) -> Decimal:
    """An imported amount: absent = 0 (the portal omits heads that do not apply), malformed = an error."""
    if value in (None, ""):
        return ZERO
    try:
        number = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        errors.append(f"{field} is not a number ({value!r})")
        return ZERO
    if not number.is_finite():
        errors.append(f"{field} is not a number ({value!r})")
        return ZERO
    return number.quantize(CENTS, ROUND_HALF_UP)


def norm_doc(number: Optional[str]) -> str:
    """Document numbers compare without punctuation, case or leading zeros ('KTPL/26-27/0550' = 'ktpl2627550')."""
    tokens = re.findall(r"[A-Z]+|[0-9]+", (number or "").upper())
    return "".join(t.lstrip("0") or "0" if t.isdigit() else t for t in tokens)


def norm_doc_sql(column):
    """norm_doc() as SQL - the expression migration_gstr2b_reconciliation.sql uses for doc_key (indexed on
    ap.invoice by migration_gstr2b_match_index.sql). Identical to norm_doc() for ASCII numbers; only used to find a
    document booked under another supplier's GSTIN - matching itself always compares norm_doc() in Python."""
    return func.regexp_replace(func.regexp_replace(func.upper(column), r"(^|[^0-9])0+([0-9])", r"\1\2", "g"),
                               "[^A-Z0-9]", "", "g")


def filed_document_value(source_values) -> Optional[Decimal]:
    """The document's value (invoice / note value) as the supplier filed it: 'val' in the portal JSON, the 'Invoice
    Value' / 'Note Value' column of the portal Excel. None when the file does not carry it (CSV / demo template)."""
    if not isinstance(source_values, dict):
        return None
    raw = source_values.get("val")
    if raw in (None, ""):
        raw = next((v for k, v in source_values.items()
                    if str(k).split("|")[-1].strip() in ("invoice value", "note value")), None)
    if raw in (None, ""):
        return None
    errors: List[str] = []
    value = _amount(raw, "val", errors)
    return None if errors else value


def _field(d, key):
    return d.get(key) if isinstance(d, dict) else getattr(d, key, None)


def document_totals(docs: Iterable) -> Dict[str, Any]:
    """Totals of filed documents (parsed records or stored entries): invoice value, taxable value and each GST head,
    reported separately. Credit notes count negative. An original document whose amendment is in the same set is
    counted once - as amended - so an amendment never double-counts."""
    docs = list(docs)
    amended = {((_field(d, "supplier_gstin") or "").upper(), _field(d, "doc_type"), norm_doc(_field(d, "original_doc_number")))
               for d in docs if _field(d, "is_amendment") and _field(d, "original_doc_number")}
    out = {"documents": 0, "credit_notes": 0, "superseded_by_amendment": 0, "invoice_value": ZERO,
           "documents_without_invoice_value": 0, "taxable_value": ZERO, **{h: ZERO for h in TAX_HEADS}}
    for d in docs:
        key = ((_field(d, "supplier_gstin") or "").upper(), _field(d, "doc_type"),
               _field(d, "doc_key") or norm_doc(_field(d, "doc_number")))
        if not _field(d, "is_amendment") and key in amended:
            out["superseded_by_amendment"] += 1
            continue
        sign = -1 if _field(d, "doc_type") == "CN" else 1
        out["documents"] += 1
        out["credit_notes"] += _field(d, "doc_type") == "CN"
        value = filed_document_value(_field(d, "source_values"))
        if value is None:
            out["documents_without_invoice_value"] += 1
        else:
            out["invoice_value"] += sign * value
        for f in AMOUNT_FIELDS:
            out[f] += sign * _money(_field(d, f))
    out["total_gst"] = sum((out[h] for h in TAX_HEADS), ZERO)
    return out


def match_group_counts(statuses) -> Dict[str, int]:
    """{matched, partially_matched, unmatched, review_required} from stored statuses - a list of statuses, or a
    {status: count} mapping."""
    pairs = statuses.items() if isinstance(statuses, dict) else ((s, 1) for s in statuses)
    counts = {g.lower(): 0 for g in MATCH_GROUPS}
    for status, n in pairs:
        group = MATCH_GROUP.get(status)
        if group:
            counts[group.lower()] += n
    return counts


def _date(value) -> Optional[datetime.date]:
    if not value:
        return None
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y"):
        try:
            return datetime.datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    return None


def _period(value: str) -> Optional[datetime.date]:
    """GSTR-2B return period 'MMYYYY' -> first of the month."""
    value = re.sub(r"\D", "", str(value or ""))
    if len(value) == 6 and 1 <= int(value[:2]) <= 12:
        return datetime.date(int(value[2:]), int(value[:2]), 1)
    return None


GSTR2B_GENERATION_DAY = 14


def gstr2b_available_from(period: datetime.date) -> datetime.date:
    """The GST portal generates a month's GSTR-2B on the 14th of the following month (rule 60(7))."""
    following = (period.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    return following.replace(day=GSTR2B_GENERATION_DAY)


def parse_period(value) -> Optional[datetime.date]:
    """A return period from the API: '2026-09', '2026-09-15', '092026' or a date -> first of the month."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime.date):
        return value.replace(day=1)
    text = str(value).strip()
    match = re.fullmatch(r"(\d{4})-(\d{2})(?:-\d{2})?", text)
    if match and 1 <= int(match.group(2)) <= 12:
        return datetime.date(int(match.group(1)), int(match.group(2)), 1)
    found = _period(text) if re.fullmatch(r"\d{6}", text) else None
    if found is None:
        raise ValueError("return_period must look like 2026-09")
    return found


def _pct(value) -> Optional[Decimal]:
    """Applicable % of tax rate ('65%', '0.65', 100) -> percent; None when absent or unreadable."""
    text = str(value if value is not None else '').replace('%', '').strip()
    if not text:
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite() or number < 0:
        return None
    if '%' not in str(value) and number <= 1:
        number *= 100
    return number.quantize(CENTS, ROUND_HALF_UP) if number <= Decimal('999.99') else None


def _doc(supplier: dict, doc_type: str, number, item: dict, section: str, amendment: Optional[Tuple] = None,
         source_values: Optional[dict] = None, source_row: Optional[int] = None) -> dict:
    """One document as a record; ``errors`` lists what is wrong with it (empty = valid) and ``field_errors`` the same
    problems as {field, message} with the API field name (supplier_gstin, document_number, ..., igst_amount)."""
    errors: List[str] = []
    field_errors: List[dict] = []

    def fail(field: str, message: str) -> None:
        errors.append(message)
        field_errors.append({"field": field, "message": message})

    gstin = str(supplier.get("ctin") or "").strip().upper()
    if not gstin:
        fail("supplier_gstin", "supplier GSTIN (ctin) is missing")
    elif not GSTIN_RE.match(gstin):
        fail("supplier_gstin", f"supplier GSTIN {gstin!r} is not a valid GSTIN")
    number = str(number or "").strip()
    if not number:
        fail("document_number", "document number is missing")
    elif len(number) > 60:
        fail("document_number", "document number is longer than 60 characters")
    doc_date = _date(item.get("dt"))
    if item.get("dt") in (None, ""):
        fail("document_date", "document date (dt) is missing")
    elif doc_date is None:
        fail("document_date", f"document date {item.get('dt')!r} is not a date")
    lines = item.get("items") if isinstance(item.get("items"), list) and item.get("items") else [item]
    if all(line.get("txval") in (None, "") for line in lines):
        fail("taxable_value", "taxable value (txval) is missing")
    totals = {}
    for key, out in (("txval", "taxable_value"), ("igst", "igst"), ("cgst", "cgst"), ("sgst", "sgst"), ("cess", "cess")):
        before = len(errors)
        totals[out] = sum((_amount(line.get(key), key, errors) for line in lines), ZERO)
        field_errors.extend({"field": API_FIELDS[out], "message": m} for m in errors[before:])
    negative = [f for f, v in totals.items() if v < 0]
    if negative:
        message = "amounts cannot be negative (a credit note is reported as a note, not a negative invoice)"
        errors.append(message)
        field_errors.extend({"field": API_FIELDS[f], "message": message} for f in negative)
    itcavl = str(item.get("itcavl") or "").strip().upper()
    reason = str(item.get("rsn") or "").strip() or None
    pos = str(item.get("pos") or "").strip()
    record = {
        "section": section, "supplier_gstin": gstin, "supplier_name": supplier.get("trdnm"),
        "supplier_filed_on": _date(supplier.get("supfildt")), "doc_type": doc_type, "doc_number": number,
        "doc_key": norm_doc(number), "doc_date": doc_date, **totals,
        # Only an explicit 'Y' makes credit available; 'N' or anything unknown is not assumed available.
        "itc_available": True if itcavl == "Y" else False if itcavl == "N" else None,
        "itc_unavailable_reason": (f"{reason}: {ITC_REASONS[reason.upper()]}" if reason and reason.upper() in ITC_REASONS
                                   else reason)[:200] if reason else None,
        "place_of_supply": pos[:2] if pos else None,
        "reverse_charge": True if str(item.get("rev") or "").upper() == "Y" else False if item.get("rev") else None,
        "is_amendment": amendment is not None,
        "original_doc_number": (str(amendment[0] or "").strip()[:60] or None) if amendment else None,
        "original_doc_date": _date(amendment[1]) if amendment else None,
        # references as filed - IRN is informational and never required (not every supplier e-invoices)
        "irn": (str(item.get("irn") or "").strip()[:64] or None), "irn_date": _date(item.get("irngendate")),
        "source_type": (str(item.get("srctyp") or "").strip()[:30] or None),
        "supplier_return_period": (str(item.get("supprd") or "").strip()[:10] or None),
        "applicable_tax_rate_pct": _pct(item.get("diffprcnt")), "itc_reversal": False, "source_row": source_row,
        "source_values": source_values if source_values is not None else {k: v for k, v in item.items() if k != "items"},
        "errors": errors, "field_errors": field_errors,
    }
    if amendment is not None and not record["original_doc_number"]:
        fail("original_document_number", "amendment without the original document number")
    return record


def parse_gstr2b_json(content: bytes) -> Dict[str, Any]:
    """{period, buyer_gstin, generated_on, documents (valid), failed (invalid, with errors), skipped_sections}."""
    try:
        doc = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("This is not a GSTR-2B JSON file - it could not be read as JSON") from exc
    if not isinstance(doc, dict):
        raise ValueError("This is not a GSTR-2B JSON file - expected an object with 'data'")
    data = doc.get("data", doc)
    docdata = data.get("docdata") if isinstance(data, dict) else None
    if not isinstance(docdata, dict):
        raise ValueError("No b2b / cdnr documents found - download the GSTR-2B JSON from the GST portal")
    rtnprd = data.get("rtnprd")
    period = _period(rtnprd)
    if rtnprd not in (None, "") and period is None:
        raise ValueError(f"The return period in the file ({rtnprd!r}) is not MMYYYY")
    records: List[dict] = []

    def suppliers(section):
        value = docdata.get(section) or []
        if not isinstance(value, list):
            raise ValueError(f"Section '{section}' is not a list - this is not the GSTR-2B layout")
        return value

    for supplier in suppliers("b2b"):
        for inv in supplier.get("inv") or []:
            records.append(_doc(supplier, "INV", inv.get("inum"), inv, "b2b"))
    for supplier in suppliers("b2ba"):
        for inv in supplier.get("inv") or []:
            records.append(_doc(supplier, "INV", inv.get("inum"), inv, "b2ba", (inv.get("oinum"), inv.get("oidt"))))
    for section, amended in (("cdnr", False), ("cdnra", True)):
        for supplier in suppliers(section):
            for note in supplier.get("nt") or []:
                kind = "CN" if str(note.get("typ", "C")).upper() == "C" else "DN"
                original = (note.get("ontnum"), note.get("ontdt")) if amended else None
                records.append(_doc(supplier, kind, note.get("ntnum"), note, section, original))
    skipped = sorted(k for k, v in docdata.items() if k not in SUPPORTED_SECTIONS and v)
    if not records and not skipped:
        raise ValueError("No b2b / cdnr documents found - download the GSTR-2B JSON from the GST portal")
    valid, failed = _split_duplicates(records)
    return {"period": period, "buyer_gstin": data.get("gstin"), "generated_on": _date(data.get("gendt")),
            "documents": valid, "failed": failed, "skipped_sections": skipped}


def _split_duplicates(records: List[dict]) -> Tuple[List[dict], List[dict]]:
    valid, failed, seen = [], [], {}
    for index, r in enumerate(records):
        if r["errors"]:
            failed.append({**r, "index": index})
            continue
        key = (r["supplier_gstin"], r["doc_type"], r["doc_key"], r["is_amendment"])
        if key in seen:
            first = seen[key]
            where = f" (row {first['source_row']})" if first.get("source_row") else ""
            message = f"duplicate of document {first['doc_number']}{where} in this file"
            failed.append({**r, "index": index, "errors": [message], "duplicate_of": first["doc_number"],
                           "duplicate_of_row": first.get("source_row"),
                           "field_errors": [{"field": "document_number", "message": message}]})
            continue
        seen[key] = r
        valid.append(r)
    return valid, failed


def parse_gstr2b_excel(content: bytes) -> Dict[str, Any]:
    """The GST portal's GSTR-2B Excel export -> the same structure as parse_gstr2b_json (see utils/gstr2b_excel)."""
    from Backend.Business_Layer.utils import gstr2b_excel as xl
    book = xl.read_workbook(content)
    if book["errors"] and not book["sheets"]:
        raise ValueError(book["errors"][0]["errors"][0])
    records: List[dict] = []
    reversal_rows: List[tuple] = []
    skipped_rows = 0
    empty_sheets = []
    for sheet in book["sheets"]:
        if all(xl.is_blank_or_total(row["fields"]) for row in sheet["rows"]):
            empty_sheets.append(sheet["name"])
        for row in sheet["rows"]:
            if xl.is_blank_or_total(row["fields"]):
                skipped_rows += 1
                continue
            supplier, item, amendment = xl.to_portal_item(row["fields"], sheet["kind"])
            if sheet["kind"] == "NOTE":
                doc_type = "DN" if item.get("typ") == "D" else "CN"
            else:
                doc_type = "INV"
            record = _doc(supplier, doc_type, row["fields"].get("number"), item, sheet["section"],
                          (amendment or (None, None)) if sheet["amendment"] else None,
                          source_values=row["source"], source_row=row["row"])
            if sheet["reversal"]:
                reversal_rows.append((sheet["name"], record))
            else:
                records.append(record)
    # "ITC Reversal" sheets re-list documents of the main sheets: flag them instead of importing twice
    for _name, rev in reversal_rows:
        twin = next((r for r in records if (r["supplier_gstin"], r["doc_type"], r["doc_key"], r["is_amendment"]) ==
                     (rev["supplier_gstin"], rev["doc_type"], rev["doc_key"], rev["is_amendment"])), None)
        if twin is not None:
            twin["itc_reversal"] = True
        else:
            rev["itc_reversal"] = True
            records.append(rev)
    valid, failed = _split_duplicates(records)
    return {"period": book.get("period"), "buyer_gstin": book.get("buyer_gstin"), "generated_on": None,
            "documents": valid, "failed": failed, "skipped_sections": book["skipped_sections"],
            "skipped_rows": skipped_rows, "sheet_errors": book["errors"], "empty_sheets": empty_sheets,
            "sheets": [{"name": s["name"], "section": s["canonical_section"], "header_row": s["header_row"],
                        "rows": sum(1 for r in s["rows"] if not xl.is_blank_or_total(r["fields"]))} for s in book["sheets"]]}


def _demo_flag(value: str, errors: List[dict]) -> Optional[str]:
    v = (value or "").strip().upper()
    if not v:
        return None  # unknown - never assumed available
    if v in DEMO_YES:
        return "Y"
    if v in DEMO_NO:
        return "N"
    errors.append({"field": "itc_available", "message": f"ITC Available {value!r} must be Yes or No"})
    return None


def parse_demo_excel(content: bytes) -> Dict[str, Any]:
    """The AP demo Excel template -> the same structure as parse_gstr2b_excel. Every record goes through _doc (the
    official validation: GSTIN, number, date, numeric non-negative amounts), plus the template's own checks:
    document type, ITC Available (Yes / No) and consistent tax heads (IGST, or equal CGST + SGST - never both).
    Records are tagged with source_type AP_DEMO_EXCEL; the caller flags the batch is_demo."""
    from Backend.Business_Layer.utils import gstr2b_excel as xl
    book = xl.read_demo_workbook(content)
    records: List[dict] = []
    skipped_rows = 0
    for row in book["rows"]:
        f = row["fields"]
        if xl.is_blank_or_total(f):
            skipped_rows += 1
            continue
        extra: List[dict] = []
        raw_type = (f.get("document_type") or "").strip()
        doc_type = DEMO_DOC_TYPES.get(re.sub(r"\s+", " ", raw_type.upper()), None) if raw_type else "INV"
        if doc_type is None:
            extra.append({"field": "document_type",
                          "message": f"document type {raw_type!r} must be Invoice, Credit Note or Debit Note"})
        item = {"dt": f.get("document_date"), "txval": f.get("taxable_value"), "igst": f.get("igst_amount"),
                "cgst": f.get("cgst_amount"), "sgst": f.get("sgst_amount"), "cess": f.get("cess_amount"),
                "itcavl": _demo_flag(f.get("itc_available"), extra), "rsn": f.get("itc_reason") or None,
                "srctyp": DEMO_SOURCE_TYPE}
        supplier = {"ctin": f.get("supplier_gstin"), "trdnm": f.get("supplier_name") or None}
        record = _doc(supplier, doc_type or "INV", f.get("document_number"), item, book["sheet"],
                      source_values=row["source"], source_row=row["row"])
        if not record["errors"]:
            igst, cgst, sgst = record["igst"], record["cgst"], record["sgst"]
            if igst > 0 and (cgst > 0 or sgst > 0):
                extra.append({"field": "igst_amount", "message": "IGST and CGST/SGST cannot both be charged on one "
                              "document (IGST is inter-state, CGST + SGST intra-state)"})
            elif abs(cgst - sgst) > Decimal("1.00"):
                extra.append({"field": "sgst_amount", "message": f"CGST ({cgst}) and SGST ({sgst}) must be equal"})
        for e in extra:
            record["errors"].append(e["message"])
            record["field_errors"].append(e)
        records.append(record)
    if not records:
        raise ValueError(f"Sheet '{book['sheet']}' has the demo template columns but no records - add at least one document row")
    valid, failed = _split_duplicates(records)
    return {"period": None, "buyer_gstin": None, "generated_on": None, "documents": valid, "failed": failed,
            "skipped_sections": [], "skipped_rows": skipped_rows, "sheet_errors": [], "empty_sheets": [],
            "sheets": [{"name": book["sheet"], "section": "DEMO", "header_row": book["header_row"],
                        "rows": len(records)}],
            "columns": book["columns"], "ignored_columns": book["ignored_columns"]}


def demo_template_xlsx() -> bytes:
    """The AP demo Excel template: an empty 'B2B' sheet with the template headers, and a 'Read me' sheet."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from Backend.Business_Layer.utils import gstr2b_excel as xl
    book = Workbook()
    sheet = book.active
    sheet.title = xl.DEMO_SHEET
    sheet.append(xl.DEMO_HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    readme = book.create_sheet("Read me")
    for line in (
            ["AP DEMO GSTR-2B TEMPLATE - for demonstrations and testing only"],
            ["This is not a GST portal download. Import it with the 'Demo Excel Template' mode: every record is marked "
             "DEMO, kept apart from official GSTR-2B imports and never used for ITC eligibility, GSTR-3B approval or claims."],
            ["Sheet", "B2B - one row per document, the header on row 1"],
            ["Required columns", ", ".join(label for _f, label, required in xl.DEMO_COLUMNS if required)],
            ["Optional columns", ", ".join(label for _f, label, required in xl.DEMO_COLUMNS if not required)],
            ["Document Type", "Invoice, Credit Note or Debit Note (INV / CN / DN); blank = Invoice"],
            ["Document Date", "DD-MM-YYYY (or an Excel date), within the return period"],
            ["Amounts", "Numbers, not negative. IGST for inter-state, or equal CGST and SGST for intra-state - never both"],
            ["ITC Available", "Yes or No; blank = unknown (never assumed available)"]):
        readme.append(line)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def detect_format(file_name: str, content: bytes) -> str:
    """JSON / XLSX / CSV, from the content first (an .xlsx is a zip) and then the name."""
    name = (file_name or "").lower()
    if content[:2] == b"PK" or name.endswith((".xlsx", ".xlsm")):
        return "XLSX"
    if name.endswith(".json") or content.lstrip()[:1] in (b"{", b"["):
        return "JSON"
    return "CSV"


def parse_json(content: bytes) -> Tuple[Optional[datetime.date], Optional[str], Optional[datetime.date], List[dict]]:
    """(return period, buyer GSTIN, generated on, valid documents) - kept for existing callers."""
    parsed = parse_gstr2b_json(content)
    return parsed["period"], parsed["buyer_gstin"], parsed["generated_on"], parsed["documents"]


def parse_csv(content: bytes) -> List[dict]:
    """Valid CSV documents (see parse_csv_detailed for the rejected ones)."""
    return parse_csv_detailed(content)["documents"]


def parse_csv_detailed(content: bytes) -> Dict[str, Any]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("The CSV is not UTF-8 text") from exc
    reader = csv.DictReader(io.StringIO(text))
    records = []
    for row in reader:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
        if not any(r.values()):
            continue
        if not r.get("supplier gstin") and not r.get("document number"):
            continue
        doc_type = (r.get("document type") or "INV").upper()[:3]
        item = {"dt": r.get("document date"), "txval": r.get("taxable value"), "igst": r.get("igst"),
                "cgst": r.get("cgst"), "sgst": r.get("sgst"), "cess": r.get("cess"),
                "itcavl": (r.get("itc available") or "Y").upper()[:1], "rsn": r.get("reason")}
        record = _doc({"ctin": r.get("supplier gstin"), "trdnm": r.get("supplier name") or None}, doc_type,
                      r.get("document number"), item, "csv")
        if doc_type not in ("INV", "CN", "DN"):
            record["errors"].append(f"document type {doc_type!r} must be INV, CN or DN")
        records.append(record)
    if not records:
        raise ValueError(f"No rows found - the CSV needs these columns: {', '.join(CSV_COLUMNS)}")
    valid, failed = _split_duplicates(records)
    return {"period": None, "buyer_gstin": None, "generated_on": None, "documents": valid, "failed": failed,
            "skipped_sections": []}


# ======================================================================
# Reconciliation (pure)
# ======================================================================
def _num(value) -> Optional[str]:
    return None if value is None else str(value)


def _compare(doc: dict, book: dict, tolerance: Decimal) -> Tuple[dict, List[str]]:
    comparison, reasons = {}, []
    for field in AMOUNT_FIELDS:
        filed, booked = doc[field], _money(book.get(field))
        diff = filed - booked
        same = abs(diff) <= tolerance
        comparison[field] = {"gstr2b": _num(filed), "books": _num(booked), "difference": _num(diff), "match": same}
        if not same:
            label = "Taxable value" if field == "taxable_value" else field.upper()
            reasons.append(f"{label}: supplier filed {filed:,} vs {booked:,} in the books (difference {diff:+,})")
    filed_date, booked_date = doc.get("doc_date"), book.get("doc_date")
    same_date = filed_date is None or booked_date is None or filed_date == booked_date
    comparison["document_date"] = {"gstr2b": _num(filed_date), "books": _num(booked_date), "match": same_date}
    if not same_date:
        reasons.append(f"Document date: supplier filed {filed_date} vs {booked_date} in the books")
    comparison["supplier_gstin"] = {"gstr2b": doc["supplier_gstin"], "books": book.get("supplier_gstin"),
                                    "match": doc["supplier_gstin"] == (book.get("supplier_gstin") or "").upper()}
    comparison["document_number"] = {"gstr2b": doc["doc_number"], "books": book.get("doc_number"),
                                     "match": bool(doc.get("is_amendment")) or norm_doc(book.get("doc_number")) == doc["doc_key"],
                                     "normalised": doc["doc_key"]}
    comparison["document_type"] = {"gstr2b": doc["doc_type"], "books": book.get("doc_type"),
                                   "match": doc["doc_type"] == book.get("doc_type") or
                                   (doc["doc_type"] == "DN" and book.get("doc_type") == "INV")}
    return comparison, reasons


def _tax(record: dict) -> Decimal:
    return sum((_money(record.get(h)) for h in TAX_HEADS), ZERO)


def reconcile_document(doc: dict, books: Dict[str, Any], tolerance: Decimal) -> Dict[str, Any]:
    """One GSTR-2B document against the books. ``books`` = {"invoices": {(gstin, key): [book...]},
    "invoices_by_key": {key: [book...]}, "notes": {(gstin, key): [book...]}}. Never matches on amount."""
    out = {"status": NOT_IN_BOOKS, "invoice_id": None, "note_id": None, "tax_difference": None,
           "comparison": None, "reasons": [], "note": None, "manual": False}
    keys = [doc["doc_key"]]
    if doc.get("is_amendment") and doc.get("original_doc_number"):
        keys.append(norm_doc(doc["original_doc_number"]))
    is_credit_note = doc["doc_type"] == "CN"
    pool = books.get("notes" if is_credit_note else "invoices", {})
    candidates: List[dict] = []
    for key in dict.fromkeys(keys):
        for book in pool.get((doc["supplier_gstin"], key), []):
            if book not in candidates:
                candidates.append(book)
    live = [b for b in candidates if b.get("status") not in DEAD_BOOK_STATUSES]
    # A mapping made by Finance wins over automatic matching - but only while it still names the same supplier.
    forced_id = doc.get("manual_note_id") if is_credit_note else doc.get("manual_invoice_id")
    forced = books.get("by_id", {}).get(("CN" if is_credit_note else "INV", forced_id)) if forced_id is not None else None
    if forced is not None and (forced.get("supplier_gstin") or "").upper() == doc["supplier_gstin"]:
        candidates, live = [forced], [forced]
        out["manual"] = True

    if not candidates:
        elsewhere = [] if is_credit_note else [b for k in dict.fromkeys(keys) for b in books.get("invoices_by_key", {}).get(k, [])]
        if elsewhere:
            gstins = sorted({b.get("supplier_gstin") or "no GSTIN" for b in elsewhere})
            out.update(status=REVIEW_REQUIRED, reasons=[
                f"Supplier GSTIN mismatch: document {doc['doc_number']} is booked under {', '.join(gstins)}, "
                f"the supplier filed it under {doc['supplier_gstin']}"],
                comparison={"candidates": [{"invoice_id": b["invoice_id"], "doc_number": b["doc_number"],
                                            "supplier_gstin": b.get("supplier_gstin")} for b in elsewhere]})
            out["note"] = out["reasons"][0][:300]
            return out
        out["note"] = ("Credit note filed by the supplier but not recorded - record it" if is_credit_note else
                       "Filed by the supplier but not in the books - get the document and book it")
        return out

    if len(live) > 1:
        id_key = "note_id" if is_credit_note else "invoice_id"
        out.update(status=POTENTIAL_DUPLICATE, reasons=[
            f"{len(live)} documents in the books match {doc['supplier_gstin']} / {doc['doc_number']} - "
            "resolve the duplicate before claiming credit"],
            comparison={"candidates": [{id_key: b[id_key], "doc_number": b["doc_number"]} for b in live]})
        out["note"] = out["reasons"][0][:300]
        return out

    book = (live or candidates)[0]
    comparison, reasons = _compare(doc, book, tolerance)
    out.update(comparison=comparison, tax_difference=_tax(doc) - _tax(book))
    if out["manual"] and not comparison["document_number"]["match"]:
        reasons = reasons + [f"Mapped manually: the supplier's document number {doc['doc_number']} differs from "
                             f"{book.get('doc_number')} in the books"]
    if is_credit_note:
        out["note_id"] = book["note_id"]
    else:
        out["invoice_id"] = book["invoice_id"]
    if book.get("status") in DEAD_BOOK_STATUSES:
        reasons.insert(0, "Rejected in the books - ask the supplier to cancel it or issue a credit note")
    if doc.get("is_amendment"):
        amended = f"Supplier amendment of {doc.get('original_doc_number')}"
        status = AMENDED if not reasons else (CREDIT_NOTE_MISMATCH if is_credit_note else MISMATCH)
        if reasons:
            reasons.insert(0, amended + " - the amended values differ from the books")
        out["note"] = amended
    elif reasons:
        # every GST component agrees but taxable value / date differ -> PARTIALLY_MATCHED (credit is not
        # in doubt, the document details are); any GST component off, or a rejected book invoice -> MISMATCH
        tax_differs = any(not comparison[h]["match"] for h in TAX_HEADS)
        rejected = book.get("status") in DEAD_BOOK_STATUSES
        status = (CREDIT_NOTE_MISMATCH if is_credit_note else MISMATCH if (tax_differs or rejected) else PARTIALLY_MATCHED)
    else:
        status = MATCHED
    out.update(status=status, reasons=reasons, manual=out["manual"])
    if reasons:
        out["note"] = "; ".join(reasons)[:300]
    elif is_credit_note:
        out["note"] = f"Credit note {book['doc_number']}"
    return out


def reconcile_documents(docs: List[dict], books: Dict[str, Any], tolerance: Decimal) -> List[Dict[str, Any]]:
    """Reconciles a whole import: a books document claimed by more than one GSTR-2B document is never
    mapped twice - every such entry becomes POTENTIAL_DUPLICATE (an amendment and the original it amends
    are not duplicates of each other)."""
    results = [reconcile_document(d, books, tolerance) for d in docs]
    by_target: Dict[tuple, List[int]] = {}
    for i, r in enumerate(results):
        target = ("invoice", r["invoice_id"]) if r["invoice_id"] else ("note", r["note_id"]) if r["note_id"] else None
        if target and r["status"] != POTENTIAL_DUPLICATE:
            by_target.setdefault(target, []).append(i)
    for target, idx in by_target.items():
        if len(idx) < 2:
            continue
        amendments = [i for i in idx if docs[i].get("is_amendment")]
        originals = [i for i in idx if not docs[i].get("is_amendment")]
        if len(amendments) == 1 and all(
                docs[i]["doc_key"] == norm_doc(docs[amendments[0]].get("original_doc_number")) for i in originals):
            for i in originals:
                results[i]["reasons"] = results[i]["reasons"] + [
                    f"Superseded by the supplier's amendment {docs[amendments[0]]['doc_number']}"]
                results[i]["note"] = "; ".join(results[i]["reasons"])[:300]
            continue
        others = ", ".join(docs[i]["doc_number"] for i in idx)
        for i in idx:
            results[i]["status"] = POTENTIAL_DUPLICATE
            results[i]["reasons"] = [f"The same books document is reported by several GSTR-2B documents ({others})"] + results[i]["reasons"]
            results[i]["note"] = results[i]["reasons"][0][:300]
    return results


# ======================================================================
# Schema readiness
# ======================================================================
_table_ready = False
_reconciliation_ready = False
_mode_ready = False
_warned = False
_mode_warned = False


def _column_exists(db, table: str, column: str) -> bool:
    from sqlalchemy import text
    return bool(db.execute(text(
        "select 1 from information_schema.columns where table_schema = 'ap' and table_name = :t and column_name = :c"),
        {"t": table, "c": column}).scalar())


def _schema(db) -> Tuple[bool, bool]:
    """(reconciliation tables ready, import modes ready) - each cached once true."""
    global _table_ready, _reconciliation_ready, _mode_ready, _warned, _mode_warned
    if not _table_ready:
        from sqlalchemy import text
        _table_ready = bool(db.execute(text("select to_regclass('ap.gstr2b_import')")).scalar())
    if _table_ready and not _reconciliation_ready:
        _reconciliation_ready = _column_exists(db, "gstr2b_entry", "mapping_source")
        if not _reconciliation_ready and not _warned:
            _warned = True
            logger.warning("GSTR-2B: run migration_gstr2b_reconciliation.sql and migration_gst_itc_workflow.sql - "
                           "reconciliation is unavailable until then")
    ready = _table_ready and _reconciliation_ready
    if ready and not _mode_ready:
        _mode_ready = _column_exists(db, "gstr2b_entry", "is_demo")
        if not _mode_ready and not _mode_warned:
            _mode_warned = True
            logger.warning("GSTR-2B: run migration_gstr2b_import_mode.sql - imports and the reconciliation views are "
                           "unavailable until then (the ITC claim gate keeps using the existing official imports)")
    return ready, ready and _mode_ready


def _table_exists(db) -> bool:
    """ITC claims work exactly as before until the GSTR-2B migrations have run."""
    ready, modes = _schema(db)
    return ready and modes


def _mode_filter(demo: bool = False) -> list:
    """WHERE clauses selecting one import mode. Before migration_gstr2b_import_mode.sql there is no is_demo column
    and every import is official (demo imports cannot be created without it)."""
    if _mode_ready:
        return [Gstr2bImport.is_demo.is_(bool(demo))]
    from sqlalchemy import false
    return [false()] if demo else []


def require_ready(db) -> None:
    if not _table_exists(db):
        raise Gstr2bNotReady("GSTR-2B reconciliation is not set up - apply migration_gstr2b.sql, "
                             "migration_gstr2b_reconciliation.sql, migration_gst_itc_workflow.sql and "
                             "migration_gstr2b_import_mode.sql")


def gstr2b_state(db) -> Tuple[Dict[int, str], Optional[datetime.date], Optional[datetime.date]]:
    """(invoice -> MATCHED / MISMATCH / ITC_UNAVAILABLE, first and latest imported return period) - ({}, None,
    None) when nothing is imported. Invoices dated before the first import are "not checked".
    OFFICIAL imports only - demo data never decides whether credit can be claimed. Works before
    migration_gstr2b_import_mode.sql too (every import is official then), so the gate never opens for want of it."""
    try:
        ready, _modes = _schema(db)
        if not ready:
            return {}, None, None
        svc = Gstr2bService(db)
        periods = svc.imported_periods()
        return (svc.status_by_invoice(), periods[0], periods[-1]) if periods else ({}, None, None)
    except (AttributeError, TypeError):  # a test double without a real session
        return {}, None, None


# ======================================================================
# Service
# ======================================================================
def _jsonable(value):
    """Source values as filed, made JSON-safe (dates / decimals as text)."""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (datetime.date, datetime.datetime, Decimal)):
        return str(value)
    return value


def _iso(value):
    return value.isoformat() if isinstance(value, (datetime.date, datetime.datetime)) else value


class Gstr2bService:
    def __init__(self, db, today: Optional[datetime.date] = None):
        self.db = db
        self.today = today or datetime.date.today()

    def _tolerance(self) -> Decimal:
        from Backend.Data_Access_Layer.dao.master_dao import MasterDAO
        row = MasterDAO(self.db).get_system_config_by_key(TOLERANCE_KEY)
        return _money(row.config_value) if row is not None and row.config_value else Decimal("1.00")

    # ------------------------------------------------------------------ books
    @staticmethod
    def _candidates(docs: Iterable[dict]) -> Tuple[set, set, set]:
        """(supplier GSTINs, normalised numbers, manually mapped invoice ids) of a set of documents."""
        gstins, keys, ids = set(), set(), set()
        for d in docs:
            gstins.add((d["supplier_gstin"] or "").upper())
            keys.add(d["doc_key"])
            if d.get("is_amendment") and d.get("original_doc_number"):
                keys.add(norm_doc(d["original_doc_number"]))
            if d.get("manual_invoice_id") is not None:
                ids.add(d["manual_invoice_id"])
        return gstins, keys, ids

    def _books(self, docs: Optional[Iterable[dict]] = None) -> Dict[str, Any]:
        """The AP invoices (and vendor credit notes) a set of GSTR-2B documents can match, nothing else: the invoices
        of the documents' suppliers (matched in Python on norm_doc, exactly), invoices of any supplier with the same
        normalised number (to flag a document booked under another GSTIN), and manually mapped invoices.
        ``docs=None`` reads every invoice (kept for existing callers)."""
        from sqlalchemy import union
        from Backend.Data_Access_Layer.models.master import StatusMaster
        stmt = (select(Invoice.invoice_id, Invoice.invoice_number, Invoice.invoice_date, InvoiceGst.supplier_gstin,
                       InvoiceGst.taxable_value, InvoiceGst.igst, InvoiceGst.cgst, InvoiceGst.sgst, InvoiceGst.cess,
                       StatusMaster.status_code)
                .join(InvoiceGst, InvoiceGst.invoice_id == Invoice.invoice_id)
                .join(StatusMaster, StatusMaster.status_id == Invoice.status_id, isouter=True))
        gstins = None
        if docs is not None:
            gstins, keys, ids = self._candidates(docs)
            if not keys:
                return {"invoices": {}, "invoices_by_key": {}, "notes": {}, "by_id": {}}
            # three index-friendly lookups (supplier GSTIN, normalised number, primary key) instead of one OR
            wanted = union(select(InvoiceGst.invoice_id).where(InvoiceGst.supplier_gstin.in_(sorted(gstins))),
                           select(Invoice.invoice_id).where(norm_doc_sql(Invoice.invoice_number).in_(sorted(keys))),
                           select(Invoice.invoice_id).where(Invoice.invoice_id.in_(sorted(ids))))
            stmt = stmt.where(Invoice.invoice_id.in_(select(wanted.subquery().c[0])))
        rows = self.db.execute(stmt).all()
        invoices: Dict[tuple, List[dict]] = {}
        by_key: Dict[str, List[dict]] = {}
        by_id: Dict[tuple, dict] = {}
        for r in rows:
            book = {"invoice_id": r.invoice_id, "doc_number": r.invoice_number, "doc_date": r.invoice_date,
                    "doc_type": "INV", "supplier_gstin": (r.supplier_gstin or "").upper() or None,
                    "taxable_value": _money(r.taxable_value), "igst": _money(r.igst), "cgst": _money(r.cgst),
                    "sgst": _money(r.sgst), "cess": _money(r.cess), "status": r.status_code}
            key = norm_doc(r.invoice_number)
            by_id[("INV", r.invoice_id)] = book
            by_key.setdefault(key, []).append(book)
            if book["supplier_gstin"]:
                invoices.setdefault((book["supplier_gstin"], key), []).append(book)
        notes = self._credit_notes(gstins)
        for lst in notes.values():
            for n in lst:
                by_id[("CN", n["note_id"])] = n
        return {"invoices": invoices, "invoices_by_key": by_key, "notes": notes, "by_id": by_id}

    def _credit_notes(self, supplier_gstins: Optional[set] = None) -> Dict[tuple, List[dict]]:
        """Recorded vendor credit notes by (supplier GSTIN, normalised number) - of the vendors registered under
        ``supplier_gstins`` only (every vendor when None)."""
        try:
            from Backend.Data_Access_Layer.models.vendor import VendorAddress, VendorTax
            from Backend.Data_Access_Layer.models.vendor_note import CREDIT_NOTE, NOTE_CANCELLED, VendorNote
        except Exception:
            return {}
        registrations = (select(VendorAddress.vendor_id, VendorTax.registration_number)
                         .join(VendorTax, VendorTax.vendor_address_id == VendorAddress.vendor_address_id)
                         .where(VendorTax.registration_type == "GST"))
        if supplier_gstins is not None:
            if not supplier_gstins:
                return {}
            vendors = (select(VendorAddress.vendor_id)
                       .join(VendorTax, VendorTax.vendor_address_id == VendorAddress.vendor_address_id)
                       .where(VendorTax.registration_type == "GST",
                              func.upper(func.trim(VendorTax.registration_number)).in_(sorted(supplier_gstins))))
            registrations = registrations.where(VendorAddress.vendor_id.in_(vendors))
        gstins: Dict[int, set] = {}
        for vendor_id, number in self.db.execute(registrations).all():
            if number:
                gstins.setdefault(vendor_id, set()).add(number.strip().upper())
        if not gstins:
            return {}
        out: Dict[tuple, List[dict]] = {}
        for n in self.db.execute(select(VendorNote).where(
                VendorNote.note_type == CREDIT_NOTE, VendorNote.status != NOTE_CANCELLED,
                VendorNote.vendor_id.in_(sorted(gstins)))).scalars():
            book = {"note_id": n.note_id, "doc_number": n.note_number, "doc_date": n.note_date, "doc_type": "CN",
                    "taxable_value": _money(n.taxable_value), "igst": _money(n.igst), "cgst": _money(n.cgst),
                    "sgst": _money(n.sgst), "cess": ZERO, "status": n.status, "invoice_id": n.reference_invoice_id}
            for gstin in gstins.get(n.vendor_id, ()):
                out.setdefault((gstin, norm_doc(n.note_number)), []).append({**book, "supplier_gstin": gstin})
        return out

    # ------------------------------------------------------------------ import
    def _parse_upload(self, content: bytes, source: str, demo: bool) -> Dict[str, Any]:
        """Whole-file problems raise ValueError; record-level problems come back in ``failed``."""
        if demo:
            if source != "XLSX":
                raise ValueError("The AP demo template is an Excel workbook (.xlsx) with one worksheet named 'B2B' - "
                                 "JSON and CSV files are imported with the 'Official GST Portal' mode")
            return parse_demo_excel(content)
        return (parse_gstr2b_json(content) if source == "JSON" else
                parse_gstr2b_excel(content) if source == "XLSX" else parse_csv_detailed(content))

    def _check_period(self, chosen: Optional[datetime.date], parsed: Dict[str, Any], demo: bool
                      ) -> Tuple[Optional[datetime.date], List[str], List[str]]:
        """(return period, blocking problems - in the order they are reported, warnings). The portal generates a
        month's GSTR-2B on the 14th of the next month, so an earlier OFFICIAL import cannot be a portal download; a
        DEMO import is not a filing and only gets a warning. Demo records dated after the period are rejected."""
        problems, warnings = [], []
        file_period = parsed["period"]
        if chosen and file_period and chosen != file_period:
            problems.append(f"The file is the GSTR-2B for {file_period:%m-%Y} but {chosen:%m-%Y} was selected")
        period = chosen or file_period
        if period is None:
            problems.append("Choose the return period (the file does not carry it)")
            return None, problems, warnings
        if period > self.today.replace(day=1):
            problems.append("A GSTR-2B return period cannot be in the future")
        available = gstr2b_available_from(period)
        if self.today < available:
            if demo:
                warnings.append(f"The official GSTR-2B for {period:%m-%Y} is generated by the GST portal on "
                                f"{available:%d-%m-%Y} - these demo records are not a supplier filing")
            else:
                problems.append(f"The GSTR-2B for {period:%m-%Y} is generated by the GST portal on {available:%d-%m-%Y} "
                                "(the 14th of the following month) - it cannot be imported before then")
        if demo:
            end = (period.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
            keep = []
            for d in parsed["documents"]:
                if d["doc_date"] and d["doc_date"] > end:
                    message = f"document date {d['doc_date']:%d-%m-%Y} is after the return period {period:%m-%Y}"
                    parsed["failed"].append({**d, "errors": [message],
                                             "field_errors": [{"field": "document_date", "message": message}]})
                else:
                    keep.append(d)
            parsed["documents"] = keep
        return period, problems, warnings

    @staticmethod
    def _no_documents_message(parsed: Dict[str, Any]) -> str:
        detail = [f"{f.get('doc_number') or '#' + str(f.get('index', 0) + 1)}"
                  f"{' (row ' + str(f['source_row']) + ')' if f.get('source_row') else ''}: {', '.join(f['errors'])}"
                  for f in parsed["failed"][:5]]
        detail += [e["errors"][0] for e in parsed.get("sheet_errors") or []][:5]
        if not detail and parsed.get("empty_sheets"):
            detail = [f"sheet(s) {', '.join(parsed['empty_sheets'])} contain no records"]
        return "No valid documents in the file: " + "; ".join(detail or ["the document sheets are empty"])

    @staticmethod
    def _validation_errors(parsed: Dict[str, Any]) -> List[dict]:
        """Every rejected record / sheet problem, one entry per field: {sheet, row, record, document_number,
        supplier_gstin, field, message, duplicate}."""
        out = []
        for f in parsed["failed"]:
            problems = f.get("field_errors") or [{"field": None, "message": m} for m in f["errors"]]
            for p in problems:
                out.append({"sheet": f.get("section"), "row": f.get("source_row"),
                            "record": f["index"] + 1 if f.get("index") is not None else None,
                            "document_number": f.get("doc_number") or None, "supplier_gstin": f.get("supplier_gstin") or None,
                            "field": p["field"], "message": p["message"], "duplicate": bool(f.get("duplicate_of"))})
        for e in parsed.get("sheet_errors") or []:
            for message in e.get("errors") or []:
                out.append({"sheet": e.get("section"), "row": None, "record": None, "document_number": None,
                            "supplier_gstin": None, "field": None, "message": message, "duplicate": False})
        return out

    @staticmethod
    def _duplicate_records(parsed: Dict[str, Any]) -> List[dict]:
        return [{"sheet": f.get("section"), "row": f.get("source_row"), "document_number": f.get("doc_number"),
                 "supplier_gstin": f.get("supplier_gstin"), "document_type": f.get("doc_type"),
                 "duplicate_of": f.get("duplicate_of"), "duplicate_of_row": f.get("duplicate_of_row")}
                for f in parsed["failed"] if f.get("duplicate_of")]

    @staticmethod
    def _preview_record(d: dict) -> dict:
        return {"sheet": d.get("section"), "row": d.get("source_row"), "supplier_gstin": d["supplier_gstin"],
                "supplier_name": d.get("supplier_name"), "document_type": d["doc_type"], "document_number": d["doc_number"],
                "document_date": d["doc_date"], "taxable_value": d["taxable_value"], "igst_amount": d["igst"],
                "cgst_amount": d["cgst"], "sgst_amount": d["sgst"], "cess_amount": d["cess"],
                "itc_available": d.get("itc_available"), "itc_reason": d.get("itc_unavailable_reason"),
                "is_amendment": d.get("is_amendment"), "original_document_number": d.get("original_doc_number"),
                "irn": d.get("irn"), "source_type": d.get("source_type"),
                "supplier_return_period": d.get("supplier_return_period"), "supplier_filed_on": d.get("supplier_filed_on"),
                "itc_reversal": bool(d.get("itc_reversal"))}

    def preview_file(self, file_name: str, content: bytes, period: Optional[datetime.date] = None,
                     import_mode: str = MODE_OFFICIAL) -> Dict[str, Any]:
        """Validates an upload exactly as import_file would and returns what it would import - nothing is written.
        A file that cannot be read at all raises ValueError (HTTP 422); everything else is reported:
        blocking_errors (the import would be refused), validation_errors (records that would be rejected), and the
        accepted records (first PREVIEW_LIMIT)."""
        require_ready(self.db)
        source = detect_format(file_name, content)
        mode, detected = resolve_import_mode(normalize_mode(import_mode, allow_auto=True), source, content)
        demo = mode == MODE_DEMO
        digest = hashlib.sha256(content).hexdigest()
        parsed = self._parse_upload(content, source, demo)
        period, problems, warnings = self._check_period(period.replace(day=1) if period else None, parsed, demo)
        if not parsed["documents"]:
            problems.append(self._no_documents_message(parsed))
        current = self._current_import(period, demo) if period else None
        duplicate_file = current is not None and current.file_sha256 == digest
        if duplicate_file:
            problems.append(f"This file is already the current {'DEMO ' if demo else ''}GSTR-2B import for "
                            f"{period:%m-%Y} (import {current.import_id})")
        if parsed["skipped_sections"]:
            warnings.append(f"Not reconciled: {', '.join(parsed['skipped_sections'])} (only B2B, B2BA, B2B-CDNR and "
                            "B2B-CDNRA are)")
        if parsed.get("ignored_columns"):
            warnings.append(f"Columns not used by the demo template: {', '.join(parsed['ignored_columns'])}")
        docs, failed = parsed["documents"], parsed["failed"]
        return {
            "file_name": file_name, "import_mode": mode, "is_demo": demo, "mode_detected": detected,
            "source_type": SOURCE_TYPES.get((mode, source), source), "source_format": source,
            "return_period": f"{period:%Y-%m}" if period else None,
            "financial_year": financial_year_of(period) if period else None,
            "sheets": parsed.get("sheets") or [], "skipped_sections": parsed["skipped_sections"],
            "columns": parsed.get("columns"),
            "total_records": len(docs) + len(failed), "accepted_records": len(docs),
            "skipped_records": int(parsed.get("skipped_rows") or 0), "rejected_records": len(failed),
            "totals": document_totals(docs),
            "validation_errors": self._validation_errors(parsed), "duplicate_records": self._duplicate_records(parsed),
            "records": [self._preview_record(d) for d in docs[:PREVIEW_LIMIT]],
            "records_truncated": len(docs) > PREVIEW_LIMIT,
            "existing_import": (None if current is None else
                                {"import_id": current.import_id, "file_name": current.file_name,
                                 "imported_at": current.uploaded_at, "imported_by": current.uploaded_by}),
            "replace_required": current is not None and not duplicate_file, "duplicate_file": duplicate_file,
            "blocking_errors": problems, "warnings": warnings, "can_import": not problems,
            "demo_notice": DEMO_NOTICE if demo else None,
        }

    def import_file(self, file_name: str, content: bytes, user_id, period: Optional[datetime.date] = None,
                    replace: bool = True, import_mode: str = MODE_OFFICIAL) -> Dict[str, Any]:
        """Imports one GSTR-2B: OFFICIAL (portal Excel / JSON, or the CSV template) or DEMO (the AP demo Excel
        template). ``replace=False`` refuses to supersede a period's current import of the same mode (the API asks
        for explicit confirmation); superseded imports stay as history. A demo import never touches the official
        import of the period, and the other way round. One transaction: a failure leaves nothing but the FAILED
        attempt in the history. ``import_mode="AUTO"`` identifies the mode from the file's structure
        (resolve_import_mode); a file that matches neither layout fails like any unreadable file - recorded as a
        FAILED attempt in the official history, never imported."""
        require_ready(self.db)
        mode = normalize_mode(import_mode, allow_auto=True)
        source = detect_format(file_name, content)
        digest = hashlib.sha256(content).hexdigest()
        period = period.replace(day=1) if period else None
        known_period = period
        demo, detected = mode == MODE_DEMO, False
        try:
            mode, detected = resolve_import_mode(mode, source, content)
            demo = mode == MODE_DEMO
            parsed = self._parse_upload(content, source, demo)
            known_period = period or parsed["period"]
            period, problems, warnings = self._check_period(period, parsed, demo)
            if problems:
                raise ValueError(problems[0])
            if not parsed["documents"]:
                raise ValueError(self._no_documents_message(parsed))
        except ValueError as exc:
            self.db.rollback()
            self._record_failure(file_name, source, digest, known_period, user_id, str(exc), demo)
            raise

        label = "DEMO GSTR-2B" if demo else "GSTR-2B"
        self._lock_period(period, demo)  # a concurrent import of the period waits here, then sees this one's result
        current = self._current_import(period, demo)
        refusal = None
        if current is not None and current.file_sha256 == digest:
            refusal = Gstr2bDuplicateImport(f"This file is already the current {label} import for {period:%m-%Y} "
                                            f"(import {current.import_id})")
        elif current is not None and not replace:
            refusal = Gstr2bReplaceRequired(
                f"{period:%m-%Y} already has a {label} import ({current.file_name}, import {current.import_id}). Import "
                "again with replace=true to supersede it - it is kept as history and Finance's manual mappings carry over.")
        if refusal is not None:
            self.db.rollback()  # nothing written - ends the transaction and releases the period lock
            raise refusal
        carried = self._manual_mappings(current.import_id) if current is not None else {}
        path = self._store(file_name, content, source)
        failed = parsed["failed"]
        errors = [{"document": f.get("doc_number") or None, "supplier_gstin": f.get("supplier_gstin") or None,
                   "section": f.get("section"), "row": f.get("source_row"), "errors": f["errors"],
                   "fields": [p["field"] for p in f.get("field_errors") or [] if p.get("field")]} for f in failed]
        errors += list(parsed.get("sheet_errors") or [])
        if parsed["skipped_sections"]:
            errors.append({"document": None, "section": ",".join(parsed["skipped_sections"]),
                           "errors": ["section not reconciled (only B2B, B2BA, B2B-CDNR and B2B-CDNRA are)"]})
        skipped = int(parsed.get("skipped_rows") or 0)
        try:
            self.db.execute(update(Gstr2bImport).where(Gstr2bImport.return_period == period,
                                                       Gstr2bImport.is_current.is_(True), *_mode_filter(demo))
                            .values(is_current=False))
            self.db.flush()
            docs = parsed["documents"]
            for d in docs:
                manual = carried.get(self._doc_identity(d))
                if manual:
                    d["manual_invoice_id"] = manual["invoice_id"]
            imp = Gstr2bImport(return_period=period, financial_year=financial_year_of(period), file_name=file_name[:255],
                               file_path=path, source_format=source, buyer_gstin=parsed["buyer_gstin"],
                               generated_on=parsed["generated_on"], uploaded_by=str(user_id), is_current=True,
                               file_sha256=digest, import_status=IMPORT_WITH_ERRORS if failed else IMPORT_COMPLETED,
                               total_records=len(docs) + len(failed), success_records=len(docs),
                               failed_records=len(failed), skipped_records=skipped, errors=errors or None, is_demo=demo)
            self.db.add(imp)
            self.db.flush()
            # Only this import's documents are reconciled, against only the invoices they can match. Other periods'
            # imports are unaffected by an upload; they follow the books through sync_invoice / POST /rematch.
            books, tolerance = self._books(docs), self._tolerance()
            counts = {s: 0 for s in API_STATUS}
            carried_count = 0
            for d, r in zip(docs, reconcile_documents(docs, books, tolerance)):
                counts[r["status"]] += 1
                entry = self._entry(imp.import_id, d, r, demo)
                if r.get("manual"):
                    m = carried[self._doc_identity(d)]
                    entry.mapping_source, entry.mapped_by, entry.mapped_at = MAPPING_MANUAL, m["by"], m["at"]
                    entry.mapping_comments = m["comments"]
                    carried_count += 1
                self.db.add(entry)
            self.db.flush()
            totals = document_totals(docs)
            groups = match_group_counts(counts)
            self.db.add(AuditLog(table_name="gstr2b_import", record_id=imp.import_id,
                                 action="GSTR2B_DEMO_IMPORTED" if demo else "GSTR2B_IMPORTED",
                                 changed_by=str(user_id), old_values={"replaced_import_id": current.import_id} if current else None,
                                 new_values={"period": period.isoformat(), "financial_year": imp.financial_year,
                                             "import_mode": mode, "is_demo": demo, "mode_detected": detected,
                                             "file_name": file_name[:255], "format": source, "sha256": digest,
                                             "documents": len(docs), "failed": len(failed), "skipped": skipped,
                                             "manual_mappings_carried": carried_count,
                                             "totals": _jsonable(totals), "match_groups": groups,
                                             **{k.lower(): v for k, v in counts.items()}}))
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            self._record_failure(file_name, source, digest, period, user_id, f"Import failed and was rolled back: {exc}", demo)
            raise
        status_counts = {API_STATUS[k]: v for k, v in counts.items()}
        return {"import_id": imp.import_id, "period": period, "return_period": f"{period:%Y-%m}",
                "financial_year": imp.financial_year, "source_format": source,
                "import_mode": mode, "is_demo": demo, "mode_detected": detected,
                "source_type": SOURCE_TYPES.get((mode, source), source),
                "documents": len(docs), "counts": {k: counts[k] for k in (MATCHED, MISMATCH, NOT_IN_BOOKS)},
                "status_counts": status_counts,
                "import_status": imp.import_status, "total_records": imp.total_records,
                "success_records": imp.success_records, "failed_records": imp.failed_records,
                "accepted_records": imp.success_records, "rejected_records": imp.failed_records,
                "skipped_records": skipped, "manual_mappings_carried": carried_count,
                "replaced_import_id": current.import_id if current is not None else None, "errors": errors,
                "validation_errors": self._validation_errors(parsed), "duplicate_records": self._duplicate_records(parsed),
                "totals": totals, "total_invoice_value": totals["invoice_value"],
                "total_taxable_value": totals["taxable_value"], "total_gst_amount": totals["total_gst"],
                "match_groups": groups,
                "reconciliation_summary": {"documents": len(docs), "status_counts": status_counts, "match_groups": groups,
                                           "itc_claimed": False, "is_demo": demo},
                "warnings": warnings, "demo_notice": DEMO_NOTICE if demo else None}

    def _lock_period(self, period: datetime.date, demo: bool) -> None:
        """Transaction-scoped lock on (return period, mode): concurrent imports of one period run one after the other,
        so the second sees the first as the current import (duplicate file / replace) instead of a constraint error."""
        from sqlalchemy import text
        self.db.execute(text("select pg_advisory_xact_lock(:ns, :key)"),
                        {"ns": IMPORT_LOCK_NAMESPACE, "key": period.year * 100 + period.month + (1_000_000 if demo else 0)})

    @staticmethod
    def _doc_identity(d) -> tuple:
        get = (lambda k: d.get(k)) if isinstance(d, dict) else (lambda k: getattr(d, k))
        return ((get("supplier_gstin") or "").upper(), get("doc_type"), get("doc_key") or norm_doc(get("doc_number")),
                bool(get("is_amendment")))

    def _manual_mappings(self, import_id: int) -> Dict[tuple, dict]:
        rows = self.db.execute(select(Gstr2bEntry).where(Gstr2bEntry.import_id == import_id,
                                                         Gstr2bEntry.mapping_source == MAPPING_MANUAL,
                                                         Gstr2bEntry.matched_invoice_id.is_not(None))).scalars().all()
        return {self._doc_identity(e): {"invoice_id": e.matched_invoice_id, "by": e.mapped_by, "at": e.mapped_at,
                                        "comments": e.mapping_comments} for e in rows}

    @staticmethod
    def _entry(import_id: int, d: dict, r: dict, demo: bool = False) -> Gstr2bEntry:
        return Gstr2bEntry(
            import_id=import_id, is_demo=demo, match_status=r["status"], matched_invoice_id=r["invoice_id"],
            matched_note_id=r["note_id"],
            tax_difference=r["tax_difference"], note=r["note"], field_comparison=r["comparison"],
            mismatch_reasons=r["reasons"] or None, doc_number=d["doc_number"][:60], doc_key=d["doc_key"],
            section=d.get("section"), source_row=d.get("source_row"), irn=d.get("irn"), irn_date=d.get("irn_date"),
            source_type=d.get("source_type"), supplier_return_period=d.get("supplier_return_period"),
            applicable_tax_rate_pct=d.get("applicable_tax_rate_pct"), itc_reversal=bool(d.get("itc_reversal")),
            source_values=_jsonable(d.get("source_values")),
            **{k: d[k] for k in ("supplier_gstin", "supplier_name", "supplier_filed_on", "doc_type", "doc_date",
                                 "taxable_value", "igst", "cgst", "sgst", "cess", "itc_available", "itc_unavailable_reason",
                                 "is_amendment", "original_doc_number", "original_doc_date", "place_of_supply",
                                 "reverse_charge")})

    def _store(self, file_name: str, content: bytes, source) -> Optional[str]:
        kind = {"JSON": "application/json", "XLSX": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
        try:
            from Backend.API_Layer.utils.s3_utils import upload_to_s3
            return upload_to_s3(file_name, content, kind.get(source, "text/csv"), prefix="gstr2b/")["filepath"]
        except Exception:
            logger.exception("GSTR-2B file not stored to S3")
            return None

    def _record_failure(self, file_name, source, digest, period, user_id, message: str, demo: bool = False) -> None:
        """A failed import leaves no entries; its attempt is still part of the history (of its mode)."""
        if period is None:
            logger.info("GSTR-2B import of %s failed before a period was known: %s", file_name, message)
            return
        try:
            imp = Gstr2bImport(return_period=period, financial_year=financial_year_of(period), file_name=(file_name or "")[:255],
                               source_format=source, uploaded_by=str(user_id), is_current=False, file_sha256=digest,
                               import_status=IMPORT_FAILED, errors=[{"document": None, "errors": [message[:1000]]}],
                               is_demo=demo)
            self.db.add(imp)
            self.db.flush()
            self.db.add(AuditLog(table_name="gstr2b_import", record_id=imp.import_id, action="GSTR2B_IMPORT_FAILED",
                                 changed_by=str(user_id), new_values={"period": period.isoformat(), "error": message[:500],
                                                                      "import_mode": _mode_of(demo)}))
            self.db.commit()
        except Exception:
            self.db.rollback()
            logger.exception("Could not record the failed GSTR-2B import")

    # ------------------------------------------------------------------ rematch
    def rematch(self, invoice_id: Optional[int] = None, user_id="SYSTEM", period: Optional[datetime.date] = None) -> int:
        """Re-checks the current imports - all, one period's, or (invoice_id) only those with the invoice's supplier.
        Manual mappings and unchanged Finance reviews are kept. Commits; returns entries changed."""
        if not _table_exists(self.db):
            return 0
        gstin = None
        if invoice_id is not None:
            gstin = self.db.execute(select(InvoiceGst.supplier_gstin).where(InvoiceGst.invoice_id == invoice_id)).scalar()
            if not gstin:
                return 0
        changed = self._rematch(gstin=gstin, period=period.replace(day=1) if period else None)
        if changed:
            self.db.add(AuditLog(table_name="gstr2b_entry", record_id=invoice_id or 0, action="GSTR2B_REMATCHED",
                                 changed_by=str(user_id), new_values={"entries": changed,
                                                                      "period": period.isoformat() if period else None}))
        self.db.commit()
        return changed

    def _rematch(self, gstin: Optional[str] = None, period: Optional[datetime.date] = None,
                 only_import: Optional[int] = None) -> int:
        """Recomputes every current import touched (a whole import at a time, so duplicate mapping is judged
        across all its documents). Entries are read in one query and the books once, for just those documents.
        A Finance review survives only when the outcome is unchanged."""
        stmt = select(Gstr2bImport.import_id).where(Gstr2bImport.is_current.is_(True))
        if only_import is not None:
            stmt = stmt.where(Gstr2bImport.import_id == only_import)
        if period is not None:
            stmt = stmt.where(Gstr2bImport.return_period == period)
        if gstin:
            stmt = stmt.where(Gstr2bImport.import_id.in_(
                select(Gstr2bEntry.import_id).where(Gstr2bEntry.supplier_gstin == gstin.upper())))
        entries = self.db.execute(select(Gstr2bEntry).where(Gstr2bEntry.import_id.in_(stmt))
                                  .order_by(Gstr2bEntry.import_id, Gstr2bEntry.entry_id)).scalars().all()
        if not entries:
            return 0
        by_import: Dict[int, List[Gstr2bEntry]] = {}
        for e in entries:
            by_import.setdefault(e.import_id, []).append(e)
        docs = {e.entry_id: self._entry_doc(e) for e in entries}
        books, tolerance = self._books(docs.values()), self._tolerance()
        changed = 0
        for group in by_import.values():
            for e, r in zip(group, reconcile_documents([docs[e.entry_id] for e in group], books, tolerance)):
                if self._apply_result(e, r):
                    changed += 1
        return changed

    def _apply_result(self, e: Gstr2bEntry, r: dict) -> bool:
        lost_mapping = e.mapping_source == MAPPING_MANUAL and not r.get("manual")
        before = (e.match_status, e.matched_invoice_id, e.matched_note_id, e.tax_difference, e.mismatch_reasons)
        after = (r["status"], r["invoice_id"], r["note_id"], r["tax_difference"], r["reasons"] or None)
        if before == after and not lost_mapping:
            return False
        if e.review_status and before != after:
            self.db.add(Gstr2bReview(entry_id=e.entry_id, decision=REVIEW_CLEARED, match_status=r["status"],
                                     previous_review=e.review_status, reviewed_by="SYSTEM",
                                     remarks="Review cleared - the books or the filing changed since it was reviewed"))
            e.review_status = e.reviewed_by = e.reviewed_at = e.review_remarks = None
        if lost_mapping:  # the mapped invoice is gone or now belongs to another GSTIN
            self.db.add(AuditLog(table_name="gstr2b_entry", record_id=e.entry_id, action="GSTR2B_MAPPING_DROPPED",
                                 changed_by="SYSTEM", old_values={"invoice_id": e.matched_invoice_id, "mapped_by": e.mapped_by}))
            e.mapping_source, e.mapped_by, e.mapped_at, e.mapping_comments = MAPPING_AUTO, None, None, None
        e.match_status, e.matched_invoice_id, e.matched_note_id, e.tax_difference = after[:4]
        e.mismatch_reasons, e.field_comparison, e.note = r["reasons"] or None, r["comparison"], r["note"]
        return True

    @staticmethod
    def _entry_doc(e: Gstr2bEntry) -> dict:
        return {"supplier_gstin": e.supplier_gstin, "doc_type": e.doc_type, "doc_number": e.doc_number,
                "doc_key": e.doc_key or norm_doc(e.doc_number), "doc_date": e.doc_date,
                "is_amendment": bool(e.is_amendment), "original_doc_number": e.original_doc_number,
                "manual_invoice_id": e.matched_invoice_id if e.mapping_source == MAPPING_MANUAL else None,
                **{f: _money(getattr(e, f)) for f in AMOUNT_FIELDS}}

    def _match(self, d: dict, books, tolerance: Decimal):
        """(status, invoice_id, tax difference, note) - kept for existing callers."""
        d = {"doc_key": norm_doc(d["doc_number"]), "doc_date": None, **d}
        r = reconcile_document(d, books, tolerance)
        return r["status"], r["invoice_id"], r["tax_difference"], r["note"]

    # ------------------------------------------------------------------ manual mapping
    def map_entry(self, entry_id: int, invoice_id: Optional[int], comments: str, user_id) -> Dict[str, Any]:
        """Finance maps a GSTR-2B document to an AP invoice (or clears the mapping with invoice_id=None).
        The invoice must be from the same supplier GSTIN, not rejected, and not already mapped to another document
        of the current import; the record is then re-compared field by field (never forced to MATCHED)."""
        require_ready(self.db)
        comments = (comments or "").strip()
        if len(comments) < 5:
            raise ValueError("Comments are required (at least 5 characters) to map a document manually")
        entry = self.db.execute(select(Gstr2bEntry).where(Gstr2bEntry.entry_id == entry_id).with_for_update()).scalars().first()
        if entry is None:
            raise LookupError(f"GSTR-2B record {entry_id} not found")
        imp = self.db.get(Gstr2bImport, entry.import_id)
        if imp is None or not imp.is_current:
            raise ValueError("This record belongs to a replaced import - map the current import of the period")
        if entry.doc_type == "CN":
            raise ValueError("Credit notes are matched to recorded vendor credit notes - record the credit note instead")
        before = {"invoice_id": entry.matched_invoice_id, "mapping_source": entry.mapping_source, "status": entry.match_status}
        if invoice_id is None:
            if entry.mapping_source != MAPPING_MANUAL:
                raise ValueError("This record has no manual mapping to clear")
            entry.mapping_source, entry.mapped_by, entry.mapped_at = MAPPING_AUTO, None, None
            entry.mapping_comments = comments[:1000]
            entry.matched_invoice_id = None
        else:
            from Backend.Data_Access_Layer.models.master import StatusMaster
            row = self.db.execute(select(Invoice, InvoiceGst, StatusMaster.status_code)
                                  .join(InvoiceGst, InvoiceGst.invoice_id == Invoice.invoice_id)
                                  .join(StatusMaster, StatusMaster.status_id == Invoice.status_id, isouter=True)
                                  .where(Invoice.invoice_id == invoice_id)).first()
            if row is None:
                raise LookupError(f"Invoice {invoice_id} not found in the ITC register")
            invoice, gst, status = row
            if (gst.supplier_gstin or "").upper() != entry.supplier_gstin:
                raise ValueError(f"GSTIN mismatch: invoice {invoice.invoice_number} is booked under "
                                 f"{gst.supplier_gstin or 'no GSTIN'}, the supplier filed under {entry.supplier_gstin}")
            if status in DEAD_BOOK_STATUSES:
                raise ValueError(f"Invoice {invoice.invoice_number} is rejected in the books")
            other = self.db.execute(
                select(Gstr2bEntry.entry_id, Gstr2bEntry.doc_number).where(
                    Gstr2bEntry.import_id == entry.import_id, Gstr2bEntry.entry_id != entry.entry_id,
                    Gstr2bEntry.matched_invoice_id == invoice_id, Gstr2bEntry.doc_type.in_(("INV", "DN")))).first()
            if other is not None:
                raise ValueError(f"Invoice {invoice.invoice_number} is already mapped to document {other.doc_number} of "
                                 f"this import (record {other.entry_id}) - clear that mapping first")
            entry.matched_invoice_id = invoice_id
            entry.mapping_source, entry.mapped_by = MAPPING_MANUAL, str(user_id)
            entry.mapped_at, entry.mapping_comments = datetime.datetime.now(datetime.timezone.utc), comments[:1000]
        self.db.flush()
        self._rematch(only_import=entry.import_id)
        self.db.add(AuditLog(table_name="gstr2b_entry", record_id=entry.entry_id,
                             action="GSTR2B_MAPPED" if invoice_id is not None else "GSTR2B_MAPPING_CLEARED",
                             changed_by=str(user_id), old_values=before,
                             new_values={"invoice_id": entry.matched_invoice_id, "status": entry.match_status,
                                         "mapping_source": entry.mapping_source, "comments": comments[:500],
                                         "is_demo": bool(entry.is_demo)}))
        self.db.commit()
        return self.detail(entry.entry_id)

    # ------------------------------------------------------------------ review
    def review(self, entry_id: int, decision: str, remarks: str, user_id) -> Dict[str, Any]:
        require_ready(self.db)
        decision = (decision or "").strip().upper()
        if decision not in (REVIEW_ACCEPTED, REVIEW_ON_HOLD, REVIEW_CLEARED):
            raise ValueError("decision must be ACCEPTED, ON_HOLD or CLEARED")
        remarks = (remarks or "").strip()
        if len(remarks) < 5:
            raise ValueError("Remarks are required (at least 5 characters)")
        entry = self.db.execute(select(Gstr2bEntry).where(Gstr2bEntry.entry_id == entry_id).with_for_update()).scalars().first()
        if entry is None:
            raise LookupError(f"GSTR-2B record {entry_id} not found")
        imp = self.db.get(Gstr2bImport, entry.import_id)
        if imp is None or not imp.is_current:
            raise ValueError("This record belongs to a replaced import - review the current import of the period")
        if decision == REVIEW_ACCEPTED:
            self._require_acceptable(entry)
        if decision == REVIEW_CLEARED and entry.review_status is None:
            raise ValueError("There is no review to clear on this record")
        previous = entry.review_status
        now = datetime.datetime.now(datetime.timezone.utc)
        self.db.add(Gstr2bReview(entry_id=entry.entry_id, decision=decision, remarks=remarks[:1000],
                                 match_status=entry.match_status, previous_review=previous, reviewed_by=str(user_id),
                                 reviewed_at=now))
        if decision == REVIEW_CLEARED:
            entry.review_status = entry.reviewed_by = entry.reviewed_at = entry.review_remarks = None
        else:
            entry.review_status, entry.reviewed_by, entry.reviewed_at = decision, str(user_id), now
            entry.review_remarks = remarks[:1000]
        self.db.add(AuditLog(table_name="gstr2b_entry", record_id=entry.entry_id, action="GSTR2B_REVIEWED",
                             changed_by=str(user_id), old_values={"review_status": previous},
                             new_values={"decision": decision, "match_status": entry.match_status,
                                         "invoice_id": entry.matched_invoice_id, "remarks": remarks[:500],
                                         "is_demo": bool(entry.is_demo)}))
        self.db.commit()
        return self.detail(entry.entry_id)

    def _require_acceptable(self, entry: Gstr2bEntry) -> None:
        """Acceptance reconciles a difference Finance has verified; it never creates credit the supplier
        did not report, and never overrides the portal's 'ITC not available' (that stays enforced)."""
        if entry.match_status in RECONCILED_STATUSES:
            raise ValueError("This record already reconciles - nothing to accept")
        if entry.match_status == POTENTIAL_DUPLICATE:
            raise ValueError("Resolve the duplicate in the books first (reject or correct the extra document), then re-match")
        if entry.match_status in (NOT_IN_BOOKS, REVIEW_REQUIRED) or (entry.matched_invoice_id is None and entry.matched_note_id is None):
            raise ValueError("Nothing in the books is matched to this record - book the document or correct the "
                             "supplier GSTIN first")
        tolerance = self._tolerance()
        if entry.doc_type == "CN":
            from Backend.Data_Access_Layer.models.vendor_note import VendorNote
            note = self.db.get(VendorNote, entry.matched_note_id)
            booked = {h: _money(getattr(note, h, 0)) for h in ("igst", "cgst", "sgst")} if note else {}
            short = [h.upper() for h, v in booked.items() if v + tolerance < _money(getattr(entry, h))]
            if short:
                raise ValueError(f"The books reduce less credit than the supplier's credit note ({', '.join(short)}) - "
                                 "record the full credit note before accepting")
            return
        gst = self.db.get(InvoiceGst, entry.matched_invoice_id)
        if gst is None:
            raise ValueError("The matched invoice has no GST record - sync the ITC register first")
        over = [h.upper() for h in TAX_HEADS if _money(getattr(gst, h)) > _money(getattr(entry, h)) + tolerance]
        if over:
            raise ValueError(f"The books claim more {', '.join(over)} than the supplier reported in GSTR-2B - credit is "
                             "limited to what the supplier filed; ask the supplier to amend or correct the invoice")

    # ------------------------------------------------------------------ used by the ITC register
    def status_by_invoice(self, demo: bool = False) -> Dict[int, str]:
        """invoice -> MATCHED (reconciled and credit available), ITC_UNAVAILABLE (reconciled but GSTR-2B says
        the credit is not available) or MISMATCH (anything else: held). A duplicate or an ON_HOLD review on any
        current record of the invoice holds it. OFFICIAL imports unless demo=True (the demo view only - the ITC
        claim gate always reads the official ones)."""
        rows = self.db.execute(
            select(Gstr2bEntry.matched_invoice_id, Gstr2bEntry.match_status, Gstr2bEntry.review_status,
                   Gstr2bEntry.itc_available, Gstr2bEntry.doc_type)
            .join(Gstr2bImport, Gstr2bImport.import_id == Gstr2bEntry.import_id)
            .where(Gstr2bImport.is_current.is_(True), Gstr2bEntry.matched_invoice_id.is_not(None),
                   Gstr2bEntry.doc_type.in_(("INV", "DN")), *_mode_filter(demo))).all()
        out: Dict[int, str] = {}
        held = set()
        for invoice_id, status, review, itc_available, _doc_type in rows:
            if status == POTENTIAL_DUPLICATE or review == REVIEW_ON_HOLD:
                held.add(invoice_id)
            elif status in RECONCILED_STATUSES or review == REVIEW_ACCEPTED:
                if out.get(invoice_id) != "MATCHED":  # a later re-filing that reconciles wins
                    out[invoice_id] = "MATCHED" if itc_available is not False else "ITC_UNAVAILABLE"
            else:
                out.setdefault(invoice_id, MISMATCH)
        for invoice_id in held:
            out[invoice_id] = MISMATCH
        return out

    def imported_periods(self, demo: bool = False) -> List[datetime.date]:
        return sorted(p for (p,) in self.db.execute(select(Gstr2bImport.return_period).where(
            Gstr2bImport.is_current.is_(True), *_mode_filter(demo))).all())

    # ------------------------------------------------------------------ read models (new API)
    def _current_import(self, period: datetime.date, demo: bool = False) -> Optional[Gstr2bImport]:
        return self.db.execute(select(Gstr2bImport).where(
            Gstr2bImport.return_period == period, Gstr2bImport.is_current.is_(True), *_mode_filter(demo))).scalars().first()

    def import_history(self, period: Optional[datetime.date] = None, financial_year: Optional[str] = None,
                       import_mode: str = MODE_OFFICIAL) -> List[dict]:
        """Imports (current, replaced and failed) of one mode - OFFICIAL by default - or of both (ALL)."""
        require_ready(self.db)
        mode = normalize_mode(import_mode, allow_all=True)
        stmt = select(Gstr2bImport).order_by(Gstr2bImport.return_period.desc(), Gstr2bImport.import_id.desc())
        if mode != IMPORT_MODE_ALL:
            stmt = stmt.where(*_mode_filter(mode == MODE_DEMO))
        if period:
            stmt = stmt.where(Gstr2bImport.return_period == period)
        if financial_year:
            stmt = stmt.where(Gstr2bImport.financial_year == financial_year)
        return [self._import_dict(i) for i in self.db.execute(stmt.limit(200)).scalars()]

    @staticmethod
    def _import_dict(i: Gstr2bImport) -> dict:
        mode = _mode_of(i.is_demo)
        return {"import_id": i.import_id, "return_period": f"{i.return_period:%Y-%m}", "file_name": i.file_name,
                "source_format": i.source_format, "imported_by": i.uploaded_by, "imported_at": i.uploaded_at,
                "is_current": i.is_current, "import_status": i.import_status, "total_records": i.total_records,
                "success_records": i.success_records, "failed_records": i.failed_records,
                "skipped_records": i.skipped_records, "errors": i.errors, "generated_on": i.generated_on,
                "financial_year": i.financial_year or financial_year_of(i.return_period),
                "import_mode": mode, "is_demo": bool(i.is_demo),
                "source_type": SOURCE_TYPES.get((mode, i.source_format), i.source_format)}

    def _books_in_period(self, period: datetime.date) -> List[dict]:
        """Purchase invoices dated in the month that carry GST from a registered supplier (not rejected)."""
        from Backend.Data_Access_Layer.models.master import StatusMaster
        from Backend.Data_Access_Layer.models.vendor import Vendor
        end = (period.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
        rows = self.db.execute(
            select(Invoice, InvoiceGst, Vendor.vendor_name, StatusMaster.status_code)
            .join(InvoiceGst, InvoiceGst.invoice_id == Invoice.invoice_id)
            .join(Vendor, Vendor.vendor_id == Invoice.vendor_id)
            .join(StatusMaster, StatusMaster.status_id == Invoice.status_id, isouter=True)
            .where(Invoice.invoice_date >= period, Invoice.invoice_date <= end, InvoiceGst.supplier_gstin.is_not(None))
            .order_by(Invoice.invoice_date, Invoice.invoice_id)).all()
        return [{"invoice": i, "gst": g, "vendor_name": v, "status": s} for i, g, v, s in rows
                if s not in DEAD_BOOK_STATUSES and (_money(g.igst) + _money(g.cgst) + _money(g.sgst) + _money(g.cess)) > 0]

    @staticmethod
    def _invoice_dict(row: Optional[dict]) -> Optional[dict]:
        if not row:
            return None
        i, g = row["invoice"], row["gst"]
        return {"invoice_id": i.invoice_id, "invoice_number": i.invoice_number, "invoice_date": i.invoice_date,
                "vendor_name": row.get("vendor_name"), "supplier_gstin": g.supplier_gstin, "invoice_status": row.get("status"),
                "taxable_value": g.taxable_value, "igst": g.igst, "cgst": g.cgst, "sgst": g.sgst, "cess": g.cess,
                "gst_total": g.igst + g.cgst + g.sgst + g.cess, "invoice_total": i.net_amount}

    @staticmethod
    def _itc_dict(g: Optional[InvoiceGst], entry: Optional[Gstr2bEntry]) -> dict:
        """ITC eligibility (statutory, from the ITC register) and claim status - independent of reconciliation."""
        return {"itc_eligibility_status": g.itc_eligibility if g else None,
                "itc_eligibility_reason": g.eligibility_reason if g else None,
                "itc_claim_status": g.itc_status if g else None, "claim_period": g.claim_period if g else None,
                "gstr2b_itc_available": entry.itc_available if entry is not None else None,
                "gstr2b_itc_unavailable_reason": entry.itc_unavailable_reason if entry is not None else None,
                "potential_itc": (g.igst + g.cgst + g.sgst + g.cess) if g else None,
                **(itc_review_state(g) if g is not None else {})}

    def _entry_dict(self, e: Gstr2bEntry, books_row: Optional[dict], gst: Optional[InvoiceGst]) -> dict:
        return {
            "match_id": e.entry_id, "import_id": e.import_id,
            "is_demo": bool(e.is_demo), "import_mode": _mode_of(e.is_demo),
            "reconciliation_status": API_STATUS.get(e.match_status, e.match_status), "match_status": e.match_status,
            "match_group": MATCH_GROUP.get(e.match_status),
            "review_status": e.review_status, "reviewed_by": e.reviewed_by, "reviewed_at": e.reviewed_at,
            "review_remarks": e.review_remarks,
            "purchase_invoice_details": self._invoice_dict(books_row),
            "matched_credit_note_id": e.matched_note_id,
            "supplier_gstr2b_details": {
                "supplier_gstin": e.supplier_gstin, "supplier_name": e.supplier_name, "document_type": e.doc_type,
                "document_number": e.doc_number, "normalised_number": e.doc_key, "document_date": e.doc_date,
                "is_amendment": e.is_amendment, "original_document_number": e.original_doc_number,
                "original_document_date": e.original_doc_date, "taxable_value": e.taxable_value, "igst": e.igst,
                "cgst": e.cgst, "sgst": e.sgst, "cess": e.cess, "gst_total": e.igst + e.cgst + e.sgst + e.cess,
                "place_of_supply": e.place_of_supply, "reverse_charge": e.reverse_charge,
                "supplier_filed_on": e.supplier_filed_on, "itc_available": e.itc_available,
                "itc_unavailable_reason": e.itc_unavailable_reason, "itc_reversal": e.itc_reversal,
                "irn": e.irn, "irn_date": e.irn_date, "source_type": e.source_type,
                "supplier_return_period": e.supplier_return_period, "applicable_tax_rate_pct": e.applicable_tax_rate_pct,
                "section": e.section, "source_row": e.source_row},
            "mapping": {"source": e.mapping_source, "mapped_by": e.mapped_by, "mapped_at": e.mapped_at,
                        "comments": e.mapping_comments},
            "field_level_comparison": e.field_comparison, "mismatch_reasons": e.mismatch_reasons or [],
            "tax_difference": e.tax_difference, **self._itc_dict(gst, e),
        }

    def _period_view(self, period: datetime.date, demo: bool = False) -> Dict[str, Any]:
        """One mode's current import of the period against the books - never both modes together."""
        imp = self._current_import(period, demo)
        entries = [] if imp is None else self.db.execute(
            select(Gstr2bEntry).where(Gstr2bEntry.import_id == imp.import_id).order_by(Gstr2bEntry.entry_id)).scalars().all()
        books = self._books_in_period(period)
        linked_ids = {e.matched_invoice_id for e in entries if e.matched_invoice_id}
        extra_ids = linked_ids - {b["invoice"].invoice_id for b in books}
        book_by_id = {b["invoice"].invoice_id: b for b in books}
        if extra_ids:  # a document filed this month for an invoice dated in an earlier month
            from Backend.Data_Access_Layer.models.vendor import Vendor
            from Backend.Data_Access_Layer.models.master import StatusMaster
            for i, g, v, s in self.db.execute(
                    select(Invoice, InvoiceGst, Vendor.vendor_name, StatusMaster.status_code)
                    .join(InvoiceGst, InvoiceGst.invoice_id == Invoice.invoice_id)
                    .join(Vendor, Vendor.vendor_id == Invoice.vendor_id)
                    .join(StatusMaster, StatusMaster.status_id == Invoice.status_id, isouter=True)
                    .where(Invoice.invoice_id.in_(extra_ids))).all():
                book_by_id[i.invoice_id] = {"invoice": i, "gst": g, "vendor_name": v, "status": s}
        # an invoice is "in GSTR-2B" when any current import links it (late filings land in a later month)
        linked_anywhere = set(self.db.execute(
            select(Gstr2bEntry.matched_invoice_id).join(Gstr2bImport, Gstr2bImport.import_id == Gstr2bEntry.import_id)
            .where(Gstr2bImport.is_current.is_(True), Gstr2bEntry.matched_invoice_id.is_not(None),
                   *_mode_filter(demo))).scalars())
        # No GSTR-2B imported for the period yet: its invoices are "not checked", not missing (same as the
        # ITC register, which keeps them claimable until the period's 2B is imported).
        missing = [] if imp is None else [b for b in books if b["invoice"].invoice_id not in linked_anywhere]
        return {"import": imp, "entries": entries, "books": books, "book_by_id": book_by_id, "missing": missing}

    def summary(self, period: datetime.date, import_mode: str = MODE_OFFICIAL) -> Dict[str, Any]:
        """One period's reconciliation figures - of the official import (default) or, labelled, the demo import."""
        require_ready(self.db)
        mode = normalize_mode(import_mode)
        demo = mode == MODE_DEMO
        v = self._period_view(period, demo)
        entries, books, imp = v["entries"], v["books"], v["import"]
        status_by_invoice = self.status_by_invoice(demo)
        count = lambda *statuses: sum(1 for e in entries if e.match_status in statuses)
        sign = lambda e: -1 if e.doc_type == "CN" else 1
        gst_of = lambda x: _money(x.igst) + _money(x.cgst) + _money(x.sgst) + _money(x.cess)
        matched_itc, review_itc = ZERO, ZERO
        counted = set()
        for e in entries:
            row = v["book_by_id"].get(e.matched_invoice_id) if e.doc_type != "CN" else None
            if row is None or e.matched_invoice_id in counted:
                continue
            counted.add(e.matched_invoice_id)
            g = row["gst"]
            claimable = (status_by_invoice.get(e.matched_invoice_id) == "MATCHED" and g.itc_eligibility == "ELIGIBLE"
                         and g.itc_status != "NOT_CLAIMABLE")
            if claimable:
                matched_itc += gst_of(g)
            elif g.itc_eligibility in ("ELIGIBLE", "REVIEW"):
                review_itc += gst_of(g)
        review_itc += sum((gst_of(b["gst"]) for b in v["missing"] if b["gst"].itc_eligibility in ("ELIGIBLE", "REVIEW")), ZERO)
        reviewed = [e for e in entries if e.review_status]
        return {
            "return_period": f"{period:%Y-%m}",
            "import_mode": mode, "is_demo": demo, "demo_notice": DEMO_NOTICE if demo else None,
            "source_type": SOURCE_TYPES.get((mode, imp.source_format), imp.source_format) if imp else None,
            "import_id": imp.import_id if imp else None,
            "import_status": imp.import_status if imp else "NOT_IMPORTED",
            "imported_at": imp.uploaded_at if imp else None, "imported_by": imp.uploaded_by if imp else None,
            "file_name": imp.file_name if imp else None,
            "total_purchase_invoices": len(books),
            "total_gstr2b_records": len(entries),
            "matched_count": count(MATCHED), "amended_count": count(AMENDED),
            "mismatched_count": count(MISMATCH), "credit_note_mismatch_count": count(CREDIT_NOTE_MISMATCH),
            "missing_in_gstr2b_count": len(v["missing"]), "missing_in_books_count": count(NOT_IN_BOOKS),
            "duplicate_count": count(POTENTIAL_DUPLICATE), "review_required_count": count(REVIEW_REQUIRED),
            "accepted_after_review_count": sum(1 for e in reviewed if e.review_status == REVIEW_ACCEPTED),
            "on_hold_count": sum(1 for e in reviewed if e.review_status == REVIEW_ON_HOLD),
            "itc_not_available_in_gstr2b_count": sum(1 for e in entries if e.itc_available is False),
            "total_taxable_value_in_books": sum((_money(b["gst"].taxable_value) for b in books), ZERO),
            "total_taxable_value_in_gstr2b": sum((sign(e) * _money(e.taxable_value) for e in entries), ZERO),
            "total_gst_in_books": sum((gst_of(b["gst"]) for b in books), ZERO),
            "total_gst_in_gstr2b": sum((sign(e) * gst_of(e) for e in entries), ZERO),
            "credit_note_gst_in_gstr2b": sum((gst_of(e) for e in entries if e.doc_type == "CN"), ZERO),
            # reconciled + legally eligible + available in 2B; still only claimed through GSTR-3B (ITC register)
            "matched_eligible_itc": matched_itc,
            "itc_requiring_review": review_itc,
            # monthly summary (purchase invoices of the period): counts + per-component ITC, from persisted rows
            "period": f"{period:%Y-%m}", "display_name": f"Purchase Invoices · {period:%b %Y}",
            "financial_year": financial_year_of(period),
            "total_ap_invoices": len(books), "matched": count(MATCHED, AMENDED),
            "partially_matched": count(PARTIALLY_MATCHED), "mismatched": count(MISMATCH, CREDIT_NOTE_MISMATCH),
            "missing_in_gstr2b": len(v["missing"]), "missing_in_ap": count(NOT_IN_BOOKS),
            "duplicates": count(POTENTIAL_DUPLICATE),
            "pending_review": sum(1 for e in entries if e.match_status not in RECONCILED_STATUSES
                                  and e.review_status != REVIEW_ACCEPTED),
            # the four outcomes (match_group) and what the suppliers filed - invoice value, taxable value, GST apart
            "match_groups": match_group_counts(e.match_status for e in entries),
            "gstr2b_totals": document_totals(entries),
            **self._itc_totals(period, v),
        }

    def _itc_totals(self, period: datetime.date, v: Dict[str, Any]) -> Dict[str, Any]:
        """Eligible / ineligible / pending-review / approved / claimed ITC per component for the period's purchase
        invoices (its books plus invoices of earlier months its GSTR-2B documents were matched to)."""
        from Backend.Business_Layer.services.gst_itc_service import GstItcService
        ids = {b["invoice"].invoice_id for b in v["books"]} | {e.matched_invoice_id for e in v["entries"] if e.matched_invoice_id}
        t = GstItcService(self.db, today=self.today, einvoice_lookup=lambda g: None).period_totals(ids)
        return {"eligible_itc": t["eligible"], "eligible_itc_unconfirmed": t["eligible_unconfirmed"],
                "ineligible_itc": t["ineligible"], "pending_review_itc": t["pending_review"],
                "pending_review_amount": t["pending_review"]["total"],
                "approved_for_gstr3b": t["approved_awaiting_claim"],
                "approved_for_gstr3b_amount": t["approved_awaiting_claim"]["total"],
                "claimed_in_gstr3b": t["claimed"], "claimed_in_gstr3b_amount": t["claimed"]["total"],
                "eligibility_pending_review_count": t["counts"]["pending_review"],
                "approved_for_gstr3b_count": t["counts"]["approved_awaiting_claim"],
                "claimed_in_gstr3b_count": t["counts"]["claimed"]}

    def periods(self, financial_year: Optional[str] = None) -> List[Dict[str, Any]]:
        """Months that have purchase invoices with GST or a GSTR-2B import, newest first, grouped by financial year."""
        require_ready(self.db)
        months = {p.replace(day=1) for (p,) in self.db.execute(
            select(Invoice.invoice_date).join(InvoiceGst, InvoiceGst.invoice_id == Invoice.invoice_id)
            .where(Invoice.invoice_date.is_not(None))).all() if p}
        imports, demo_imports = {}, {}
        for i in self.db.execute(select(Gstr2bImport).where(Gstr2bImport.is_current.is_(True))).scalars():
            (demo_imports if i.is_demo else imports)[i.return_period] = i
            months.add(i.return_period)
        out = []
        for m in sorted(months, reverse=True):
            fy = financial_year_of(m)
            if financial_year and fy != financial_year:
                continue
            imp, demo = imports.get(m), demo_imports.get(m)
            # gstr2b_imported / import_id / import_status describe the OFFICIAL import only
            out.append({"period": f"{m:%Y-%m}", "display_name": f"Purchase Invoices · {m:%b %Y}", "financial_year": fy,
                        "gstr2b_imported": imp is not None, "import_id": imp.import_id if imp else None,
                        "import_status": imp.import_status if imp else "NOT_IMPORTED",
                        "demo_imported": demo is not None, "demo_import_id": demo.import_id if demo else None,
                        "demo_import_status": demo.import_status if demo else "NOT_IMPORTED",
                        "gstr2b_available_from": gstr2b_available_from(m)})
        return out

    def records(self, period: datetime.date, page: int = 1, page_size: int = 50,
                import_mode: str = MODE_OFFICIAL) -> Dict[str, Any]:
        """The documents of the period's current GSTR-2B import (of the mode) as filed (source values, section, row)."""
        require_ready(self.db)
        mode = normalize_mode(import_mode)
        demo = mode == MODE_DEMO
        page, page_size = max(1, int(page)), min(max(1, int(page_size)), 200)
        imp = self._current_import(period, demo)
        if imp is None:
            return {"return_period": f"{period:%Y-%m}", "import_id": None, "import_mode": mode, "is_demo": demo,
                    "items": [], "total": 0, "page": page, "page_size": page_size}
        base = select(Gstr2bEntry).where(Gstr2bEntry.import_id == imp.import_id)
        total = self.db.execute(select(func.count()).select_from(base.subquery())).scalar() or 0
        rows = self.db.execute(base.order_by(Gstr2bEntry.section, Gstr2bEntry.source_row, Gstr2bEntry.entry_id)
                               .offset((page - 1) * page_size).limit(page_size)).scalars().all()
        return {"return_period": f"{period:%Y-%m}", "import_id": imp.import_id, "total": total, "page": page,
                "page_size": page_size, "import_mode": mode, "is_demo": demo,
                "demo_notice": DEMO_NOTICE if demo else None,
                "items": [{"record_id": e.entry_id, "is_demo": bool(e.is_demo),
                           "reconciliation_status": API_STATUS.get(e.match_status, e.match_status),
                           "match_group": MATCH_GROUP.get(e.match_status),
                           "section": e.section, "source_row": e.source_row, "supplier_gstin": e.supplier_gstin,
                           "supplier_name": e.supplier_name, "document_type": e.doc_type, "document_number": e.doc_number,
                           "document_date": e.doc_date, "taxable_value": e.taxable_value, "igst": e.igst, "cgst": e.cgst,
                           "sgst": e.sgst, "cess": e.cess, "itc_available": e.itc_available,
                           "itc_unavailable_reason": e.itc_unavailable_reason, "itc_reversal": e.itc_reversal,
                           "irn": e.irn, "source_type": e.source_type, "source_values": e.source_values} for e in rows]}

    EXPORT_COLUMNS = [
        ("reconciliation_status", "Status"), ("supplier_gstin", "Supplier GSTIN"), ("supplier_name", "Supplier"),
        ("document_type", "Doc type"), ("document_number", "2B document no."), ("document_date", "2B date"),
        ("gstr2b_taxable", "2B taxable"), ("gstr2b_igst", "2B IGST"), ("gstr2b_cgst", "2B CGST"),
        ("gstr2b_sgst", "2B SGST"), ("gstr2b_cess", "2B cess"), ("invoice_number", "AP invoice no."),
        ("invoice_date", "AP date"), ("books_taxable", "AP taxable"), ("books_igst", "AP IGST"),
        ("books_cgst", "AP CGST"), ("books_sgst", "AP SGST"), ("books_cess", "AP cess"),
        ("tax_difference", "Tax difference"), ("mismatch_reasons", "Reasons"), ("review_status", "Review"),
        ("itc_eligibility", "ITC eligibility"), ("itc_approval", "GSTR-3B approval"), ("itc_claim_status", "ITC claim"),
    ]

    def export(self, period: datetime.date, status: Optional[str] = None, search: Optional[str] = None,
               fmt: str = "xlsx", import_mode: str = MODE_OFFICIAL) -> Tuple[bytes, str, str]:
        """(content, media type, file name) - the same rows as GET /matches, unpaged. A demo export says so in its
        file name, its sheet title and a leading 'Data source' column on every row."""
        fmt = (fmt or "xlsx").lower()
        if fmt not in ("xlsx", "csv"):
            raise ValueError("format must be xlsx or csv")
        demo = normalize_mode(import_mode) == MODE_DEMO
        rows = []
        for i in self._match_items(period, status, search, demo):
            inv, src = i["purchase_invoice_details"] or {}, i["supplier_gstr2b_details"] or {}
            rows.append({
                "reconciliation_status": i["reconciliation_status"], "supplier_gstin": src.get("supplier_gstin") or inv.get("supplier_gstin"),
                "supplier_name": src.get("supplier_name") or inv.get("vendor_name"), "document_type": src.get("document_type"),
                "document_number": src.get("document_number"), "document_date": src.get("document_date"),
                **{f"gstr2b_{k}": src.get(k) for k in ("igst", "cgst", "sgst", "cess")}, "gstr2b_taxable": src.get("taxable_value"),
                "invoice_number": inv.get("invoice_number"), "invoice_date": inv.get("invoice_date"),
                "books_taxable": inv.get("taxable_value"), **{f"books_{k}": inv.get(k) for k in ("igst", "cgst", "sgst", "cess")},
                "tax_difference": i.get("tax_difference"), "mismatch_reasons": "; ".join(i.get("mismatch_reasons") or []),
                "review_status": i.get("review_status"), "itc_eligibility": i.get("itc_eligibility_status"),
                "itc_approval": i.get("itc_approval_status"), "itc_claim_status": i.get("itc_claim_status")})
        columns = ([("data_source", "Data source")] if demo else []) + self.EXPORT_COLUMNS
        for r in rows:
            r["data_source"] = "DEMO - not a supplier filing" if demo else None
        name = f"gstr2b_{'DEMO_' if demo else ''}reconciliation_{period:%Y_%m}.{fmt}"
        if fmt == "csv":
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow([label for _k, label in columns])
            for r in rows:
                writer.writerow(["" if r.get(k) is None else r.get(k) for k, _l in columns])
            return buffer.getvalue().encode("utf-8-sig"), "text/csv", name
        from openpyxl import Workbook
        from openpyxl.styles import Font
        book = Workbook()
        sheet = book.active
        sheet.title = f"{'DEMO ' if demo else ''}GSTR-2B {period:%b %Y}"
        sheet.append([label for _k, label in columns])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for r in rows:
            sheet.append([float(v) if isinstance(v, Decimal) else v for v in (r.get(k) for k, _l in columns)])
        out = io.BytesIO()
        book.save(out)
        return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", name

    def matches(self, period: datetime.date, status: Optional[str] = None, search: Optional[str] = None,
                page: int = 1, page_size: int = 50, import_mode: str = MODE_OFFICIAL,
                match_group: Optional[str] = None) -> Dict[str, Any]:
        mode = normalize_mode(import_mode)
        demo = mode == MODE_DEMO
        page = max(1, int(page))
        page_size = min(max(1, int(page_size)), 200)
        items = self._match_items(period, status, search, demo)
        if match_group:
            group = match_group.strip().upper()
            if group not in MATCH_GROUPS:
                raise ValueError(f"match_group must be one of {', '.join(MATCH_GROUPS)}")
            items = [i for i in items if i.get("match_group") == group]
        start = (page - 1) * page_size
        return {"return_period": f"{period:%Y-%m}", "items": items[start:start + page_size], "total": len(items),
                "page": page, "page_size": page_size, "import_mode": mode, "is_demo": demo,
                "demo_notice": DEMO_NOTICE if demo else None}

    def _match_items(self, period: datetime.date, status: Optional[str] = None, search: Optional[str] = None,
                     demo: bool = False) -> List[dict]:
        require_ready(self.db)
        wanted = None
        if status:
            wanted = {STATUS_ALIASES.get(s.strip().upper(), s.strip().upper()) for s in status.split(",") if s.strip()}
            bad = wanted - set(API_STATUSES)
            if bad:
                raise ValueError(f"Unknown status {', '.join(sorted(bad))} - use one of {', '.join(API_STATUSES)}")
        v = self._period_view(period, demo)
        gst_rows = {b["invoice"].invoice_id: b["gst"] for b in v["book_by_id"].values()}
        items = [self._entry_dict(e, v["book_by_id"].get(e.matched_invoice_id) if e.doc_type != "CN" else None,
                                  gst_rows.get(e.matched_invoice_id) if e.doc_type != "CN" else None) for e in v["entries"]]
        items += [{"match_id": None, "import_id": v["import"].import_id if v["import"] else None,
                   "is_demo": demo, "import_mode": _mode_of(demo),
                   "reconciliation_status": MISSING_IN_GSTR2B, "match_status": None, "match_group": None,
                   "review_status": None,
                   "purchase_invoice_details": self._invoice_dict(b), "supplier_gstr2b_details": None,
                   "field_level_comparison": None,
                   "mismatch_reasons": ["Not in the supplier's GSTR-2B yet - credit cannot be claimed until the "
                                        "supplier files it (s.16(2)(aa))"],
                   "tax_difference": None, **self._itc_dict(b["gst"], None)} for b in v["missing"]]
        if wanted:
            items = [i for i in items if i["reconciliation_status"] in wanted]
        if search and search.strip():
            needle = search.strip().lower()

            def hay(i):
                inv, src = i["purchase_invoice_details"] or {}, i["supplier_gstr2b_details"] or {}
                return " ".join(str(x or "") for x in (inv.get("invoice_number"), inv.get("vendor_name"), inv.get("supplier_gstin"),
                                                      src.get("document_number"), src.get("supplier_name"),
                                                      src.get("supplier_gstin"))).lower()
            items = [i for i in items if needle in hay(i)]
        return items

    def detail(self, entry_id: int) -> Dict[str, Any]:
        require_ready(self.db)
        e = self.db.get(Gstr2bEntry, entry_id)
        if e is None:
            raise LookupError(f"GSTR-2B record {entry_id} not found")
        imp = self.db.get(Gstr2bImport, e.import_id)
        row, gst = None, None
        if e.matched_invoice_id and e.doc_type != "CN":
            from Backend.Data_Access_Layer.models.vendor import Vendor
            from Backend.Data_Access_Layer.models.master import StatusMaster
            found = self.db.execute(
                select(Invoice, InvoiceGst, Vendor.vendor_name, StatusMaster.status_code)
                .join(InvoiceGst, InvoiceGst.invoice_id == Invoice.invoice_id)
                .join(Vendor, Vendor.vendor_id == Invoice.vendor_id)
                .join(StatusMaster, StatusMaster.status_id == Invoice.status_id, isouter=True)
                .where(Invoice.invoice_id == e.matched_invoice_id)).first()
            if found:
                row = {"invoice": found[0], "gst": found[1], "vendor_name": found[2], "status": found[3]}
                gst = found[1]
        history = self.db.execute(select(Gstr2bReview).where(Gstr2bReview.entry_id == entry_id)
                                  .order_by(Gstr2bReview.review_id)).scalars().all()
        out = self._entry_dict(e, row, gst)
        out.update(
            demo_notice=DEMO_NOTICE if e.is_demo else None,
            return_period=f"{imp.return_period:%Y-%m}" if imp else None, import_is_current=bool(imp and imp.is_current),
            review_history=[{"decision": h.decision, "remarks": h.remarks, "match_status": API_STATUS.get(h.match_status, h.match_status),
                             "previous_review": h.previous_review, "reviewed_by": h.reviewed_by, "reviewed_at": h.reviewed_at}
                            for h in history])
        return out

    # ------------------------------------------------------------------ legacy views (GET /apm/gst/gstr2b)
    def reconciliation(self, period: Optional[datetime.date] = None) -> Dict[str, Any]:
        if not _table_exists(self.db):  # before the migration: same answer as "nothing imported yet"
            return {"imports": [], "period": None, "entries": [], "missing_in_2b": [], "counts": {}}
        imports = self.db.execute(select(Gstr2bImport).where(Gstr2bImport.is_current.is_(True), *_mode_filter(False))
                                  .order_by(Gstr2bImport.return_period.desc())).scalars().all()
        if not imports:
            return {"imports": [], "period": None, "entries": [], "missing_in_2b": [], "counts": {}}
        chosen = next((i for i in imports if period and i.return_period == period.replace(day=1)), imports[0])
        entries = self.db.execute(select(Gstr2bEntry).where(Gstr2bEntry.import_id == chosen.import_id)
                                  .order_by(Gstr2bEntry.match_status, Gstr2bEntry.supplier_gstin)).scalars().all()
        numbers = dict(self.db.execute(select(Invoice.invoice_id, Invoice.invoice_number)).all())
        itc = dict(self.db.execute(select(InvoiceGst.invoice_id, InvoiceGst.itc_status)).all())
        counts = {MATCHED: 0, MISMATCH: 0, NOT_IN_BOOKS: 0}
        for e in entries:
            counts[e.match_status] = counts.get(e.match_status, 0) + 1
        missing = self.missing_in_2b(chosen.return_period)
        counts["MISSING_IN_2B"] = len(missing)
        return {
            "imports": [{"import_id": i.import_id, "period": i.return_period, "file_name": i.file_name, "uploaded_at": i.uploaded_at}
                        for i in imports],
            "period": chosen.return_period, "import_id": chosen.import_id, "file_name": chosen.file_name,
            "generated_on": chosen.generated_on, "counts": counts,
            "entries": [{"entry_id": e.entry_id, "supplier_gstin": e.supplier_gstin, "supplier_name": e.supplier_name,
                         "doc_type": e.doc_type, "doc_number": e.doc_number, "doc_date": e.doc_date,
                         "taxable_value": e.taxable_value, "tax": e.igst + e.cgst + e.sgst + e.cess, "match_status": e.match_status,
                         "matched_invoice_id": e.matched_invoice_id, "matched_invoice_number": numbers.get(e.matched_invoice_id),
                         "itc_status": itc.get(e.matched_invoice_id),
                         "tax_difference": e.tax_difference, "note": e.note, "itc_available": e.itc_available,
                         "itc_unavailable_reason": e.itc_unavailable_reason} for e in entries],
            "missing_in_2b": missing,
        }

    def missing_in_2b(self, period: datetime.date) -> List[dict]:
        """Invoices dated from the first imported period up to this one, with GST credit to take but no
        matching GSTR-2B entry in any import (a supplier filing late shows up in a later month's 2B)."""
        from Backend.Data_Access_Layer.models.vendor import Vendor
        end = (period.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
        periods = self.imported_periods()
        start = periods[0] if periods else period
        matched = set(self.status_by_invoice())
        rows = self.db.execute(select(Invoice.invoice_id, Invoice.invoice_number, Invoice.invoice_date, Vendor.vendor_name,
                                      InvoiceGst.supplier_gstin, InvoiceGst.cgst, InvoiceGst.sgst, InvoiceGst.igst, InvoiceGst.cess,
                                      InvoiceGst.itc_status)
                               .join(InvoiceGst, InvoiceGst.invoice_id == Invoice.invoice_id)
                               .join(Vendor, Vendor.vendor_id == Invoice.vendor_id)
                               .where(Invoice.invoice_date >= start, Invoice.invoice_date <= end,
                                      InvoiceGst.itc_eligibility == "ELIGIBLE",
                                      InvoiceGst.itc_status.in_(("PENDING", "CLAIMED")))).all()
        return [{"invoice_id": r.invoice_id, "invoice_number": r.invoice_number, "invoice_date": r.invoice_date,
                 "vendor_name": r.vendor_name, "supplier_gstin": r.supplier_gstin, "itc_status": r.itc_status,
                 "itc": _money(r.cgst) + _money(r.sgst) + _money(r.igst) + _money(r.cess)}
                for r in rows if r.invoice_id not in matched]

    def attention(self) -> Dict[str, int]:
        data = self.reconciliation()
        c = data.get("counts") or {}
        return {"period": data.get("period"), "mismatch": c.get(MISMATCH, 0), "not_in_books": c.get(NOT_IN_BOOKS, 0),
                "missing_in_2b": c.get("MISSING_IN_2B", 0)}
