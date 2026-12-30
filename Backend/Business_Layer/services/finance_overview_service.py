# Backend/Business_Layer/services/finance_overview_service.py
"""The AP block of the Financial Overview dashboard (/finance/dashboard).

The Financial Overview is a cross-module page (AP + AR + expenses). This service
owns only its AP half, and answers one question: for a chosen period and an
optional vendor / department, what did we bill, what did we pay, what do we owe,
and what needs doing?

Two kinds of figure, and the difference matters:

  Flow      billed, paid - sum of records DATED INSIDE the period.
  Balance   outstanding, overdue, ageing, and the three work queues - a
            SNAPSHOT as at period.to_date, rebuilt from cleared allocations up
            to that date. invoice.amount_paid is deliberately not used here: it
            is the balance right now, so using it for a historical period would
            understate what was owed back then.

Every balance in the response shares that one date, the queues included. They
used to be built against today instead, which let a past period report
overdue_count 3 beside an empty overdue list: the bills had been paid since.
On the current period to_date is today, so the queues are live as before.

Amount rules are ap_reporting_service's, so the two screens never disagree:

  billed       invoice.net_amount - the full value of what the vendor billed.
  net_payable  net_amount - TDS - applied credit notes. TDS is withheld and
               remitted to the government, never paid to the vendor, so an
               invoice settled in full still leaves net_amount - paid > 0.
               Ageing that difference would report every paid invoice as
               overdue, which is why the balance is taken against net_payable.
  outstanding  max(net_payable - cleared - reserved, 0), as at the date asked
               for.

An invoice is a payable once it is approved onward, a disputed invoice stays on
the books, and a rejected one never counts. Money is not summed across
currencies - if the filtered set spans more than one, the response says so in
`currency_note` and reports the dominant currency only.
"""
from __future__ import annotations

import datetime
import logging
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Tuple

from Backend.Business_Layer.services.vendor_note_service import applied_notes_totals
from Backend.Data_Access_Layer.dao.finance_overview_dao import FinanceOverviewDAO

logger = logging.getLogger(__name__)

ZERO = Decimal("0.00")
CENTS = Decimal("0.01")
BASE_CURRENCY = "INR"

# --- status vocabulary (same codes as ap_reporting_service) -----------------
REJECTED = "REJECTED"
DRAFT = "DRAFT"
DISPUTED = "DISPUTED"
READY_FOR_PAYMENT = "READY_FOR_PAYMENT"
#: Approved onward: the liability is recognised and the invoice is a payable.
#: Disputed invoices stay on the books - the money is still owed, it is the
#: amount that is in question.
RECOGNISED_STATUSES = ("APPROVED", "READY_FOR_PAYMENT", "PARTIALLY_PAID", "PAID", DISPUTED)
#: Still being worked on: counted as "pending", never as a payable.
IN_FLIGHT_STATUSES = ("PENDING_APPROVAL", "OCR_REVIEW_PENDING", "OCR_REVIEWED", "RETURNED_FOR_REVIEW", "OCR_FAILED")
#: Never counted anywhere: not a liability and not spend.
EXCLUDED_STATUSES = (REJECTED, DRAFT)
#: A TDS determination only withholds money once it is settled; the same test
#: ap_reporting_service applies, so the two screens deduct the same amounts.
TDS_WITHHELD_STATUSES = ("DETERMINED", "VERIFIED")

QUEUE_KIND = {
    "PENDING_APPROVAL": "Invoice approval",
    "OCR_REVIEW_PENDING": "Invoice review",
    "OCR_REVIEWED": "Invoice review",
    "RETURNED_FOR_REVIEW": "Invoice review",
    "OCR_FAILED": "Invoice review",
}

AGEING_BUCKETS: Tuple[Tuple[str, str, int, Optional[int]], ...] = (
    ("current", "Not due", None, 0),
    ("d30", "1–30", 1, 30),
    ("d60", "31–60", 31, 60),
    ("d90", "61–90", 61, 90),
    ("d90p", "90+", 91, None),
)

