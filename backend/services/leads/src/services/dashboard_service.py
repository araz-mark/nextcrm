"""Lead dashboard aggregation service.

Read-only reporting over the tenant's leads: headline KPIs (created, open right
now, won, lost), a zero-filled trend series bucketed at the hour/day/week/month
granularity that fits the window, and the open-lead funnel in pipeline stage
order. Everything is computed with aggregate SQL in one connection; nothing is
written and no migration is required.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from backend.libs.common.exceptions import ValidationException
from backend.libs.common.logging import get_logger
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)

# Ten years: keeps generate_series bucket counts bounded for custom ranges.
_MAX_RANGE_DAYS = 3660

_GRANULARITY_STEPS: Dict[str, str] = {
    "hour": "1 hour",
    "day": "1 day",
    "week": "1 week",
    "month": "1 month",
}

# One pass over the tenant's leads: the selected window, the equally long window
# before it (for deltas) and the open-right-now snapshot.
_METRICS_SQL = """
SELECT
    COUNT(*) FILTER (
        WHERE l.created_at >= %(start)s AND l.created_at <= %(end)s
    ) AS leads_current,
    COUNT(*) FILTER (
        WHERE l.created_at >= %(previous_start)s AND l.created_at < %(start)s
    ) AS leads_previous,
    COUNT(*) FILTER (
        WHERE st.slug = 'won'
          AND l.won_at >= %(start)s AND l.won_at <= %(end)s
    ) AS sales_current,
    COUNT(*) FILTER (
        WHERE st.slug = 'won'
          AND l.won_at >= %(previous_start)s AND l.won_at < %(start)s
    ) AS sales_previous,
    COUNT(*) FILTER (
        WHERE l.active_status = 'closed'::leadstatus
          AND st.slug IS DISTINCT FROM 'won'
          AND l.closed_at >= %(start)s AND l.closed_at <= %(end)s
    ) AS lost_current,
    COUNT(*) FILTER (
        WHERE l.active_status = 'closed'::leadstatus
          AND st.slug IS DISTINCT FROM 'won'
          AND l.closed_at >= %(previous_start)s AND l.closed_at < %(start)s
    ) AS lost_previous,
    COUNT(*) FILTER (WHERE l.active_status = 'open'::leadstatus) AS active_now
FROM leads l
LEFT JOIN lead_stages st
       ON st.id = l.stage_id AND st.tenant_id = l.tenant_id
WHERE l.tenant_id = %(tenant_id)s
"""

# Every tenant stage in pipeline order, including stages with zero open leads.
_FUNNEL_SQL = """
SELECT
    st.id AS stage_id,
    st.name AS stage_name,
    COUNT(l.id) AS lead_count
FROM lead_stages st
LEFT JOIN leads l
       ON l.stage_id = st.id
      AND l.tenant_id = st.tenant_id
      AND l.active_status = 'open'::leadstatus
WHERE st.tenant_id = %(tenant_id)s
GROUP BY st.id, st.name, st.position, st.created_at
ORDER BY st.position ASC, st.created_at ASC, st.id ASC
"""

# Open leads whose stage_id is null or points outside the tenant's stages.
# They close the funnel so its total always equals the Active Leads card.
_UNASSIGNED_SQL = """
SELECT COUNT(l.id) AS lead_count
FROM leads l
LEFT JOIN lead_stages st
       ON st.id = l.stage_id AND st.tenant_id = l.tenant_id
WHERE l.tenant_id = %(tenant_id)s
  AND l.active_status = 'open'::leadstatus
  AND st.id IS NULL
