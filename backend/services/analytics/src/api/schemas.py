"""Pydantic I/O models for the analytics service.

Responses only: the analytics screen is a read, so there is no request body to
validate — the date range and filters arrive as query parameters.
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class AnalyticsKpiResponse(BaseModel):
    """One headline card of the analytics report."""

    id: str = Field(..., description="Card identity: total-leads, active, sale or lost")
    label: str = Field(..., description="Card title")
    value: int = Field(..., ge=0, description="The number the card displays")
    previous_value: Optional[int] = Field(
        None,
        description="Same metric over the equally long window before the selected one",
    )
    delta: Optional[float] = Field(
        None,
        description=(
            "Percent change against the previous window; null without a baseline, "
            "and always null for Active, which is a snapshot of today"
        ),
    )
    hint: str = Field(..., description="One line explaining the metric")


class AnalyticsHealthResponse(BaseModel):
    """The money and overdue facts that are not lead counts."""

    won_value: float = Field(
        ..., ge=0, description="Catalogue value of the products on the won leads"
    )
    currency: str = Field("PKR", description="ISO currency code of the won value")
    overdue_follow_ups: int = Field(
        ...,
        ge=0,
        description="Cohort open leads whose follow-up date has already passed",
    )


class AnalyticsTrendPointResponse(BaseModel):
    """One month of the lead flow chart."""

    period_start: datetime = Field(
        ...,
        description="First day of the month (UTC, naive) so the browser labels it locally",
    )
    leads: int = Field(..., ge=0, description="Leads captured in that month")
    sales: int = Field(..., ge=0, description="Cohort leads won in that month")
    lost: int = Field(..., ge=0, description="Cohort leads lost in that month")


class AnalyticsStageRowResponse(BaseModel):
    """Open cohort leads sitting in one pipeline stage."""

    key: str = Field(..., description="Pipeline stage id, or `unassigned`")
    name: str = Field(..., description="Stage name to display")
    count: int = Field(..., ge=0, description="Open leads in this stage")
    percent: float = Field(..., ge=0, le=100, description="Share of all open cohort leads")


class AnalyticsAgeBucketResponse(BaseModel):
    """How many open cohort leads have been waiting for this long."""

    id: str = Field(..., description="Bucket identity: 0-7d, 8-14d, 15-30d or 31d+")
    count: int = Field(..., ge=0, description="Open leads in this bucket")


class AnalyticsBreakdownRowResponse(BaseModel):
    """One row of a breakdown table: a team member, source, product or city.

    ``active`` is the part of ``leads`` still open and ``closed`` the rest, so
    the two add up to ``leads``. ``sale`` counts the cohort leads won inside the
    window. Every ratio the table shows is derived in the browser.
    """

    key: str = Field(..., description="Stable row identity within the table")
    label: str = Field(..., description="Primary text the table prints")
    sublabel: Optional[str] = Field(
        None,
        description="Secondary line under the label, e.g. a product's catalogue category",
    )
    leads: int = Field(..., ge=0, description="Leads this row captured in the window")
    active: int = Field(..., ge=0, description="Of those, still open today")
    closed: int = Field(..., ge=0, description="Of those, no longer open")
    sale: int = Field(..., ge=0, description="Of those, won inside the window")


class AnalyticsFilterOptionResponse(BaseModel):
    """One selectable value in the report's filter bar."""

    value: str = Field(..., description="UUID, as accepted by the matching filter param")
    label: str = Field(..., description="Display name")


class AnalyticsReportResponse(BaseModel):
    """The whole analytics screen in one payload.

    One read for every panel, so the cards, the chart and the tables describe
    the same cohort of leads and cannot contradict each other.
    """

    start_at: datetime = Field(..., description="Inclusive start of the selected window")
    end_at: datetime = Field(..., description="Inclusive end of the selected window")
    kpis: List[AnalyticsKpiResponse] = Field(
        default_factory=list, description="The four headline cards, in render order"
    )
    health: AnalyticsHealthResponse
    trend: List[AnalyticsTrendPointResponse] = Field(
        default_factory=list, description="Lead flow per month, oldest first"
    )
    stages: List[AnalyticsStageRowResponse] = Field(
        default_factory=list,
        description="Open cohort leads per pipeline stage, in pipeline order",
    )
    aging: List[AnalyticsAgeBucketResponse] = Field(
        default_factory=list,
        description="Open cohort leads per age bucket, oldest bucket last",
    )
    users: List[AnalyticsBreakdownRowResponse] = Field(
        default_factory=list, description="Team performance, busiest first"
    )
    sources: List[AnalyticsBreakdownRowResponse] = Field(
        default_factory=list, description="Source performance, busiest first"
    )
    products: List[AnalyticsBreakdownRowResponse] = Field(
        default_factory=list, description="Product performance, busiest first"
    )
    cities: List[AnalyticsBreakdownRowResponse] = Field(
        default_factory=list, description="City performance, busiest first"
    )
    user_options: List[AnalyticsFilterOptionResponse] = Field(
        default_factory=list,
        description="Tenant users as filter-bar options; read without the current filters",
    )
    category_options: List[AnalyticsFilterOptionResponse] = Field(
        default_factory=list,
        description="Catalogue categories as filter-bar options; read without the current filters",
    )
