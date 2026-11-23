# Backend/Business_Layer/utils/gstr2b_excel.py
"""Reads GSTR-2B Excel workbooks into raw rows for gstr2b_service, which turns them into the same document
records as the JSON parser (gstr2b_service.parse_gstr2b_json), so matching, validation and persistence are shared.

Two layouts, one per import mode - never mixed, never guessed across modes:

OFFICIAL - the GST portal's GSTR-2B Excel download (read_workbook). Document sheets B2B, B2BA, B2B-CDNR and
  B2B-CDNRA (names compared case-, space- and separator-insensitively; "(ITC Reversal)" variants re-list documents
  of the main sheets). Any other sheet with the portal header - ISD / IMPG / IMPGSEZ / ECO, or B2B variants such as
  "B2B (Rejected)" - is reported as not reconciled, never turned into records. Each sheet has a few title lines,
  then a two-row header - a group row ("Invoice details", "Tax Amount", "Original details", ...) over a sub row
  ("Invoice number", "Integrated Tax(₹)", ...); single-row headers are handled too. The header row is the one
  carrying "GSTIN of supplier"; columns are found by their header text (line breaks / extra spaces / ₹ ignored),
  never by position, so column order may vary.

DEMO - the AP demo Excel template (read_demo_workbook): one worksheet named "B2B" whose header row carries the
  DEMO_COLUMNS headers (Supplier GSTIN, Supplier Name, Document Type, ...). For demonstrations and testing only -
  gstr2b_service marks every record and the batch as DEMO.

A workbook in the other mode's layout is refused with an error that names the mode to use.

AUTO (detect_layout) - the import mode of an .xlsx is identified from its structure alone, never from the file name:
  a worksheet carrying the portal header ('GSTIN of supplier') makes it OFFICIAL; a worksheet carrying the demo
  template header ('Supplier GSTIN' with the other demo columns) makes it DEMO. A workbook with both layouts, or with
  neither, is refused - an arbitrary workbook is never treated as an official GSTR-2B. The chosen mode's reader then
  validates the workbook exactly as when the mode is given explicitly.
"""
from __future__ import annotations

import datetime
import io
import re
from typing import Any, Dict, List, Optional, Tuple

DOC_SHEET_RE = re.compile(r"^B2B", re.I)  # kept for existing importers: "looks like a B2B document sheet"
SUPPORTED_SHEETS = ("B2B", "B2BA", "B2B-CDNR", "B2B-CDNRA")
# B2B / B2BA / B2B-CDNR / B2B-CDNRA, optionally "(ITC Reversal)"; matched on sheet_key() (upper case, no spaces)
_SHEET_RE = re.compile(r"^(?P<base>B2B-?CDNRA|B2B-?CDNR|B2BA|B2B)(?P<reversal>-?\(?-?ITC-?REVERSAL\)?)?$")
OTHER_DOC_SHEETS = ("ISD", "ISDA", "IMPG", "IMPGSEZ", "ECO", "ECOA")
HEADER_SCAN_ROWS = 20
PORTAL_HEADER = "gstin of supplier"

DEMO_SHEET = "B2B"
# (API field, template header, required) - the AP demo template, in its column order
DEMO_COLUMNS: List[Tuple[str, str, bool]] = [
    ("supplier_gstin", "Supplier GSTIN", True),
    ("supplier_name", "Supplier Name", False),
    ("document_type", "Document Type", False),
    ("document_number", "Document Number", True),
    ("document_date", "Document Date", True),
    ("taxable_value", "Taxable Value", True),
    ("igst_amount", "IGST", True),
    ("cgst_amount", "CGST", True),
    ("sgst_amount", "SGST", True),
    ("cess_amount", "Cess", False),
    ("itc_available", "ITC Available", False),
    ("itc_reason", "Reason", False),
]
DEMO_HEADERS = [label for _f, label, _r in DEMO_COLUMNS]

PORTAL_LAYOUT_HELP = ("the GST portal's GSTR-2B Excel (Returns Dashboard > GSTR-2B > Download): sheets B2B, B2BA, "
                      "B2B-CDNR or B2B-CDNRA with the header 'GSTIN of supplier'")
DEMO_LAYOUT_HELP = f"one worksheet named 'B2B' with the columns {', '.join(DEMO_HEADERS)}"


def _norm(value) -> str:
    text = str(value or "").replace("\n", " ").replace("₹", "").replace("(Rs)", "")
    return re.sub(r"\s+", " ", re.sub(r"[()\[\]]", " ", text)).strip().lower()


