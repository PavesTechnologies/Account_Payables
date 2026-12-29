"""The AP block of the Financial Overview (Business_Layer/services/finance_overview_service.py)
with a fake DAO. Covers what the page depends on and what is easy to get wrong: balances
rebuilt AS AT a past date rather than from invoice.amount_paid, ageing buckets, which
statuses are a payable, the trend series' minimum window, vendor on-time percentages,
the live queues, and the multi-currency guard."""
import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest

from Backend.Business_Layer.services.finance_overview_service import FinanceOverviewService

D = datetime.date
TODAY = D(2026, 12, 29)


def _invoice(invoice_id, net, invoice_date, due_date, created=None):
    return SimpleNamespace(
        invoice_id=invoice_id,
        invoice_number=f"AP-{invoice_id:05d}",
        net_amount=Decimal(net),
        invoice_date=invoice_date,
        due_date=due_date,
        amount_paid=Decimal("0"),
        payment_term_id=1,
        created_at=datetime.datetime.combine(created or invoice_date, datetime.time()),
    )


def _row(invoice_id, status, net, invoice_date, due_date, vendor_id=1, vendor="CloudNest",
         currency="INR", department="Engineering", category="Cloud & Hosting", created=None):
    """One row in the shape FinanceOverviewDAO.invoice_rows_upto returns."""
    return (
        _invoice(invoice_id, net, invoice_date, due_date, created),
        vendor_id, vendor, status, status.replace("_", " ").title(),
        currency, "₹", department, category, None, "Net 30",
    )


class FakeDAO:
    def __init__(self, rows, allocations=None, decisions=None, received=None, issues=None):
        self.rows = rows
        #: [(invoice_id, vendor_id, paid_on, amount, currency)]
        self.allocations = allocations or []
        self.decisions = decisions or {}
        self.received = received or {}
        self.issues = issues or {}

    def invoice_rows_upto(self, to_date, vendor_id=None, department_id=None):
        return [r for r in self.rows if r[0].invoice_date <= to_date
                and (vendor_id is None or r[1] == vendor_id)]

    def cleared_allocations(self, paid_from=None, paid_to=None, vendor_id=None, department_id=None):
        return [a for a in self.allocations
                if (paid_from is None or a[2] >= paid_from)
                and (paid_to is None or a[2] <= paid_to)
                and (vendor_id is None or a[1] == vendor_id)]

    def decision_dates(self, ids):
        return {i: d for i, d in self.decisions.items() if i in set(ids)}

    def received_dates(self, ids):
        return {i: d for i, d in self.received.items() if i in set(ids)}

    def open_issues(self, ids):
        return {i: t for i, t in self.issues.items() if i in set(ids)}

    def vendors_with_invoices(self):
        return [(1, "CloudNest")]

    def departments(self):
        return [(7, "Engineering")]


def service(dao, today=TODAY):
    svc = FinanceOverviewService(db=None, today=today)
    svc.dao = dao
    return svc


# ---------------------------------------------------------------------------
# Flow figures
# ---------------------------------------------------------------------------
def test_billed_counts_only_invoices_dated_in_the_period():
    dao = FakeDAO([
        _row(1, "APPROVED", "1000", D(2026, 11, 20), D(2026, 12, 20)),
        _row(2, "APPROVED", "2000", D(2026, 12, 5), D(2027, 1, 4)),
        _row(3, "APPROVED", "4000", D(2026, 12, 25), D(2027, 1, 24)),
    ])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["metrics"]["billed"] == "6000.00"
    assert out["metrics"]["billed_count"] == 2


def test_rejected_invoices_are_not_spend_and_not_a_payable():
    dao = FakeDAO([
        _row(1, "REJECTED", "5000", D(2026, 12, 2), D(2027, 1, 1)),
        _row(2, "APPROVED", "1000", D(2026, 12, 2), D(2027, 1, 1)),
    ])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["metrics"]["billed"] == "1000.00"
    assert out["metrics"]["outstanding"] == "1000.00"