"""

# Buckets are cut in the viewer's local wall-clock time (``offset`` minutes
# east of UTC) so a "day" bucket starts at the user's midnight rather than
# UTC midnight, then converted back to a UTC instant for the browser.
_TREND_SQL = """
WITH buckets AS (
    SELECT generate_series(
        date_trunc(
            %(unit)s,
            (%(start)s::timestamptz AT TIME ZONE 'UTC') + make_interval(mins => %(offset)s::int)
        ),
        date_trunc(
            %(unit)s,
            (%(series_end)s::timestamptz AT TIME ZONE 'UTC') + make_interval(mins => %(offset)s::int)
        ),
        %(step)s::interval
    ) AS bucket
),
created AS (
    SELECT
        date_trunc(
            %(unit)s,
            (l.created_at AT TIME ZONE 'UTC') + make_interval(mins => %(offset)s::int)
        ) AS bucket,
        COUNT(*) AS lead_count
    FROM leads l
    WHERE l.tenant_id = %(tenant_id)s
      AND l.created_at >= %(start)s AND l.created_at <= %(end)s
    GROUP BY 1
),
won AS (
    SELECT
        date_trunc(
            %(unit)s,
            (l.won_at AT TIME ZONE 'UTC') + make_interval(mins => %(offset)s::int)
        ) AS bucket,
        COUNT(*) AS lead_count
    FROM leads l
    JOIN lead_stages st
      ON st.id = l.stage_id AND st.tenant_id = l.tenant_id
    WHERE l.tenant_id = %(tenant_id)s
      AND st.slug = 'won'
      AND l.won_at >= %(start)s AND l.won_at <= %(end)s
    GROUP BY 1
),
lost AS (
    SELECT
        date_trunc(
            %(unit)s,
            (l.closed_at AT TIME ZONE 'UTC') + make_interval(mins => %(offset)s::int)
        ) AS bucket,
        COUNT(*) AS lead_count
    FROM leads l
    LEFT JOIN lead_stages st
      ON st.id = l.stage_id AND st.tenant_id = l.tenant_id
    WHERE l.tenant_id = %(tenant_id)s
      AND l.active_status = 'closed'::leadstatus
      AND st.slug IS DISTINCT FROM 'won'
      AND l.closed_at >= %(start)s AND l.closed_at <= %(end)s
    GROUP BY 1
)
SELECT
    ((b.bucket - make_interval(mins => %(offset)s::int)) AT TIME ZONE 'UTC') AS period_start,
    COALESCE(c.lead_count, 0) AS leads,
    COALESCE(w.lead_count, 0) AS sales,
    COALESCE(x.lead_count, 0) AS lost
FROM buckets b
LEFT JOIN created c ON c.bucket = b.bucket
LEFT JOIN won w ON w.bucket = b.bucket
LEFT JOIN lost x ON x.bucket = b.bucket
ORDER BY b.bucket ASC
"""


# ---------------------------------------------------------------------------
# Window helpers
# ---------------------------------------------------------------------------


def _coerce_utc(value: datetime) -> datetime:
    """Treat naive timestamps as UTC; normalise aware ones to UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def resolve_window(
    start: Optional[datetime],
    end: Optional[datetime],
    *,
    now: datetime,
) -> Tuple[datetime, datetime]:
    """Validate the requested range; default to the current month so far."""
    if start is None and end is None:
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return month_start, now
    if start is None or end is None:
        raise ValidationException(
            "Both 'from' and 'to' are required together", field="from"
        )
    window_start = _coerce_utc(start)
    window_end = _coerce_utc(end)
    if window_start > window_end:
        raise ValidationException(
            "'from' must be before or equal to 'to'", field="from"
        )
    if window_end - window_start > timedelta(days=_MAX_RANGE_DAYS):
        raise ValidationException(
            f"Date range cannot exceed {_MAX_RANGE_DAYS} days", field="to"
        )
    return window_start, window_end


def pick_granularity(span: timedelta) -> str:
    """Choose the trend bucket size from the width of the selected window."""
    if span <= timedelta(hours=36):
        return "hour"
    if span <= timedelta(days=60):
        return "day"
    if span <= timedelta(days=180):
        return "week"
    return "month"