def _demo_norm(value) -> str:
    """Demo headers compare like _norm, with '_' as a space (the API field names are accepted as headers too)."""
    return re.sub(r"\s+", " ", _norm(value).replace("_", " ")).strip()


def sheet_key(name) -> str:
    """'B2B - CDNR', 'b2b_cdnr', 'B2B–CDNR' -> 'B2B-CDNR' (upper case, no whitespace, '-' as the separator)."""
    text = re.sub(r"\s+", "", str(name or "")).upper()
    return re.sub(r"[_‐-―]", "-", text)


def classify_sheet(name) -> Optional[Dict[str, Any]]:
    """A supported GSTR-2B document sheet -> {section, kind, amendment, reversal}; anything else -> None."""
    match = _SHEET_RE.match(sheet_key(name))
    if not match:
        return None
    base = match.group("base")
    section = base if "-" in base or "CDNR" not in base else base.replace("B2BCDNR", "B2B-CDNR")
    return {"section": section, "kind": "NOTE" if "CDNR" in section else "INVOICE",
            "amendment": section in ("B2BA", "B2B-CDNRA"), "reversal": bool(match.group("reversal"))}


def _looks_like_document_sheet(name) -> bool:
    key = sheet_key(name)
    return key.startswith("B2B") or any(key.startswith(o) for o in OTHER_DOC_SHEETS)


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime.datetime):
        return value.strftime("%d-%m-%Y")
    if isinstance(value, datetime.date):
        return value.strftime("%d-%m-%Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


# (field, predicate on "group|sub" header text) - first match wins, in this order
_FIELDS: List[Tuple[str, Any]] = [
    ("gstin", lambda h: "gstin of supplier" in h),
    ("trade_name", lambda h: "trade" in h and "name" in h),
    ("orig_number", lambda h: "original" in h and ("invoice number" in h or "note number" in h)),
    ("orig_date", lambda h: "original" in h and ("invoice date" in h or "note date" in h)),
    ("orig_type", lambda h: "original" in h and "note type" in h),
    ("irn_date", lambda h: h.endswith("irn date") or "|irn date" in h),
    ("irn", lambda h: h.split("|")[-1].strip() == "irn"),
    ("number", lambda h: "invoice number" in h or "note number" in h or "document number" in h),
    ("note_type", lambda h: "note type" in h),
    ("note_supply_type", lambda h: "note supply type" in h),
    ("invoice_type", lambda h: "invoice type" in h),
    ("date", lambda h: "invoice date" in h or "note date" in h or "document date" in h),
    ("value", lambda h: "invoice value" in h or "note value" in h),
    ("pos", lambda h: "place of supply" in h),
    ("reverse_charge", lambda h: "reverse charge" in h),
    ("rate_pct", lambda h: "applicable %" in h or "applicable percent" in h),
    ("taxable", lambda h: "taxable value" in h),
    ("igst", lambda h: "integrated tax" in h),
    ("cgst", lambda h: "central tax" in h),
    ("sgst", lambda h: "state/ut tax" in h or "state tax" in h),
    ("cess", lambda h: h.split("|")[-1].strip().startswith("cess")),
    ("filing_date", lambda h: "filing date" in h),
    ("supplier_period", lambda h: "period" in h and "gstr" in h),
    ("itc_availability", lambda h: "itc availability" in h or "itc available" in h),
    ("reason", lambda h: h.split("|")[-1].strip() == "reason" or "reason" in h.split("|")[-1]),
    ("source", lambda h: h.split("|")[-1].strip() == "source"),
]
MANDATORY = ("gstin", "number", "date", "taxable")
_GSTIN_LIKE = re.compile(r"[0-9]{2}[A-Z0-9]{13}")


def _load(content: bytes, hint: str) -> List[Tuple[str, List[tuple]]]:
    """[(sheet name, rows)] - every row from row 1, so list index + 1 is the Excel row number."""
    try:
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # zip / xml errors from a file that is not a real .xlsx
        raise ValueError(f"This is not a readable Excel workbook (.xlsx) - {hint}") from exc
    try:
        out = []
        for ws in workbook.worksheets:
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()  # some exporters write a wrong <dimension> that would truncate the rows
            out.append((ws.title.strip(), [tuple(r) for r in ws.iter_rows(min_row=1, values_only=True)]))
        return out
    finally:
        workbook.close()


def _find_header(rows: List[tuple]) -> Optional[int]:
    for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        if any(PORTAL_HEADER in _norm(v) for v in row):
            return i
    return None


def _find_demo_header(rows: List[tuple]) -> Optional[int]:
    for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        texts = {_demo_norm(v) for v in row}
        if "supplier gstin" in texts and "document number" in texts:
            return i
    return None


def _is_sub_header(sub: Optional[tuple]) -> bool:
    """The row under the portal header is a second header row when it holds only text labels that name a GSTR-2B
    column - a data row always has a GSTIN, a number or a date (even when its GSTIN is malformed)."""
    if sub is None:
        return False
    texts = [_norm(v) for v in sub if v not in (None, "")]
    if not texts or any(not isinstance(v, str) for v in sub if v not in (None, "")):
        return False
    if any(_GSTIN_LIKE.fullmatch(_cell_text(v).upper()) for v in sub):
        return False
    return any(test(t) for t in texts for _f, test in _FIELDS)


def _columns(group: tuple, sub: Optional[tuple]) -> Dict[int, str]:
    """column index -> 'group|sub' header text (group carried across a horizontally merged group)."""
    out, current = {}, None
    width = max(len(group), len(sub or ()))
    for j in range(width):
        g = _norm(group[j]) if j < len(group) else ""
        s = _norm(sub[j]) if sub is not None and j < len(sub) else ""
        if g:
            current = g
        if s:
            out[j] = f"{current or ''}|{s}"
        elif g:
            out[j] = g
            current = g if not s else current
    return out


def _map_fields(headers: Dict[int, str]) -> Dict[str, int]:
    mapped: Dict[str, int] = {}
    for j in sorted(headers):
        h = headers[j]
        for field, test in _FIELDS:
            if field not in mapped and test(h):
                mapped[field] = j
                break
    return mapped


def _yes_no(value: str) -> Optional[str]:
    v = (value or "").strip().upper()
    return "Y" if v in ("Y", "YES") else "N" if v in ("N", "NO") else (v or None)


def _has_data(rows: List[tuple]) -> bool:
    return any(any(v not in (None, "") for v in row) for row in rows)


def _sheet_list(names: List[str]) -> str:
    return ", ".join(f"'{n}'" for n in names) or "none"


def read_workbook(content: bytes) -> Dict[str, Any]:
    """OFFICIAL layout. {sheets: [{name, section, canonical_section, kind, amendment, reversal, header_row, rows}],
    skipped_sections, errors}. Each row: {"row": excel row number, "fields": {field: text}, "source": {header: text}}
    - nothing parsed yet."""
    loaded = _load(content, "download GSTR-2B as Excel from the GST portal")
    sheets, skipped, errors, demo_layout = [], [], [], []
    for name, rows in loaded:
        h = _find_header(rows)
        if h is None:
            if _find_demo_header(rows) is not None:
                demo_layout.append(name)
            continue  # Read me / ITC summary sheets
        info = classify_sheet(name)
        if info is None:
            # ISD / IMPG / ..., or a B2B variant this importer does not reconcile (e.g. "B2B (Rejected)"):
            # reported, never converted into records
            if _looks_like_document_sheet(name) and _has_data(rows[h + 1:]):
                skipped.append(name)
            continue
        sub = rows[h + 1] if h + 1 < len(rows) else None
        sub_is_header = _is_sub_header(sub)
        headers = _columns(rows[h], sub if sub_is_header else None)
        fields = _map_fields(headers)
        missing = [f for f in MANDATORY if f not in fields]
        if not any(t in fields for t in ("igst", "cgst", "sgst", "cess")):
            missing.append("tax amount columns (Integrated / Central / State/UT tax, Cess)")
        if missing:
            errors.append({"section": name, "document": None,
                           "errors": [f"sheet '{name}' is missing column(s): {', '.join(missing)}"]})
            continue
        start = h + (2 if sub_is_header else 1)
        data = []
        for offset, row in enumerate(rows[start:], start=start + 1):
            values = {f: _cell_text(row[j]) if j < len(row) else "" for f, j in fields.items()}
            source = {headers[j]: _cell_text(row[j]) for j in headers if j < len(row) and row[j] not in (None, "")}
            data.append({"row": offset, "fields": values, "source": source})
        sheets.append({"name": name, "section": name, "canonical_section": info["section"], "kind": info["kind"],
                       "amendment": info["amendment"], "reversal": info["reversal"], "header_row": h + 1, "rows": data})
    if not sheets and not errors:
        names = [n for n, _r in loaded]
        if demo_layout:
            raise ValueError(
                f"This workbook is in the AP demo template layout (sheet {_sheet_list(demo_layout)} has demo template "
                "columns such as 'Supplier GSTIN' and 'Document Number'), not a GSTR-2B downloaded from the GST portal. Choose the "
                "'Demo Excel Template' import mode to import it as demo data (kept apart from official GSTR-2B data, "
                f"never used for ITC). For official reconciliation upload {PORTAL_LAYOUT_HELP}.")
        unsupported = f"; not reconciled: {_sheet_list(skipped)}" if skipped else ""
        raise ValueError(f"No B2B / B2BA / B2B-CDNR / B2B-CDNRA sheet with the GSTR-2B header ('GSTIN of supplier') "
                         f"was found (sheets in the file: {_sheet_list(names)}{unsupported}) - download GSTR-2B as "
                         "Excel from the GST portal")
    return {"sheets": sheets, "skipped_sections": skipped, "errors": errors}


DEMO_SIGNATURE_MIN = 3  # 'Supplier GSTIN' plus at least two more demo template headers on one row


def _demo_signature(rows: List[tuple]) -> bool:
    """A row (within the first HEADER_SCAN_ROWS) that is the demo template header: 'Supplier GSTIN' and at least
    two more of its columns. Looser than _find_demo_header on purpose, so a demo file missing a required column is
    still recognised as the demo template and gets the demo reader's 'missing required column(s)' message."""
    known = {_demo_norm(label) for label in DEMO_HEADERS}
    for row in rows[:HEADER_SCAN_ROWS]:
        texts = {_demo_norm(v) for v in row if v not in (None, "")}
        if "supplier gstin" in texts and len(texts & known) >= DEMO_SIGNATURE_MIN:
            return True
    return False


def detect_layout(content: bytes) -> str:
    """OFFICIAL or DEMO for an .xlsx, from its worksheets and header rows only (never the file name). Raises
    ValueError for a workbook that has both layouts or neither - it is never assumed to be an official GSTR-2B."""
    loaded = _load(content, f"upload {PORTAL_LAYOUT_HELP}, or the AP demo template ({DEMO_LAYOUT_HELP})")
    portal = [n for n, rows in loaded if _find_header(rows) is not None]
    demo = [n for n, rows in loaded if _demo_signature(rows)]
    if portal and demo:
        raise ValueError(f"This workbook mixes two layouts - the GST portal GSTR-2B header on sheet {_sheet_list(portal)} "
                         f"and the AP demo template header on sheet {_sheet_list(demo)}. Official and demo data are "
                         "never imported together: upload them as separate files")
    if portal:
        return "OFFICIAL"
    if demo:
        return "DEMO"
    raise ValueError(f"Unsupported Excel format: no worksheet has the GSTR-2B header ('GSTIN of supplier') or the AP "
                     f"demo template header ('Supplier GSTIN', 'Document Number', ...) - sheets in the file: "
                     f"{_sheet_list([n for n, _r in loaded])}. Upload {PORTAL_LAYOUT_HELP}; or the AP demo template: "
                     f"{DEMO_LAYOUT_HELP}")


def read_demo_workbook(content: bytes) -> Dict[str, Any]:
    """DEMO layout (the AP demo template). {sheet, header_row, columns: {field: header}, ignored_columns, rows}; each
    row as in read_workbook with API field names (supplier_gstin, document_number, ...). Raises ValueError, naming
    what is wrong, for a workbook that is not the demo template."""
    loaded = _load(content, f"the AP demo template is an .xlsx workbook with {DEMO_LAYOUT_HELP}")
    names = [n for n, _r in loaded]
    portal = any(_find_header(rows) is not None for _n, rows in loaded)
    b2b = [(n, rows) for n, rows in loaded if sheet_key(n) == DEMO_SHEET]
    if not b2b:
        elsewhere = [n for n, rows in loaded if _find_demo_header(rows) is not None]
        if elsewhere:
            raise ValueError(f"The demo template columns are on sheet {_sheet_list(elsewhere)}, but the AP demo template "
                             f"expects them on a worksheet named 'B2B' - rename the sheet to B2B and import again")
        if portal:
            raise ValueError(_portal_in_demo_mode())
        raise ValueError(f"No worksheet named 'B2B' was found (sheets in the file: {_sheet_list(names)}) - the AP demo "
                         f"template is {DEMO_LAYOUT_HELP}")
    name, rows = b2b[0]
    h = _find_demo_header(rows)
    if h is None:
        if portal:
            raise ValueError(_portal_in_demo_mode())
        if not _has_data(rows):
            raise ValueError(f"Sheet '{name}' is empty - the AP demo template is {DEMO_LAYOUT_HELP}")
        raise ValueError(f"Sheet '{name}' has no demo template header row (it needs at least 'Supplier GSTIN' and "
                         f"'Document Number') - the AP demo template is {DEMO_LAYOUT_HELP}")
    header = rows[h]
    texts = {j: _demo_norm(v) for j, v in enumerate(header) if _demo_norm(v)}
    mapping: Dict[str, int] = {}
    repeated, missing = [], []
    for field, label, required in DEMO_COLUMNS:
        accepted = {_demo_norm(label), field.replace("_", " ")}
        columns = [j for j, t in texts.items() if t in accepted]
        if len(columns) > 1:
            repeated.append(label)
        if columns:
            mapping[field] = columns[0]
        elif required:
            missing.append(label)
    problems = []
    if missing:
        problems.append(f"missing required column(s): {', '.join(missing)}")
    if repeated:
        problems.append(f"column(s) appearing more than once: {', '.join(repeated)}")
    if problems:
        raise ValueError(f"Sheet '{name}' (header on row {h + 1}) is {' and '.join(problems)} - the AP demo template "
                         f"columns are {', '.join(DEMO_HEADERS)}")
    used = set(mapping.values())
    ignored = [str(header[j]).strip() for j in sorted(texts) if j not in used]
    data = []
    for offset, row in enumerate(rows[h + 1:], start=h + 2):
        values = {f: _cell_text(row[j]) if j < len(row) else "" for f, j in mapping.items()}
        source = {str(header[j]).strip(): _cell_text(row[j]) for j in texts if j < len(row) and row[j] not in (None, "")}
        data.append({"row": offset, "fields": values, "source": source})
    if all(is_blank_or_total(r["fields"]) for r in data):
        raise ValueError(f"Sheet '{name}' has the demo template columns but no records - add at least one document row")
    labels = {f: label for f, label, _r in DEMO_COLUMNS}
    return {"sheet": name, "header_row": h + 1, "columns": {f: labels[f] for f in mapping}, "ignored_columns": ignored,
            "rows": data}


def _portal_in_demo_mode() -> str:
    return ("This workbook is in the GST portal GSTR-2B layout ('GSTIN of supplier' header). Choose the 'Official GST "
            "Portal Excel' import mode for it - the 'Demo Excel Template' mode only reads the AP demo template "
            f"({DEMO_LAYOUT_HELP})")


def is_blank_or_total(fields: Dict[str, str]) -> bool:
    """Blank rows and the 'Total' lines some exports add are skipped, not failed."""
    text = " ".join(v for v in fields.values() if v)
    return not text.strip() or bool(re.match(r"^\s*(grand\s+)?total\b", text, re.I))


def to_portal_item(row_fields: Dict[str, str], kind: str) -> Tuple[dict, dict, Optional[tuple]]:
    """(supplier dict, document dict, amendment) in the portal JSON shape, so gstr2b_service._doc parses it."""
    f = row_fields
    # supfildt sits on the supplier in the portal JSON - that is where _doc reads the filing date from
    supplier = {"ctin": f.get("gstin"), "trdnm": f.get("trade_name") or None, "supfildt": f.get("filing_date") or None}
    item = {"dt": f.get("date"), "val": f.get("value"), "pos": (f.get("pos") or "")[:2] or None,
            "rev": _yes_no(f.get("reverse_charge")), "itcavl": _yes_no(f.get("itc_availability")),
            "rsn": f.get("reason") or None, "txval": f.get("taxable"), "igst": f.get("igst"), "cgst": f.get("cgst"),
            "sgst": f.get("sgst"), "cess": f.get("cess"), "irn": f.get("irn") or None, "irngendate": f.get("irn_date") or None,
            "srctyp": f.get("source") or None, "supprd": f.get("supplier_period") or None,
            "diffprcnt": f.get("rate_pct") or None, "supfildt": f.get("filing_date") or None}
    if kind == "NOTE":
        typ = (f.get("note_type") or "C").strip().upper()
        item["typ"] = "D" if typ.startswith("D") else "C"
    amendment = (f.get("orig_number"), f.get("orig_date")) if f.get("orig_number") else None
    return supplier, item, amendment