def test_paid_is_dated_by_when_the_payment_cleared():
    dao = FakeDAO(
        [_row(1, "PAID", "1000", D(2026, 11, 1), D(2026, 12, 1))],
        allocations=[(1, 1, D(2026, 12, 3), Decimal("1000"), "INR")],
    )
    november = service(dao).ap_overview(D(2026, 11, 1), D(2026, 11, 30))
    december = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert november["metrics"]["paid"] == "0.00"
    assert december["metrics"]["paid"] == "1000.00"


# ---------------------------------------------------------------------------
# Balances are a snapshot, not today's amount_paid
# ---------------------------------------------------------------------------
def test_outstanding_is_rebuilt_as_at_the_period_end():
    """The invoice is settled today, but was still fully owed at the end of November."""
    dao = FakeDAO(
        [_row(1, "PAID", "1000", D(2026, 11, 1), D(2026, 11, 20))],
        allocations=[(1, 1, D(2026, 12, 10), Decimal("1000"), "INR")],
    )
    november = service(dao).ap_overview(D(2026, 11, 1), D(2026, 11, 30))
    december = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert november["metrics"]["outstanding"] == "1000.00"
    assert december["metrics"]["outstanding"] == "0.00"


def test_partial_payment_leaves_the_remaining_balance_outstanding():
    dao = FakeDAO(
        [_row(1, "PARTIALLY_PAID", "1000", D(2026, 12, 1), D(2026, 12, 20))],
        allocations=[(1, 1, D(2026, 12, 15), Decimal("400"), "INR")],
    )
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["metrics"]["outstanding"] == "600.00"


def test_invoice_awaiting_approval_is_pending_not_outstanding():
    dao = FakeDAO([_row(1, "PENDING_APPROVAL", "1000", D(2026, 12, 2), D(2027, 1, 1))])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["metrics"]["outstanding"] == "0.00"
    assert out["metrics"]["pending_count"] == 1
    assert out["metrics"]["pending_amount"] == "1000.00"


def test_a_decided_invoice_is_no_longer_pending():
    dao = FakeDAO(
        [_row(1, "APPROVED", "1000", D(2026, 12, 2), D(2027, 1, 1))],
        decisions={1: D(2026, 12, 6)},
    )
    assert service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["metrics"]["pending_count"] == 0


def test_disputed_invoice_stays_on_the_books():
    dao = FakeDAO([_row(1, "DISPUTED", "1000", D(2026, 12, 2), D(2026, 12, 10))])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["metrics"]["outstanding"] == "1000.00"


# ---------------------------------------------------------------------------
# Ageing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("due_date, bucket", [
    (D(2027, 1, 15), "current"),   # not yet due
    (D(2026, 12, 20), "d30"),      # 11 days past due
    (D(2026, 11, 20), "d60"),      # 41
    (D(2026, 10, 20), "d90"),      # 72
    (D(2026, 7, 20), "d90p"),      # 164
])
def test_ageing_buckets(due_date, bucket):
    dao = FakeDAO([_row(1, "APPROVED", "1000", D(2026, 7, 1), due_date)])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    filled = {b["key"]: b["amount"] for b in out["ageing"] if b["amount"] != "0.00"}
    assert filled == {bucket: "1000.00"}


def test_an_invoice_with_no_verified_due_date_is_never_reported_overdue():
    dao = FakeDAO([_row(1, "APPROVED", "1000", D(2026, 7, 1), None)])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["metrics"]["overdue"] == "0.00"
    assert [b for b in out["ageing"] if b["key"] == "current"][0]["amount"] == "1000.00"


def test_ageing_is_taken_at_the_period_end_not_today():
    """31 days overdue by 31 Dec, but only 1 day overdue at the end of November."""
    dao = FakeDAO([_row(1, "APPROVED", "1000", D(2026, 11, 1), D(2026, 11, 30))])
    november = service(dao).ap_overview(D(2026, 11, 1), D(2026, 11, 30))
    december = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert [b for b in november["ageing"] if b["key"] == "current"][0]["amount"] == "1000.00"
    assert [b for b in december["ageing"] if b["key"] == "d60"][0]["amount"] == "1000.00"