#: Window for the "payments coming up" queue, in days from the period end.
UPCOMING_DAYS = 30
#: Trend charts always show at least this much context, however short the period.
DEFAULT_TREND_MONTHS = 6
#: Guard rail matching /dashboard/summary.
MAX_PERIOD_DAYS = 366
#: The overview is a finance-wide view, so it uses the same grant as /dashboard/finance.
FINANCE_OVERVIEW_PERMISSIONS = ["PAYMENT_VIEW", "PAYMENT_PROCESS"]


def _money(value) -> Decimal:
    return (Decimal(str(value)) if value is not None else ZERO).quantize(CENTS)


def _str(value: Decimal) -> str:
    return f"{_money(value):.2f}"


def _month_start(d: datetime.date) -> datetime.date:
    return d.replace(day=1)


def _add_months(d: datetime.date, months: int) -> datetime.date:
    total = (d.year * 12 + d.month - 1) + months
    return datetime.date(total // 12, total % 12 + 1, 1)


def _month_end(d: datetime.date) -> datetime.date:
    return _add_months(_month_start(d), 1) - datetime.timedelta(days=1)


def _months_between(start: datetime.date, end: datetime.date) -> List[datetime.date]:
    out, month = [], _month_start(start)
    while month <= end:
        out.append(month)
        month = _add_months(month, 1)
    return out


@dataclass
class _ApInvoice:
    """One invoice, with the processing timeline the overview reasons about."""

    invoice_id: int
    number: str
    vendor_id: int
    vendor: str
    status: Optional[str]
    status_label: Optional[str]
    currency: str
    #: What the vendor billed: invoice.net_amount. This is the "billed" figure
    #: and the face value shown on a queue row.
    amount: Decimal
    #: What is actually payable to the vendor: amount less TDS withheld and any
    #: applied credit notes. Balances and ageing are taken against this.
    net_payable: Decimal
    #: Committed by a SCHEDULED/SENT payment: no longer payable, not yet paid.
    reserved: Decimal
    invoice_date: datetime.date
    received_date: datetime.date
    due_date: Optional[datetime.date]
    decision_date: Optional[datetime.date]
    department: Optional[str]
    category: Optional[str]
    terms: Optional[str]
    exception: Optional[str]
    #: Cleared allocations against this invoice: [(date, amount)], oldest first.
    payments: List[Tuple[datetime.date, Decimal]]
    #: The day the report is being run, so balance_at knows which dates are
    #: history (reserved money had not been committed yet) and which are now.
    today: datetime.date

    @property
    def recognised(self) -> bool:
        return self.status in RECOGNISED_STATUSES

    @property
    def excluded(self) -> bool:
        return self.status in EXCLUDED_STATUSES

    def paid_by(self, date: datetime.date) -> Decimal:
        return _money(sum((amount for when, amount in self.payments if when <= date), ZERO))

    def balance_at(self, date: datetime.date) -> Decimal:
        """What was still owed to the vendor at the close of `date`.

        Taken against net_payable, not the billed amount: the TDS withheld on an
        invoice is never paid to the vendor, so measuring against the full
        amount would leave every settled invoice looking part-paid and overdue.

        `reserved` is what a raised-but-uncleared payment has committed. That is
        a fact about now, not about a past date - there is no record of when
        each one was scheduled - so it is only taken off the live snapshot.
        """
        balance = self.net_payable - self.paid_by(date)
        if date >= self.today:
            balance -= self.reserved
        return max(_money(balance), ZERO)

    def on_books_at(self, date: datetime.date) -> bool:
        """A payable on `date`: recognised, and raised on or before it.

        The liability is dated from the invoice date, not the approval date -
        that is how the AP dashboard ages it, and an invoice approved late
        should not look as though it appeared out of nowhere.
        """
        return self.recognised and self.invoice_date <= date

    def pending_at(self, date: datetime.date) -> bool:
        """Received by `date` and still undecided then."""
        if self.excluded and self.decision_date is None:
            return False
        return self.received_date <= date and (self.decision_date is None or self.decision_date > date)


class FinanceOverviewService:
    def __init__(self, db, today: Optional[datetime.date] = None):
        self.db = db
        self.dao = FinanceOverviewDAO(db)
        self.today = today or datetime.date.today()

    # =================================================================
    # Entry point
    # =================================================================
    def ap_overview(
        self,
        from_date: datetime.date,
        to_date: datetime.date,
        prev_from_date: Optional[datetime.date] = None,
        prev_to_date: Optional[datetime.date] = None,
        vendor_id: Optional[int] = None,
        department_id: Optional[int] = None,
        trend_min_months: int = DEFAULT_TREND_MONTHS,
    ) -> Dict[str, Any]:
        self._validate(from_date, to_date, prev_from_date, prev_to_date)

        # Everything raised on or before the period end. Every figure in the
        # response is taken as at that date, queues included, so nothing later
        # can affect it.
        invoices = self._load(to_date, vendor_id, department_id)

        currency, currency_note = self._resolve_currency(invoices)
        in_currency = [i for i in invoices if i.currency == currency]

        metrics = self._metrics(in_currency, from_date, to_date)
        prev_metrics = (
            self._metrics(in_currency, prev_from_date, prev_to_date)
            if prev_from_date and prev_to_date
            else None
        )

        return {
            "generated_at": datetime.datetime.now(datetime.timezone.utc),
            "as_of": self.today,
            "period": {"from_date": from_date, "to_date": to_date},
            "prev_period": (
                {"from_date": prev_from_date, "to_date": prev_to_date}
                if prev_from_date and prev_to_date
                else None
            ),
            "filters": {"vendor_id": vendor_id, "department_id": department_id},
            "currency": currency,
            "currency_note": currency_note,
            "metrics": metrics,
            "prev_metrics": prev_metrics,
            "ageing": self._ageing(in_currency, to_date),
            "monthly": self._monthly(in_currency, from_date, to_date, trend_min_months),
            "vendors": self._vendors(in_currency, from_date, to_date),
            "spend_by_category": self._spend_by_category(in_currency, from_date, to_date),
            "queues": self._queues(in_currency, to_date),
        }

    def options(self) -> Dict[str, Any]:
        """Choices for the dashboard's vendor and department filters."""
        return {
            "vendors": [{"vendor_id": v_id, "name": name} for v_id, name in self.dao.vendors_with_invoices()],
            "departments": [{"department_id": d_id, "name": name} for d_id, name in self.dao.departments()],
        }

    # =================================================================
    # Loading
    # =================================================================
    @staticmethod
    def _validate(from_date, to_date, prev_from_date, prev_to_date) -> None:
        if from_date > to_date:
            raise ValueError("from_date must be on or before to_date")
        if (to_date - from_date).days > MAX_PERIOD_DAYS:
            raise ValueError(f"The period cannot be longer than {MAX_PERIOD_DAYS} days")
        if (prev_from_date is None) != (prev_to_date is None):
            raise ValueError("prev_from_date and prev_to_date must be given together")
        if prev_from_date and prev_to_date and prev_from_date > prev_to_date:
            raise ValueError("prev_from_date must be on or before prev_to_date")

    def _load(self, horizon: datetime.date, vendor_id, department_id) -> List[_ApInvoice]:
        rows = self.dao.invoice_rows_upto(horizon, vendor_id, department_id)
        if not rows:
            return []

        ids = [row[0].invoice_id for row in rows]
        decisions = self.dao.decision_dates(ids)
        received = self.dao.received_dates(ids)
        issues = self.dao.open_issues(ids)
        reserved = self.dao.reserved_by_invoice(ids)
        # Credit notes already applied reduce what is payable, exactly as they
        # do on the AP dashboard - same helper, so the two cannot drift.
        notes = applied_notes_totals(self.db, ids)

        allocations: Dict[int, List[Tuple[datetime.date, Decimal]]] = defaultdict(list)
        for invoice_id, _vendor_id, paid_on, amount, _code in self.dao.cleared_allocations(
            paid_to=horizon, vendor_id=vendor_id, department_id=department_id
        ):
            if paid_on is not None:
                allocations[invoice_id].append((paid_on, _money(amount)))

        out = []
        for (invoice, v_id, vendor_name, status_code, status_name,
             currency_code, _symbol, department, category, term, term_name, tds) in rows:
            amount = _money(invoice.net_amount)
            tds_amount = _money(tds.tds_amount) if (
                tds is not None and tds.tds_applicable
                and tds.determination_status in TDS_WITHHELD_STATUSES
            ) else ZERO
            out.append(_ApInvoice(
                invoice_id=invoice.invoice_id,
                number=invoice.invoice_number,
                vendor_id=v_id,
                vendor=vendor_name,
                status=status_code,
                status_label=status_name,
                currency=currency_code or BASE_CURRENCY,
                amount=amount,
                net_payable=_money(amount - tds_amount - notes.get(invoice.invoice_id, ZERO)),
                reserved=_money(reserved.get(invoice.invoice_id, ZERO)),
                invoice_date=invoice.invoice_date,
                # No inbound document means the invoice was keyed in by hand:
                # the day the record was created is when AP got it.
                received_date=received.get(invoice.invoice_id)
                or (invoice.created_at.date() if invoice.created_at else invoice.invoice_date),
                due_date=self._effective_due_date(invoice, term),
                decision_date=decisions.get(invoice.invoice_id),
                department=department,
                category=category,
                terms=self._term_label(term, term_name),
                exception=issues.get(invoice.invoice_id),
                payments=sorted(allocations.get(invoice.invoice_id, [])),
                today=self.today,
            ))
        return out

    @staticmethod
    def _effective_due_date(invoice, term) -> Optional[datetime.date]:
        """The due date to age against.

        Where PaymentTermComplianceService has verified a date, that one wins.
        Where it has looked and found nothing, the invoice is reported WITHOUT a
        due date - "due date unverified" is the existing AP rule, and ageing it
        against an unverified date would report an overdue payable on a guess.
        An invoice with no term record at all has never been through that check,
        so its own due date stands.
        """
        if term is not None:
            return term.effective_due_date
        return invoice.due_date

    @staticmethod
    def _term_label(term, term_name: Optional[str]) -> Optional[str]:
        """"Net 30" style label: the days actually applied to this invoice where
        the compliance check resolved them, else the master term's name."""
        days = getattr(term, "applied_term_days", None) if term is not None else None
        if days is not None:
            return f"Net {days}"
        return term_name

    def _resolve_currency(self, invoices: List[_ApInvoice]) -> Tuple[str, Optional[str]]:
        """Amounts are never summed across currencies. When the filtered set
        spans several, report the one carrying the most invoices and say what
        was left out, rather than silently adding rupees to dollars."""
        counts: Dict[str, int] = defaultdict(int)
        for invoice in invoices:
            counts[invoice.currency] += 1
        if not counts:
            return BASE_CURRENCY, None
        if len(counts) == 1:
            return next(iter(counts)), None
        dominant = max(counts, key=lambda code: (counts[code], code == BASE_CURRENCY))
        others = sorted(code for code in counts if code != dominant)
        return dominant, (
            f"Showing {dominant} only. {sum(counts[c] for c in others)} invoice(s) in "
            f"{', '.join(others)} are not included; filter by vendor to see them."
        )

    # =================================================================
    # Figures
    # =================================================================
    @staticmethod
    def _in_period(day: Optional[datetime.date], start: datetime.date, end: datetime.date) -> bool:
        return day is not None and start <= day <= end

    def _billed(self, invoices: Iterable[_ApInvoice], start, end) -> Tuple[Decimal, int]:
        rows = [i for i in invoices if not i.excluded and self._in_period(i.invoice_date, start, end)]
        return _money(sum((i.amount for i in rows), ZERO)), len(rows)

    def _paid(self, invoices: Iterable[_ApInvoice], start, end) -> Decimal:
        return _money(sum(
            (amount for i in invoices for when, amount in i.payments if start <= when <= end),
            ZERO,
        ))

    def _snapshot(self, invoices: Iterable[_ApInvoice], date: datetime.date) -> Dict[str, Any]:
        """Open balances as at `date`, bucketed by how far past due they were."""
        buckets = {key: {"amount": ZERO, "count": 0} for key, *_ in AGEING_BUCKETS}
        parties: Dict[int, Dict[str, Any]] = {}
        total = overdue = ZERO
        overdue_count = 0

        for invoice in invoices:
            if not invoice.on_books_at(date):
                continue
            balance = invoice.balance_at(date)
            if balance <= 0:
                continue
            key = self._bucket_for(invoice.due_date, date)
            buckets[key]["amount"] = _money(buckets[key]["amount"] + balance)
            buckets[key]["count"] += 1
            total = _money(total + balance)

            party = parties.setdefault(invoice.vendor_id, {"outstanding": ZERO, "overdue": ZERO, "open": 0})
            party["outstanding"] = _money(party["outstanding"] + balance)
            party["open"] += 1
            if key != "current":
                overdue = _money(overdue + balance)
                overdue_count += 1
                party["overdue"] = _money(party["overdue"] + balance)

        return {"total": total, "overdue": overdue, "overdue_count": overdue_count,
                "buckets": buckets, "parties": parties}

    @staticmethod
    def _bucket_for(due_date: Optional[datetime.date], date: datetime.date) -> str:
        """An invoice with no verified due date cannot be aged, so it sits in
        "Not due" rather than being reported as overdue on a guess."""
        if due_date is None or due_date >= date:
            return "current"
        late = (date - due_date).days
        for key, _label, low, high in AGEING_BUCKETS:
            if low is None:
                continue
            if late >= low and (high is None or late <= high):
                return key
        return "d90p"

    def _metrics(self, invoices: List[_ApInvoice], start, end) -> Dict[str, Any]:
        billed, billed_count = self._billed(invoices, start, end)
        snapshot = self._snapshot(invoices, end)
        pending = [i for i in invoices if i.pending_at(end)]
        ready = [i for i in invoices
                 if i.status == READY_FOR_PAYMENT and i.invoice_date <= end and i.balance_at(end) > 0]
        return {
            "billed": _str(billed),
            "billed_count": billed_count,
            "paid": _str(self._paid(invoices, start, end)),
            "outstanding": _str(snapshot["total"]),
            "overdue": _str(snapshot["overdue"]),
            "overdue_count": snapshot["overdue_count"],
            "pending_count": len(pending),
            "pending_amount": _str(sum((i.amount for i in pending), ZERO)),
            "ready_count": len(ready),
            "ready_amount": _str(sum((i.balance_at(end) for i in ready), ZERO)),
        }

    def _ageing(self, invoices: List[_ApInvoice], end) -> List[Dict[str, Any]]:
        buckets = self._snapshot(invoices, end)["buckets"]
        return [
            {"key": key, "label": label,
             "amount": _str(buckets[key]["amount"]), "count": buckets[key]["count"]}
            for key, label, *_ in AGEING_BUCKETS
        ]

    def _monthly(self, invoices: List[_ApInvoice], start, end, min_months: int) -> List[Dict[str, Any]]:
        """Billed and paid per month. The series is extended back from the
        period so a trend chart always has context, even for a one-month view;
        months inside the period are flagged `selected`."""
        months = _months_between(start, end)
        if len(months) < min_months:
            months = _months_between(_add_months(_month_start(end), -(min_months - 1)), end)
        selected_from = _month_start(start)

        out = []
        for month in months:
            m_end = _month_end(month)
            billed, _count = self._billed(invoices, month, m_end)
            out.append({
                "month": month,
                "billed": _str(billed),
                "paid": _str(self._paid(invoices, month, m_end)),
                "selected": month >= selected_from,
                "partial": m_end > self.today,
            })
        return out

    def _vendors(self, invoices: List[_ApInvoice], start, end) -> List[Dict[str, Any]]:
        snapshot = self._snapshot(invoices, end)
        rows: Dict[int, Dict[str, Any]] = {}

        for invoice in invoices:
            row = rows.setdefault(invoice.vendor_id, {
                "vendor_id": invoice.vendor_id, "name": invoice.vendor,
                "department": invoice.department, "terms": invoice.terms,
                "billed": ZERO, "paid": ZERO, "paid_invoices": 0, "on_time": 0,
                "by_category": defaultdict(Decimal), "last_category": None,
                "last_seen": None,
            })
            if not invoice.excluded and self._in_period(invoice.invoice_date, start, end):
                row["billed"] = _money(row["billed"] + invoice.amount)
                if invoice.category:
                    row["by_category"][invoice.category] += invoice.amount
            row["department"] = row["department"] or invoice.department
            row["terms"] = row["terms"] or invoice.terms
            # A vendor can show up on nothing but an outstanding balance carried
            # in from before the period, with no in-period spend to rank
            # categories by. Keep the latest category seen so the row is still
            # labelled instead of reading as uncategorised.
            if invoice.category and (row["last_seen"] is None or invoice.invoice_date >= row["last_seen"]):
                row["last_category"], row["last_seen"] = invoice.category, invoice.invoice_date

            for when, amount in invoice.payments:
                if start <= when <= end:
                    row["paid"] = _money(row["paid"] + amount)

            # On-time performance is judged on invoices settled inside the
            # period, by the date of the payment that cleared the balance.
            if invoice.payments and invoice.balance_at(end) <= 0 and invoice.on_books_at(end):
                settled_on = invoice.payments[-1][0]
                if start <= settled_on <= end:
                    row["paid_invoices"] += 1
                    if invoice.due_date is not None and settled_on <= invoice.due_date:
                        row["on_time"] += 1

        out = []
        for vendor_id, row in rows.items():
            party = snapshot["parties"].get(vendor_id, {"outstanding": ZERO, "overdue": ZERO, "open": 0})
            if not (row["billed"] or row["paid"] or party["outstanding"]):
                continue
            categories = row.pop("by_category")
            row.pop("last_seen")
            out.append({
                "vendor_id": vendor_id,
                "name": row["name"],
                "category": max(categories, key=categories.get) if categories else row["last_category"],
                "department": row["department"],
                "terms": row["terms"],
                "billed": _str(row["billed"]),
                "paid": _str(row["paid"]),
                "outstanding": _str(party["outstanding"]),
                "overdue": _str(party["overdue"]),
                "current": _str(party["outstanding"] - party["overdue"]),
                "open_count": party["open"],
                "paid_invoices": row["paid_invoices"],
                "on_time_pct": (
                    round(row["on_time"] / row["paid_invoices"] * 100) if row["paid_invoices"] else None
                ),
            })
        out.sort(key=lambda r: Decimal(r["outstanding"]), reverse=True)
        return out

    def _spend_by_category(self, invoices: List[_ApInvoice], start, end) -> List[Dict[str, Any]]:
        """Vendor spend by purchase category. The page merges this with the
        expense module's own categories, so no "Other" row is rolled up here -
        that grouping belongs to whoever has both halves."""
        totals: Dict[str, Dict[str, Any]] = {}
        for invoice in invoices:
            if invoice.excluded or not self._in_period(invoice.invoice_date, start, end):
                continue
            name = invoice.category or "Uncategorised"
            row = totals.setdefault(name, {"category": name, "amount": ZERO, "count": 0})
            row["amount"] = _money(row["amount"] + invoice.amount)
            row["count"] += 1
        return [
            {"category": r["category"], "amount": _str(r["amount"]), "count": r["count"]}
            for r in sorted(totals.values(), key=lambda r: r["amount"], reverse=True)
        ]

    # =================================================================
    # Action queues (as at the period end, like every other figure here)
    # =================================================================
    def _queues(self, invoices: List[_ApInvoice], as_of: datetime.date) -> Dict[str, List[Dict[str, Any]]]:
        """The three work lists, as at `as_of` - the end of the period asked for.

        Anchored to the period and not to today, so the lists agree with the
        figures beside them. Built against today, a past period reported
        overdue_count 3 next to an empty overdue list, because the bills it
        counted had since been paid: the same screen contradicting itself.
        On the current period `as_of` is today, so the lists are live.
        """
        horizon = as_of + datetime.timedelta(days=UPCOMING_DAYS)
        approvals, overdue, upcoming = [], [], []

        for invoice in invoices:
            if invoice.status in IN_FLIGHT_STATUSES and invoice.pending_at(as_of):
                approvals.append(self._queue_item(
                    invoice, as_of,
                    kind=QUEUE_KIND.get(invoice.status, "Invoice review"),
                    waiting_since=invoice.received_date,
                    age_days=(as_of - invoice.received_date).days,
                ))
                continue

            if not invoice.on_books_at(as_of) or invoice.balance_at(as_of) <= 0 or invoice.due_date is None:
                continue
            label = self._payment_state_at(invoice, as_of)
            if invoice.due_date < as_of:
                overdue.append(self._queue_item(
                    invoice, as_of, kind="Payable overdue",
                    waiting_since=invoice.due_date,
                    age_days=(as_of - invoice.due_date).days,
                    status_label=label,
                ))
            elif invoice.due_date <= horizon:
                upcoming.append(self._queue_item(
                    invoice, as_of, kind="Vendor payment",
                    waiting_since=invoice.due_date,
                    # Days until the money is due, so the page can sort by urgency.
                    age_days=(invoice.due_date - as_of).days,
                    status_label=label,
                ))

        approvals.sort(key=lambda r: r["age_days"], reverse=True)
        overdue.sort(key=lambda r: r["age_days"], reverse=True)
        upcoming.sort(key=lambda r: r["age_days"])
        return {"approvals": approvals, "overdue": overdue, "upcoming": upcoming}

    def _payment_state_at(self, invoice: _ApInvoice, as_of: datetime.date) -> Optional[str]:
        """How to label an invoice that still owed money on `as_of`.

        invoice.status is a live field. On a past period it contradicts the row
        it sits on: an October bill settled in November reads "Paid" beside the
        balance that really was outstanding on 31 October - the same mixed
        tense this screen used to show. For a past date, state what the
        payments say about that date instead of asserting today's status.
        """
        if as_of >= self.today:
            return invoice.status_label
        return "Partially paid" if invoice.paid_by(as_of) > 0 else "Unpaid"

    @staticmethod
    def _queue_item(invoice: _ApInvoice, as_of, kind: str, waiting_since, age_days: int,
                    status_label: Optional[str] = None) -> Dict[str, Any]:
        return {
            "invoice_id": invoice.invoice_id,
            "number": invoice.number,
            "vendor_id": invoice.vendor_id,
            "vendor": invoice.vendor,
            "department": invoice.department,
            "category": invoice.category,
            "amount": _str(invoice.amount),
            "balance": _str(invoice.balance_at(as_of)),
            "currency": invoice.currency,
            "invoice_date": invoice.invoice_date,
            "received_date": invoice.received_date,
            "due_date": invoice.due_date,
            "status": invoice.status,
            "status_label": status_label if status_label is not None else invoice.status_label,
            "kind": kind,
            "waiting_since": waiting_since,
            "age_days": age_days,
            "exception": invoice.exception,
        }
