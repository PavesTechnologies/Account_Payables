# Backend/Business_Layer/services/gst_itc_workflow_service.py
"""The GST input credit workflow of one return period, in one read (GET /apm/gst/itc/workflow):

  GSTR-2B upload -> AP invoice matching -> ITC eligibility -> ITC approval -> ITC register -> GSTR-3B claim

Read only. Every figure comes from what the existing services stored - gstr2b_import / gstr2b_entry (Gstr2bService),
invoice_gst (GstItcService: eligibility, approval), gstr3b_filing / itc_claim_allocation (filings) - and is computed
with their rules (GstItcService.itc_position, Gstr2bService.status_by_invoice). Nothing is written, no AP invoice is
created, and nothing here marks credit as claimed: that stays a recorded filing, verified in a separate step
(by any Finance user allowed to manage GST ITC, including the one who recorded it).

Scope of the period P: the purchase invoices dated in P plus the invoices P's GSTR-2B documents were matched to
(a supplier filing late reports an older invoice) - the same set as GET /gstr2b/matches/summary. The GSTR-3B block
is the return of P: credit approved for P, and the claim / reversal / re-claim allocations recorded for P.

GSTR-3B Table 4 is shown on the books basis - the credit AP takes: 4(A)(3) reverse-charge invoices, 4(A)(5) all
other credit and re-claims, net of vendor credit notes; 4(B)(2) reversals (e.g. the 180-day rule); 4(C) net; 4(D)(1)
re-claims (memo); 4(D)(2) credit the GSTR-2B reports as not available. Blocked s.17(5) credit is never taken, so
4(B)(1) stays 0; blocked credit present in P's GSTR-2B is shown apart (blocked_in_gstr2b) because the portal
auto-populates it into 4(A)(5) and it must then be reversed in 4(B)(1). Net tax payable is not computed here - it
needs the output tax liability (GSTR-1 / sales), which is not part of Accounts Payable.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from Backend.Business_Layer.services.gst_itc_service import (
    APPROVED_FOR_GSTR3B,
    ITC_ALREADY_CLAIMED,
    ITC_ELIGIBLE,
    ITC_INELIGIBLE,
    ITC_PENDING_REVIEW,
    ITC_POSITIONS,
    NO_CREDIT,
    NOT_REVIEWED,
    REJECTED_FOR_CLAIM,
    UNDER_REVIEW,
    GstItcService,
    _components,
    _total,
    _with_total,
    financial_year_of,
    gstr3b_due,
    month_start,
)
from Backend.Business_Layer.services.gstr2b_service import (
    GROUP_PARTIAL,
    MATCH_GROUP,
    REVIEW_ACCEPTED,
    REVIEW_ON_HOLD,
    SOURCE_TYPES,
    Gstr2bService,
    _mode_of,
    document_totals,
    gstr2b_available_from,
    match_group_counts,
    require_ready,
)
from Backend.Data_Access_Layer.models.invoice_gst import (
    ALLOC_CLAIM,
    ALLOC_RECLAIM,
    ALLOC_REVERSAL,
    FILING_VERIFIED,
    TAX_COMPONENTS,
    Gstr3bFiling,
    InvoiceGst,
    ItcClaimAllocation,
)

ZERO = Decimal("0.00")
TABLE_4_ROWS = {
    "4A3": "4(A)(3) Inward supplies liable to reverse charge",
    "4A5": "4(A)(5) All other ITC",
    "4B1": "4(B)(1) Reversed - rules 38, 42, 43 and section 17(5)",
    "4B2": "4(B)(2) Reversed - others",
    "4C": "4(C) Net ITC available (A) - (B)",
    "4D1": "4(D)(1) ITC reclaimed which was reversed under 4(B)(2) in an earlier period",
    "4D2": "4(D)(2) Ineligible ITC under section 16(4) and ITC restricted due to place-of-supply rules",
}


def _zero() -> Dict[str, Decimal]:
    return {c: ZERO for c in TAX_COMPONENTS}


def _add(into: Dict[str, Decimal], parts: Dict[str, Decimal], sign: int = 1) -> None:
    for c in TAX_COMPONENTS:
        into[c] += sign * parts[c]


def _parts(d: Dict[str, Any]) -> Dict[str, Decimal]:
    return {c: d[c] for c in TAX_COMPONENTS}


class GstItcWorkflowService:
    def __init__(self, db, today: Optional[datetime.date] = None):
        self.db = db
        self.today = today or datetime.date.today()
        # read only: never look the supplier's e-invoice status up on the portal from here
        self.itc = GstItcService(db, today=self.today, einvoice_lookup=lambda gstin: None)
        self.g2b = Gstr2bService(db, today=self.today)

    def summary(self, period: datetime.date) -> Dict[str, Any]:
        require_ready(self.db)
        period = month_start(period)
        view = self.g2b._period_view(period)  # OFFICIAL import only - demo data never feeds ITC
        imp, entries = view["import"], view["entries"]
        ids = {b["invoice"].invoice_id for b in view["books"]}
        ids |= {e.matched_invoice_id for e in entries if e.matched_invoice_id and e.doc_type != "CN"}
        rows = self.itc._rows_with_invoices(InvoiceGst.invoice_id.in_(sorted(ids))) if ids else []
        allocations = self.itc._allocations(ids)
        invoices = []
        for g, invoice, status in rows:
            mine = allocations.get(g.invoice_id, [])
            twob = self.itc.gstr2b_status(invoice)
            invoices.append({"g": g, "invoice": invoice, "status": status, "twob": twob, "allocations": mine,
                             "position": self.itc.itc_position(g, status, twob, mine)})

        eligibility = self._eligibility(invoices)
        approval = self._approval(invoices)
        out = {
            "return_period": f"{period:%Y-%m}", "financial_year": financial_year_of(period), "as_of": self.today,
            "gstr2b_import": self._import_block(period, imp, entries),
            "reconciliation": self._reconciliation(entries, view["missing"]),
            "itc_eligibility": eligibility,
            "approval": approval,
            "itc_register": self._register(invoices, approval),
            "gstr3b_claim": self._gstr3b(period, entries),
        }
        out["next_step"] = self._next_step(out)
        return out

    # ------------------------------------------------------------------ 1. GSTR-2B upload
    @staticmethod
    def _import_block(period: datetime.date, imp, entries) -> Dict[str, Any]:
        base = {"available_from": gstr2b_available_from(period), **document_totals(entries)}
        if imp is None:
            return {"import_status": "NOT_IMPORTED", "import_id": None, **base}
        return {"import_status": imp.import_status, "import_id": imp.import_id, "file_name": imp.file_name,
                "imported_at": imp.uploaded_at, "imported_by": imp.uploaded_by,
                "source_type": SOURCE_TYPES.get((_mode_of(imp.is_demo), imp.source_format), imp.source_format),
                "total_records": imp.total_records, "accepted_records": imp.success_records,
                "rejected_records": imp.failed_records, "skipped_records": imp.skipped_records, **base}

    # ------------------------------------------------------------------ 2-3. AP invoice matching
    @staticmethod
    def _reconciliation(entries, missing: List[dict]) -> Dict[str, Any]:
        partial = [e for e in entries if MATCH_GROUP.get(e.match_status) == GROUP_PARTIAL]
        return {"total_records": len(entries), **match_group_counts(e.match_status for e in entries),
                # AP invoices of the period no supplier has filed yet - credit waits for them (s.16(2)(aa))
                "missing_in_gstr2b": len(missing),
                "accepted_after_review": sum(1 for e in entries if e.review_status == REVIEW_ACCEPTED),
                "on_hold": sum(1 for e in entries if e.review_status == REVIEW_ON_HOLD),
                "partially_matched_tax_difference": sum((e.tax_difference or ZERO for e in partial), ZERO)}

    # ------------------------------------------------------------------ 4. ITC eligibility
    @staticmethod
    def _eligibility(invoices: List[dict]) -> Dict[str, Any]:
        sums = {p: _zero() for p in ITC_POSITIONS}
        unconfirmed = _zero()
        reasons: Dict[tuple, dict] = {}
        counts = {p.lower(): 0 for p in ITC_POSITIONS}
        for i in invoices:
            pos = i["position"]
            counts[pos["position"].lower()] += 1
            for p in ITC_POSITIONS:
                _add(sums[p], _parts(pos[p.lower()]))
            for r in pos["reasons"]:
                slot = reasons.setdefault((r["position"], r["code"]), {"position": r["position"], "code": r["code"],
                                                                       "label": r["label"], "invoices": 0, "itc": ZERO})
                slot["invoices"] += 1
                slot["itc"] += r["itc"]
                if r["code"] == "ELIGIBILITY_NOT_CONFIRMED":
                    _add(unconfirmed, _parts(pos[ITC_PENDING_REVIEW.lower()]))
        return {"invoices": len(invoices), "invoice_counts": counts,
                "eligible_itc": _with_total(sums[ITC_ELIGIBLE]), "ineligible_itc": _with_total(sums[ITC_INELIGIBLE]),
                "pending_itc": _with_total(sums[ITC_PENDING_REVIEW]),
                "already_claimed_itc": _with_total(sums[ITC_ALREADY_CLAIMED]),
                # part of pending_itc: the system finds it eligible, Finance has not confirmed it yet
                "awaiting_finance_confirmation_itc": _with_total(unconfirmed),
                # one amount can be held for several reasons, so these may add up to more than pending_itc
                "reasons": sorted(reasons.values(), key=lambda r: (ITC_POSITIONS.index(r["position"]), -r["itc"]))}

    # ------------------------------------------------------------------ 5. ITC approval
    @staticmethod
    def _approved_open(i: dict) -> bool:
        """Approved for a GSTR-3B and not yet claimed in that return's verified filing."""
        g = i["g"]
        return (g.approval_status or NOT_REVIEWED) == APPROVED_FOR_GSTR3B and not any(
            a.entry_type == ALLOC_CLAIM and a.return_period == g.approval_period and s == FILING_VERIFIED
            for a, s in i["allocations"])

    def _approval(self, invoices: List[dict]) -> Dict[str, Any]:
        approved, pending, rejected = _zero(), _zero(), _zero()
        counts = {"approved": 0, "pending_approval": 0, "under_review": 0, "rejected": 0}
        for i in invoices:
            g = i["g"]
            eligible = _parts(i["position"][ITC_ELIGIBLE.lower()])
            state = g.approval_status or NOT_REVIEWED
            if self._approved_open(i):
                parts = _components(g, "approved_")
                _add(approved, parts)
                _add(pending, {c: max(eligible[c] - parts[c], ZERO) for c in TAX_COMPONENTS})
                counts["approved"] += 1
            elif state == REJECTED_FOR_CLAIM:
                _add(rejected, eligible)
                counts["rejected"] += _total(eligible) > 0
            elif _total(eligible) > 0:
                _add(pending, eligible)
                counts["under_review" if state == UNDER_REVIEW else "pending_approval"] += 1
        return {"approved_itc": _with_total(approved), "pending_approval_itc": _with_total(pending),
                "rejected_itc": _with_total(rejected), "counts": counts,
                "note": "Only ELIGIBLE credit can be approved, and only approved credit goes into a GSTR-3B filing"}

    # ------------------------------------------------------------------ 6. ITC register
    def _register(self, invoices: List[dict], approval: Dict[str, Any]) -> Dict[str, Any]:
        identified, matched, reversed_, eligible, claimed = _zero(), _zero(), _zero(), _zero(), _zero()
        claim_status: Dict[str, int] = {}
        for i in invoices:
            g = i["g"]
            full = _components(g)
            _add(identified, full)
            if i["twob"] == "MATCHED":
                _add(matched, full)
            _add(eligible, _parts(i["position"][ITC_ELIGIBLE.lower()]))
            _add(claimed, _parts(i["position"][ITC_ALREADY_CLAIMED.lower()]))
            for a, _s in i["allocations"]:
                if a.entry_type == ALLOC_REVERSAL:
                    _add(reversed_, _components(a))
            status = self.itc._claim_status(g, i["allocations"])
            claim_status[status] = claim_status.get(status, 0) + 1
        return {"total_itc_identified": _with_total(identified), "total_matched_itc": _with_total(matched),
                "total_eligible_itc": _with_total(eligible),
                "total_approved_itc": approval["approved_itc"],
                "total_claimed_itc": _with_total(claimed),
                # only approved, not yet claimed credit can go into the next GSTR-3B
                "remaining_claimable_itc": approval["approved_itc"],
                "reversed_itc": _with_total(reversed_), "claim_status_counts": claim_status}

    # ------------------------------------------------------------------ 7. GSTR-3B claim of the period
    def _gstr3b(self, period: datetime.date, entries) -> Dict[str, Any]:
        filing = self.db.execute(select(Gstr3bFiling).where(Gstr3bFiling.return_period == period)).scalars().first()
        recorded = self.db.execute(
            select(ItcClaimAllocation, InvoiceGst.reverse_charge)
            .join(InvoiceGst, InvoiceGst.invoice_id == ItcClaimAllocation.invoice_id)
            .where(ItcClaimAllocation.return_period == period)).all()
        claimed_now = {a.invoice_id for a, _rc in recorded if a.entry_type == ALLOC_CLAIM}
        ready_rows = [(g, i) for g, i, _s in self.itc._rows_with_invoices(
            InvoiceGst.approval_status == APPROVED_FOR_GSTR3B, InvoiceGst.approval_period == period)
            if g.invoice_id not in claimed_now]
        ready = _zero()
        for g, _i in ready_rows:
            _add(ready, _components(g, "approved_"))

        verified = filing is not None and filing.filing_status == FILING_VERIFIED
        in_filing, claimed, reversed_, reclaimed = _zero(), _zero(), _zero(), _zero()
        for a, _rc in recorded:
            parts = _components(a)
            if a.entry_type == ALLOC_REVERSAL:
                _add(reversed_, parts)
            elif a.filing_id is not None:
                _add(claimed if verified else in_filing, parts)
                if a.entry_type == ALLOC_RECLAIM:
                    _add(reclaimed, parts)

        # Table 4 - from the recorded filing, or (before it is recorded) from what is approved for it
        basis = "RECORDED_FILING" if filing is not None else "APPROVED_FOR_PERIOD"
        rows = {k: _zero() for k in TABLE_4_ROWS}
        if filing is not None:
            for a, reverse_charge in recorded:
                parts = _components(a)
                if a.entry_type == ALLOC_REVERSAL:
                    _add(rows["4B2"], parts)
                else:
                    _add(rows["4A3" if reverse_charge and a.entry_type == ALLOC_CLAIM else "4A5"], parts)
                    if a.entry_type == ALLOC_RECLAIM:
                        _add(rows["4D1"], parts)
        else:
            for g, _i in ready_rows:
                _add(rows["4A3" if g.reverse_charge else "4A5"], _components(g, "approved_"))
            for a, _rc in recorded:
                if a.entry_type == ALLOC_REVERSAL:
                    _add(rows["4B2"], _components(a))
        notes = self._credit_notes(period, applied=verified)
        _add(rows["4A5"], notes, -1)  # vendor credit notes reduce the credit of the return (s.34)
        for e in entries:
            if e.itc_available is False and e.doc_type in ("INV", "DN"):
                _add(rows["4D2"], _components(e))
        for c in TAX_COMPONENTS:
            rows["4C"][c] = rows["4A3"][c] + rows["4A5"][c] - rows["4B1"][c] - rows["4B2"][c]

        return {
            "return_period": f"{period:%Y-%m}", "due_date": gstr3b_due(period),
            "return_open": period < month_start(self.today),
            "filing_status": filing.filing_status if filing else "NOT_RECORDED",
            "filing": None if filing is None else {
                "filing_id": filing.filing_id, "arn": filing.arn, "filing_date": filing.filing_date,
                "recorded_by": filing.recorded_by, "recorded_at": filing.recorded_at, "verified_by": filing.verified_by,
                "verified_at": filing.verified_at, "self_verified": bool(filing.self_verified)},
            # approved for this return, not yet in its filing - Finance verifies this before filing on the portal
            "ready_for_claim_itc": _with_total(ready), "ready_for_claim_count": len(ready_rows),
            # recorded in the filing, waiting for its verification - not claimed yet
            "in_filing_awaiting_verification_itc": _with_total(in_filing),
            "claimed_itc": _with_total(claimed), "reclaimed_itc": _with_total(reclaimed),
            "reversed_itc": _with_total(reversed_), "credit_note_itc": _with_total(notes),
            "table_4": {"basis": basis, "rows": [{"row": k, "label": label, **_with_total(rows[k])}
                                                  for k, label in TABLE_4_ROWS.items()],
                        "blocked_in_gstr2b": _with_total(self._blocked_in_gstr2b(entries))},
            "net_tax_payable": None,
            "net_tax_payable_note": "Not computed: needs the output tax liability (GSTR-1 / sales), outside Accounts Payable",
        }

    def _credit_notes(self, period: datetime.date, applied: bool) -> Dict[str, Decimal]:
        """GST of vendor credit notes reducing this return: those applied to it (verified filing) or still pending."""
        from Backend.Data_Access_Layer.models.vendor_note import CREDIT_NOTE, NOTE_CANCELLED, VendorNote
        if applied:
            notes = self.db.execute(select(VendorNote).where(
                VendorNote.note_type == CREDIT_NOTE, VendorNote.status != NOTE_CANCELLED,
                VendorNote.itc_period == period)).scalars().all()
        else:
            notes = self.itc.pending_credit_notes(period)
        out = _zero()
        for n in notes:
            _add(out, _components(n))  # a vendor note carries IGST / CGST / SGST (no cess)
        return out

    def _blocked_in_gstr2b(self, entries) -> Dict[str, Decimal]:
        """GSTR-2B credit (as filed, ITC available) on documents matched to invoices Finance found blocked / ineligible."""
        ids = {e.matched_invoice_id for e in entries if e.matched_invoice_id and e.doc_type in ("INV", "DN")
               and e.itc_available is not False}
        out = _zero()
        if not ids:
            return out
        blocked = set(self.db.execute(select(InvoiceGst.invoice_id).where(
            InvoiceGst.invoice_id.in_(sorted(ids)), InvoiceGst.itc_eligibility.in_(NO_CREDIT))).scalars())
        for e in entries:
            if e.matched_invoice_id in blocked and e.itc_available is not False and e.doc_type in ("INV", "DN"):
                _add(out, _components(e))
        return out

    # ------------------------------------------------------------------ what to do next
    @staticmethod
    def _next_step(s: Dict[str, Any]) -> str:
        rec, elig, appr, claim = s["reconciliation"], s["itc_eligibility"], s["approval"], s["gstr3b_claim"]
        if s["gstr2b_import"]["import_status"] in ("NOT_IMPORTED", "FAILED"):
            return "UPLOAD_GSTR2B"
        if rec["review_required"] or rec["partially_matched"] or rec["unmatched"]:
            return "RESOLVE_RECONCILIATION"
        if elig["pending_itc"]["total"] > 0:
            return "REVIEW_ELIGIBILITY"
        if appr["pending_approval_itc"]["total"] > 0:
            return "APPROVE_ITC"
        if claim["filing_status"] == "NOT_RECORDED" and claim["ready_for_claim_itc"]["total"] > 0:
            return "RECORD_GSTR3B_FILING"
        if claim["filing_status"] == "FILED":
            return "VERIFY_GSTR3B_FILING"
        return "COMPLETE"