# ---------------------------------------------------------------------------
# Trend series
# ---------------------------------------------------------------------------
def test_monthly_series_extends_back_to_the_minimum_window():
    dao = FakeDAO([_row(1, "APPROVED", "1000", D(2026, 12, 2), D(2027, 1, 1))])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31), trend_min_months=6)
    assert len(out["monthly"]) == 6
    assert out["monthly"][0]["month"] == D(2026, 7, 1)
    assert [m["selected"] for m in out["monthly"]] == [False] * 5 + [True]


def test_monthly_series_keeps_every_month_of_a_longer_period():
    dao = FakeDAO([])
    out = service(dao).ap_overview(D(2026, 1, 1), D(2026, 12, 31), trend_min_months=6)
    assert len(out["monthly"]) == 12
    assert all(m["selected"] for m in out["monthly"])


def test_the_current_month_is_flagged_partial():
    dao = FakeDAO([])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["monthly"][-1]["partial"] is True


# ---------------------------------------------------------------------------
# Vendor breakdown
# ---------------------------------------------------------------------------
def test_vendor_on_time_percentage():
    dao = FakeDAO(
        [
            _row(1, "PAID", "1000", D(2026, 12, 1), D(2026, 12, 20)),
            _row(2, "PAID", "1000", D(2026, 12, 1), D(2026, 12, 10)),
        ],
        allocations=[
            (1, 1, D(2026, 12, 18), Decimal("1000"), "INR"),   # on time
            (2, 1, D(2026, 12, 22), Decimal("1000"), "INR"),   # late
        ],
    )
    vendor = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["vendors"][0]
    assert vendor["paid_invoices"] == 2
    assert vendor["on_time_pct"] == 50
    assert vendor["paid"] == "2000.00"


def test_vendor_outstanding_splits_into_current_and_overdue():
    dao = FakeDAO([
        _row(1, "APPROVED", "1000", D(2026, 11, 1), D(2026, 11, 15)),   # overdue
        _row(2, "APPROVED", "500", D(2026, 12, 1), D(2027, 1, 20)),     # not due
    ])
    vendor = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["vendors"][0]
    assert vendor["outstanding"] == "1500.00"
    assert vendor["overdue"] == "1000.00"
    assert vendor["current"] == "500.00"
    assert vendor["open_count"] == 2


def test_vendor_category_is_the_one_it_billed_most_for():
    dao = FakeDAO([
        _row(1, "APPROVED", "100", D(2026, 12, 1), D(2027, 1, 1), category="Travel"),
        _row(2, "APPROVED", "900", D(2026, 12, 2), D(2027, 1, 2), category="Cloud & Hosting"),
    ])
    assert service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["vendors"][0]["category"] == "Cloud & Hosting"


# ---------------------------------------------------------------------------
# Spend by category
# ---------------------------------------------------------------------------
def test_spend_by_category_is_sorted_and_groups_uncategorised():
    dao = FakeDAO([
        _row(1, "APPROVED", "100", D(2026, 12, 1), D(2027, 1, 1), category="Travel"),
        _row(2, "APPROVED", "900", D(2026, 12, 2), D(2027, 1, 2), category="Cloud & Hosting"),
        _row(3, "APPROVED", "50", D(2026, 12, 3), D(2027, 1, 3), category=None),
    ])
    rows = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["spend_by_category"]
    assert [r["category"] for r in rows] == ["Cloud & Hosting", "Travel", "Uncategorised"]


# ---------------------------------------------------------------------------
# Live queues
# ---------------------------------------------------------------------------
def test_queues_split_by_what_each_invoice_is_waiting_for():
    dao = FakeDAO(
        [
            _row(1, "PENDING_APPROVAL", "100", D(2026, 12, 20), D(2027, 1, 19)),
            _row(2, "APPROVED", "200", D(2026, 11, 1), D(2026, 12, 1)),     # overdue
            _row(3, "READY_FOR_PAYMENT", "300", D(2026, 12, 1), D(2027, 1, 10)),  # due in 12 days
            _row(4, "APPROVED", "400", D(2026, 12, 1), D(2027, 6, 1)),      # too far out
        ],
        received={1: D(2026, 12, 21)},
    )
    queues = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["queues"]
    assert [i["invoice_id"] for i in queues["approvals"]] == [1]
    assert queues["approvals"][0]["age_days"] == 8
    assert [i["invoice_id"] for i in queues["overdue"]] == [2]
    assert queues["overdue"][0]["age_days"] == 28
    assert [i["invoice_id"] for i in queues["upcoming"]] == [3]
    assert queues["upcoming"][0]["age_days"] == 12


