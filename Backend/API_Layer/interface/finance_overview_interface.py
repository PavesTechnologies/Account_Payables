# Backend/API_Layer/interface/finance_overview_interface.py
"""Response shapes for the AP block of the Financial Overview dashboard
(/apm/dashboard/finance-overview/ap).

Amounts are decimal strings at 2 dp, never floats, matching the convention in
dashboard_interface.py - the frontend formats them, and JSON floats would lose
paise on large payables. Every amount in one response is in `currency`; see
`currency_note` when the filtered set is not single-currency.
"""
import datetime
from typing import List, Optional

from pydantic import BaseModel


class FinanceOverviewPeriodDTO(BaseModel):
    from_date: datetime.date
    to_date: datetime.date


class FinanceOverviewFiltersDTO(BaseModel):
    vendor_id: Optional[int] = None
    department_id: Optional[int] = None


class ApMetricsDTO(BaseModel):
    """Flow figures (billed, paid) sum the records dated inside the period.
    Balance figures (outstanding, overdue) are a snapshot as at period.to_date."""

    billed: str
    billed_count: int
    paid: str
    outstanding: str
    overdue: str
    overdue_count: int
    pending_count: int
    pending_amount: str
    ready_count: int
    ready_amount: str


class ApAgeingBucketDTO(BaseModel):
    key: str          # current | d30 | d60 | d90 | d90p
    label: str
    amount: str
    count: int


class ApMonthPointDTO(BaseModel):
    month: datetime.date   # first day of the month
    billed: str
    paid: str
    selected: bool         # inside the selected period
    partial: bool          # month is not over yet (as at today)


class ApVendorRowDTO(BaseModel):
    vendor_id: int
    name: str
    category: Optional[str] = None     # dominant purchase category by billed amount
    department: Optional[str] = None
    terms: Optional[str] = None
    billed: str
    paid: str
    outstanding: str
    overdue: str
    current: str
    open_count: int
    paid_invoices: int
    on_time_pct: Optional[int] = None  # null when nothing was paid in the period


class ApCategorySpendDTO(BaseModel):
    category: str
    amount: str
    count: int


class ApQueueItemDTO(BaseModel):
    invoice_id: int
    number: str
    vendor_id: int
    vendor: str
    department: Optional[str] = None
    category: Optional[str] = None
    amount: str
    balance: str
    currency: str
    invoice_date: datetime.date
    received_date: Optional[datetime.date] = None
    due_date: Optional[datetime.date] = None
    status: Optional[str] = None        # raw AP status code
    status_label: Optional[str] = None
    kind: str                           # what the row is waiting for, for grouping
    waiting_since: Optional[datetime.date] = None
    age_days: int
    exception: Optional[str] = None


class ApQueuesDTO(BaseModel):
    approvals: List[ApQueueItemDTO]
    overdue: List[ApQueueItemDTO]
    upcoming: List[ApQueueItemDTO]


class FinanceOverviewApDTO(BaseModel):
    generated_at: datetime.datetime
    as_of: datetime.date
    period: FinanceOverviewPeriodDTO
    prev_period: Optional[FinanceOverviewPeriodDTO] = None
    filters: FinanceOverviewFiltersDTO
    currency: str
    currency_note: Optional[str] = None
    metrics: ApMetricsDTO
    prev_metrics: Optional[ApMetricsDTO] = None
    ageing: List[ApAgeingBucketDTO]
    monthly: List[ApMonthPointDTO]
    vendors: List[ApVendorRowDTO]
    spend_by_category: List[ApCategorySpendDTO]
    queues: ApQueuesDTO


class FinanceOverviewVendorOptionDTO(BaseModel):
    vendor_id: int
    name: str


class FinanceOverviewDepartmentOptionDTO(BaseModel):
    department_id: int
    name: str


class FinanceOverviewOptionsDTO(BaseModel):
    vendors: List[FinanceOverviewVendorOptionDTO]
    departments: List[FinanceOverviewDepartmentOptionDTO]