def _delta(current: int, previous: int) -> Optional[float]:
    """Percent change against the previous window; ``None`` when there is no
    baseline to divide by."""
    if previous <= 0:
        return None
    return round((current - previous) / previous * 100, 1)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class LeadDashboardService:
    """Aggregates the lead dashboard for one tenant."""

    async def get_dashboard(
        self,
        *,
        tenant_id: str,
        start_at: Optional[datetime] = None,
        end_at: Optional[datetime] = None,
        tz_offset_minutes: int = 0,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        window_start, window_end = resolve_window(start_at, end_at, now=now)
        previous_start = window_start - (window_end - window_start)
        granularity = pick_granularity(window_end - window_start)
        offset = max(-840, min(840, int(tz_offset_minutes or 0)))
        # Future part of a range (e.g. the rest of today) would only yield empty
        # trailing buckets, so the trend stops at "now".
        series_end = min(window_end, now)
        if series_end < window_start:
            series_end = window_start

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        _METRICS_SQL,
                        {
                            "tenant_id": tenant_id,
                            "start": window_start,
                            "end": window_end,
                            "previous_start": previous_start,
                        },
                    )
                    metrics = await cur.fetchone() or {}

                    await cur.execute(_FUNNEL_SQL, {"tenant_id": tenant_id})
                    stage_rows = list(await cur.fetchall())

                    await cur.execute(_UNASSIGNED_SQL, {"tenant_id": tenant_id})
                    unassigned_row = await cur.fetchone() or {}

                    await cur.execute(
                        _TREND_SQL,
                        {
                            "tenant_id": tenant_id,
                            "start": window_start,
                            "end": window_end,
                            "series_end": series_end,
                            "unit": granularity,
                            "step": _GRANULARITY_STEPS[granularity],
                            "offset": offset,
                        },
                    )
                    trend_rows = list(await cur.fetchall())

            leads_current = int(metrics.get("leads_current") or 0)
            leads_previous = int(metrics.get("leads_previous") or 0)
            sales_current = int(metrics.get("sales_current") or 0)
            sales_previous = int(metrics.get("sales_previous") or 0)
            lost_current = int(metrics.get("lost_current") or 0)
            lost_previous = int(metrics.get("lost_previous") or 0)
            active_now = int(metrics.get("active_now") or 0)

            kpis = [
                {
                    "id": "leads",
                    "label": "Leads",
                    "value": leads_current,
                    "previous_value": leads_previous,
                    "delta": _delta(leads_current, leads_previous),
                    "hint": "Created in the selected period",
                },
                {
                    "id": "active",
                    "label": "Active Leads",
                    "value": active_now,
                    "previous_value": None,
                    "delta": None,
                    "hint": "Open in the pipeline right now",
                },
                {
                    "id": "sales",
                    "label": "Sales",
                    "value": sales_current,
                    "previous_value": sales_previous,
                    "delta": _delta(sales_current, sales_previous),
                    "hint": "Moved to Won in the selected period",
                },
                {
                    "id": "lost",
                    "label": "Lost",
                    "value": lost_current,
                    "previous_value": lost_previous,
                    "delta": _delta(lost_current, lost_previous),
                    "hint": "Closed without a win in the selected period",
                },
            ]

            funnel_rows = [
                {
                    "key": str(row["stage_id"]),
                    "name": row["stage_name"],
                    "count": int(row["lead_count"] or 0),
                }
                for row in stage_rows
            ]
            unassigned = int(unassigned_row.get("lead_count") or 0)
            if unassigned > 0:
                funnel_rows.append(
                    {"key": "unassigned", "name": "Unassigned", "count": unassigned}
                )
            open_total = sum(row["count"] for row in funnel_rows)
            funnel = [
                {
                    **row,
                    "percent": round(row["count"] / open_total * 100, 1)
                    if open_total > 0
                    else 0.0,
                }
                for row in funnel_rows
            ]

            trend = []
            for row in trend_rows:
                period_start = row["period_start"]
                if period_start.tzinfo is None:
                    period_start = period_start.replace(tzinfo=timezone.utc)
                else:
                    period_start = period_start.astimezone(timezone.utc)
                trend.append(
                    {
                        "period_start": period_start,
                        "leads": int(row["leads"] or 0),
                        "sales": int(row["sales"] or 0),
                        "lost": int(row["lost"] or 0),
                    }
                )

            return {
                "start_at": window_start,
                "end_at": window_end,
                "granularity": granularity,
                "kpis": kpis,
                "trend": trend,
                "funnel": funnel,
            }

        result = await with_connection_retry(_query)
        logger.info(
            "Lead dashboard computed: tenant_id=%s granularity=%s trend_points=%d",
            tenant_id,
            result["granularity"],
            len(result["trend"]),
        )
        return result


_lead_dashboard_service: Optional[LeadDashboardService] = None


def get_lead_dashboard_service() -> LeadDashboardService:
    """Return the process-wide lead dashboard service."""
    global _lead_dashboard_service
    if _lead_dashboard_service is None:
        _lead_dashboard_service = LeadDashboardService()
    return _lead_dashboard_service