def test_queues_are_live_and_ignore_the_selected_period():
    """A payment due next week is coming up whatever period is on screen."""
    dao = FakeDAO([_row(1, "READY_FOR_PAYMENT", "300", D(2026, 12, 1), D(2027, 1, 3))])
    out = service(dao).ap_overview(D(2026, 1, 1), D(2026, 1, 31))
    assert [i["invoice_id"] for i in out["queues"]["upcoming"]] == [1]


def test_a_paid_invoice_leaves_the_queues():
    dao = FakeDAO(
        [_row(1, "PAID", "300", D(2026, 11, 1), D(2026, 12, 1))],
        allocations=[(1, 1, D(2026, 12, 1), Decimal("300"), "INR")],
    )
    queues = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["queues"]
    assert queues["overdue"] == [] and queues["upcoming"] == []


def test_queue_item_carries_its_open_exception():
    dao = FakeDAO(
        [_row(1, "RETURNED_FOR_REVIEW", "100", D(2026, 12, 20), D(2027, 1, 19))],
        issues={1: "PO amount mismatch"},
    )
    item = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))["queues"]["approvals"][0]
    assert item["exception"] == "PO amount mismatch"
    assert item["kind"] == "Invoice review"


# ---------------------------------------------------------------------------
# Comparison period, currency, validation
# ---------------------------------------------------------------------------
def test_previous_period_metrics_are_returned_when_asked_for():
    dao = FakeDAO([
        _row(1, "APPROVED", "1000", D(2026, 11, 10), D(2026, 12, 10)),
        _row(2, "APPROVED", "3000", D(2026, 12, 10), D(2027, 1, 9)),
    ])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31), D(2026, 11, 1), D(2026, 11, 30))
    assert out["metrics"]["billed"] == "3000.00"
    assert out["prev_metrics"]["billed"] == "1000.00"


def test_no_comparison_requested_means_no_previous_metrics():
    out = service(FakeDAO([])).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["prev_metrics"] is None and out["prev_period"] is None


def test_currencies_are_never_summed_together():
    dao = FakeDAO([
        _row(1, "APPROVED", "1000", D(2026, 12, 1), D(2027, 1, 1)),
        _row(2, "APPROVED", "2000", D(2026, 12, 2), D(2027, 1, 2)),
        _row(3, "APPROVED", "50", D(2026, 12, 3), D(2027, 1, 3), currency="USD"),
    ])
    out = service(dao).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["currency"] == "INR"
    assert out["metrics"]["billed"] == "3000.00"
    assert "USD" in out["currency_note"]


def test_empty_data_still_returns_a_whole_response():
    out = service(FakeDAO([])).ap_overview(D(2026, 12, 1), D(2026, 12, 31))
    assert out["metrics"]["billed"] == "0.00"
    assert out["currency"] == "INR" and out["currency_note"] is None
    assert len(out["ageing"]) == 5
    assert out["vendors"] == [] and out["queues"]["approvals"] == []


@pytest.mark.parametrize("args, message", [
    ((D(2026, 12, 31), D(2026, 12, 1)), "on or before"),
    ((D(2024, 1, 1), D(2026, 12, 1)), "longer than"),
])
def test_invalid_periods_are_rejected(args, message):
    with pytest.raises(ValueError, match=message):
        service(FakeDAO([])).ap_overview(*args)


def test_a_half_given_comparison_period_is_rejected():
    with pytest.raises(ValueError, match="together"):
        service(FakeDAO([])).ap_overview(D(2026, 12, 1), D(2026, 12, 31), prev_from_date=D(2026, 11, 1))
