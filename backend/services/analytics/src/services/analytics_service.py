"""Lead analytics report service.

Deep, admin-facing reporting over the tenant's leads. The report is one
*cohort*: the leads captured inside the selected window (optionally narrowed by
assignee and/or catalogue category), followed to today. Counting every card,
chart and table over that one set is what lets a row's ``active + closed``
equal its ``leads`` and every dimension total the same cohort the cards above
it count.

Metric definitions:

* **Total Leads** — leads created inside the window.
* **Active Leads** — those cohort leads whose ``active_status`` is still open.
* **Sales** — cohort leads sitting in the built-in ``won`` stage with
  ``won_at`` inside the window.
* **Lost Leads** — cohort leads closed without sitting in the ``won`` stage,
  with ``closed_at`` inside the window.
* **Won value** — catalogue value of the products linked to the won leads
  (variant price when chosen, otherwise the item's default variant price).
* **Overdue follow-ups** — cohort open leads whose ``followup_at`` has passed.

Dimensions credit every lead exactly once:

* team — the primary owner (``lead_assignments.is_owner``), or Unassigned;
* source — the lead's ``lead_sources`` row, or Unknown;
* product — the single linked catalogue item, Custom for several, No products
  when none;
* city — the lead's city, or Unknown.

The monthly flow chart dates leads by creation, wins by ``won_at`` and losses
by ``closed_at`` so each month reads as "what happened in that month".
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from uuid import UUID

from backend.libs.common.exceptions import ValidationException
from backend.libs.common.logging import get_logger
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)

# Ten years: keeps the monthly generate_series buckets bounded.
_MAX_RANGE_DAYS = 3660
# Default window when the caller omits both bounds: the last 90 days.
_DEFAULT_WINDOW_DAYS = 90

_UNASSIGNED_BUCKET_KEY = "unassigned"
_UNASSIGNED_BUCKET_NAME = "Unassigned"
_UNKNOWN_CITY_LABEL = "Unknown"
_UNKNOWN_SOURCE_LABEL = "Unknown"
_UNASSIGNED_OWNER_LABEL = "Unassigned"

_AGE_BUCKET_IDS: Tuple[str, ...] = ("0-7d", "8-14d", "15-30d", "31d+")

# Shared prologue. ``scoped`` holds every lead of the current and the previous
# cohort with the flags the statements below filter on, so all of them describe
# one instant and one classification.
_COHORT_CTE = """
WITH params AS (
    SELECT
        %(previous_start)s::timestamptz AS previous_start,
        %(current_start)s::timestamptz AS current_start,
        %(current_end)s::timestamptz AS current_end,
        %(tenant_id)s::uuid AS tenant_id,
        %(user_ids)s::text AS user_ids,
        %(category_ids)s::text AS category_ids,
        now() AS as_of
),
scoped AS (
    SELECT
        l.id,
        l.tenant_id,
        l.created_at,
        l.source_id,
        l.city,
        l.stage_id,
        l.followup_at,
        l.won_at,
        l.closed_at,
        owner.owner_id AS owner_id,
        l.created_at >= p.current_start AS in_cohort,
        l.active_status = 'open'::leadstatus AS is_open,
        st.slug = 'won' AS in_won_stage,
        (
            st.slug = 'won'
            AND l.won_at >= p.current_start
            AND l.won_at <= p.current_end
        ) AS won_in_window,
        (
            st.slug = 'won'
            AND l.won_at >= p.previous_start
            AND l.won_at < p.current_start
        ) AS won_before,
        (
            l.active_status = 'closed'::leadstatus
            AND st.slug IS DISTINCT FROM 'won'
            AND l.closed_at >= p.current_start
            AND l.closed_at <= p.current_end
        ) AS lost_in_window,
        (
            l.active_status = 'closed'::leadstatus
            AND st.slug IS DISTINCT FROM 'won'
            AND l.closed_at >= p.previous_start
            AND l.closed_at < p.current_start
        ) AS lost_before
    FROM leads l
    CROSS JOIN params p
    LEFT JOIN lead_stages st
           ON st.id = l.stage_id AND st.tenant_id = l.tenant_id
    LEFT JOIN LATERAL (
        SELECT la.user_id AS owner_id
        FROM lead_assignments la
        WHERE la.tenant_id = l.tenant_id
          AND la.lead_id = l.id
          AND la.is_owner
        LIMIT 1
    ) owner ON TRUE
    WHERE l.tenant_id = p.tenant_id
      AND l.created_at >= p.previous_start
      AND l.created_at <= p.current_end
      AND (
          p.user_ids IS NULL
          OR owner.owner_id = ANY(string_to_array(p.user_ids, ',')::uuid[])
      )
      AND (
          p.category_ids IS NULL
          OR EXISTS (
              SELECT 1
              FROM lead_catalog_items lci
              JOIN catalog_items ci
                ON ci.id = lci.item_id AND ci.tenant_id = l.tenant_id
              WHERE lci.tenant_id = l.tenant_id
                AND lci.lead_id = l.id
                AND ci.category_id = ANY(string_to_array(p.category_ids, ',')::uuid[])
          )
      )
)
"""

# The four cards plus overdue follow-ups, in one pass over the scoped cohort.
_METRICS_SQL = """
SELECT
    COUNT(*) FILTER (WHERE in_cohort)::int AS leads,
    COUNT(*) FILTER (WHERE NOT in_cohort)::int AS previous_leads,
    COUNT(*) FILTER (WHERE in_cohort AND is_open)::int AS active,
    COUNT(*) FILTER (WHERE in_cohort AND won_in_window)::int AS sale,
    COUNT(*) FILTER (WHERE NOT in_cohort AND won_before)::int AS previous_sale,
    COUNT(*) FILTER (WHERE in_cohort AND lost_in_window)::int AS lost,
    COUNT(*) FILTER (WHERE NOT in_cohort AND lost_before)::int AS previous_lost,
    COUNT(*) FILTER (
        WHERE in_cohort
          AND is_open
          AND followup_at IS NOT NULL
          AND followup_at < (SELECT as_of FROM params)
    )::int AS overdue_follow_ups
FROM scoped
"""

# Catalogue value of the won leads. A lead with several product links sums each
# link; an item link without a chosen variant falls back to the item's default
# variant price. Leads without products contribute zero.
_WON_VALUE_SQL = """
SELECT
    COALESCE(SUM(COALESCE(cv.price, dv.price, 0)), 0)::float8 AS won_value,
    COALESCE(MIN(ci.currency), 'PKR') AS currency
FROM scoped s
LEFT JOIN lead_catalog_items lci
       ON lci.tenant_id = s.tenant_id AND lci.lead_id = s.id
LEFT JOIN catalog_items ci
       ON ci.tenant_id = s.tenant_id AND ci.id = lci.item_id
LEFT JOIN catalog_variants cv
       ON cv.tenant_id = s.tenant_id AND cv.id = lci.variant_id
LEFT JOIN LATERAL (
    SELECT v.price
    FROM catalog_variants v
    WHERE v.tenant_id = lci.tenant_id
      AND v.item_id = lci.item_id
      AND v.is_default
    LIMIT 1
) dv ON TRUE
WHERE s.in_cohort AND s.won_in_window
"""

# Monthly flow. Buckets are cut in UTC and returned naive so the browser labels
# the month in the viewer's own zone without shifting the bucket by a day.
_TREND_SQL = """
, buckets AS (
    SELECT generate_series(
        date_trunc('month', %(current_start)s::timestamptz AT TIME ZONE 'UTC'),
        date_trunc(
            'month',
            LEAST(%(current_end)s::timestamptz, (SELECT as_of FROM params)) AT TIME ZONE 'UTC'
        ),
        interval '1 month'
    ) AS period_start
),
created AS (
    SELECT
        date_trunc('month', s.created_at AT TIME ZONE 'UTC') AS period_start,
        COUNT(*)::int AS lead_count
    FROM scoped s
    WHERE s.in_cohort
    GROUP BY 1
),
won AS (
    SELECT
        date_trunc('month', s.won_at AT TIME ZONE 'UTC') AS period_start,
        COUNT(*)::int AS sale_count
    FROM scoped s
    WHERE s.in_cohort AND s.won_in_window
    GROUP BY 1
),
lost AS (
    SELECT
        date_trunc('month', s.closed_at AT TIME ZONE 'UTC') AS period_start,
        COUNT(*)::int AS lost_count
    FROM scoped s
    WHERE s.in_cohort AND s.lost_in_window
    GROUP BY 1
)
SELECT
    b.period_start,
    COALESCE(c.lead_count, 0)::int AS leads,
    COALESCE(w.sale_count, 0)::int AS sales,
    COALESCE(x.lost_count, 0)::int AS lost
FROM buckets b
LEFT JOIN created c ON c.period_start = b.period_start
LEFT JOIN won w ON w.period_start = b.period_start
LEFT JOIN lost x ON x.period_start = b.period_start
ORDER BY b.period_start ASC
"""

# Open leads per stage (cohort only). Stages are zero-filled in the service.
_STAGE_DISTRIBUTION_SQL = """
SELECT
    s.stage_id::text AS bucket_key,
    COUNT(*)::int AS lead_count
FROM scoped s
WHERE s.in_cohort AND s.is_open
GROUP BY 1
"""

# How long the cohort's open leads have been waiting, measured from created_at.
_AGEING_SQL = """
SELECT
    CASE
        WHEN (SELECT as_of FROM params) - s.created_at < interval '8 days' THEN '0-7d'
        WHEN (SELECT as_of FROM params) - s.created_at < interval '15 days' THEN '8-14d'
        WHEN (SELECT as_of FROM params) - s.created_at < interval '31 days' THEN '15-30d'
        ELSE '31d+'
    END AS bucket,
    COUNT(*)::int AS lead_count
FROM scoped s
WHERE s.in_cohort AND s.is_open
GROUP BY 1
"""

# Team performance, credited to the primary owner; falls back to Unassigned.
_OWNER_BREAKDOWN_SQL = """
SELECT
    COALESCE(s.owner_id::text, 'owner:none') AS dim_key,
    MIN(
        COALESCE(
            NULLIF(btrim(u.name), ''),
            NULLIF(btrim(u.email), ''),
            'Unassigned'
        )
    ) AS dim_label,
    NULL::text AS dim_sublabel,
    COUNT(*)::int AS leads,
    COUNT(*) FILTER (WHERE s.is_open)::int AS active,
    COUNT(*) FILTER (WHERE NOT s.is_open)::int AS closed,
    COUNT(*) FILTER (WHERE s.won_in_window)::int AS sale
FROM scoped s
LEFT JOIN users u
       ON u.id = s.owner_id AND u.tenant_id = s.tenant_id
WHERE s.in_cohort
GROUP BY 1
ORDER BY leads DESC, dim_label ASC
"""

# Source performance, credited to the lead's lead_sources row.
_SOURCE_BREAKDOWN_SQL = """
SELECT
    COALESCE(s.source_id::text, 'source:none') AS dim_key,
    MIN(COALESCE(NULLIF(btrim(src.name), ''), 'Unknown')) AS dim_label,
    NULL::text AS dim_sublabel,
    COUNT(*)::int AS leads,
    COUNT(*) FILTER (WHERE s.is_open)::int AS active,
    COUNT(*) FILTER (WHERE NOT s.is_open)::int AS closed,
    COUNT(*) FILTER (WHERE s.won_in_window)::int AS sale
FROM scoped s
LEFT JOIN lead_sources src
       ON src.id = s.source_id AND src.tenant_id = s.tenant_id
WHERE s.in_cohort
GROUP BY 1
ORDER BY leads DESC, dim_label ASC
"""

# City performance. ``leads.city`` is free text and nullable, so a lead without
# one still gets a row instead of dropping out of the table total.
_CITY_BREAKDOWN_SQL = """
SELECT
    'city:' || lower(COALESCE(NULLIF(btrim(s.city), ''), 'Unknown')) AS dim_key,
    MIN(COALESCE(NULLIF(btrim(s.city), ''), 'Unknown')) AS dim_label,
    NULL::text AS dim_sublabel,
    COUNT(*)::int AS leads,
    COUNT(*) FILTER (WHERE s.is_open)::int AS active,
    COUNT(*) FILTER (WHERE NOT s.is_open)::int AS closed,
    COUNT(*) FILTER (WHERE s.won_in_window)::int AS sale
FROM scoped s
WHERE s.in_cohort
GROUP BY 1
ORDER BY leads DESC, dim_label ASC
"""

# Product performance. Every lead is credited to exactly one row: its single
# qualifying catalogue item, Custom when it carries several, or No products.
# When the report is narrowed to catalogue categories, only matching links are
# considered so a filtered lead is never credited to an excluded category.
_PRODUCT_BREAKDOWN_SQL = """
, attributed AS (
    SELECT
        s.is_open,
        s.won_in_window,
        lines.line_count,
        lines.first_item_id,
        lines.first_name,
        lines.first_category
    FROM scoped s
    CROSS JOIN params p
    LEFT JOIN LATERAL (
        SELECT
            COUNT(*)::int AS line_count,
            (array_agg(ci.id ORDER BY lci.created_at, lci.id))[1] AS first_item_id,
            (array_agg(ci.name ORDER BY lci.created_at, lci.id))[1] AS first_name,
            (
                array_agg(
                    COALESCE(cc.name, ci.item_type::text)
                    ORDER BY lci.created_at, lci.id
                )
            )[1] AS first_category
        FROM lead_catalog_items lci
        JOIN catalog_items ci
          ON ci.id = lci.item_id AND ci.tenant_id = s.tenant_id
        LEFT JOIN catalog_categories cc
               ON cc.id = ci.category_id AND cc.tenant_id = s.tenant_id
        WHERE lci.tenant_id = s.tenant_id
          AND lci.lead_id = s.id
          AND (
              p.category_ids IS NULL
              OR ci.category_id = ANY(string_to_array(p.category_ids, ',')::uuid[])
          )
    ) lines ON TRUE
    WHERE s.in_cohort
)
SELECT
    CASE
        WHEN a.line_count = 0 THEN 'product:none'
        WHEN a.line_count > 1 THEN 'product:multiple'
        ELSE 'product:' || a.first_item_id::text
    END AS dim_key,
    MIN(
        CASE
            WHEN a.line_count = 0 THEN 'No products'
            WHEN a.line_count > 1 THEN 'Custom'
            ELSE a.first_name
        END
    ) AS dim_label,
    MIN(
        CASE
            WHEN a.line_count = 0 THEN NULL
            WHEN a.line_count > 1 THEN 'Multiple products'
            ELSE a.first_category
        END
    ) AS dim_sublabel,
    COUNT(*)::int AS leads,
    COUNT(*) FILTER (WHERE a.is_open)::int AS active,
    COUNT(*) FILTER (WHERE NOT a.is_open)::int AS closed,
    COUNT(*) FILTER (WHERE a.won_in_window)::int AS sale
FROM attributed a
GROUP BY 1
ORDER BY leads DESC, dim_label ASC
"""

_STAGES_SQL = """
SELECT id::text AS id, name
FROM lead_stages
WHERE tenant_id = %(tenant_id)s
ORDER BY position ASC, created_at ASC, id ASC
"""

# Filter-bar options. Deliberately not scoped to the window or current filters:
# an option that disappears once picked would trap the screen in a selection.
_USER_OPTIONS_SQL = """
SELECT
    u.id::text AS value,
    COALESCE(NULLIF(btrim(u.name), ''), u.email) AS label
FROM users u
WHERE u.tenant_id = %(tenant_id)s
ORDER BY label ASC, value ASC
"""

_CATEGORY_OPTIONS_SQL = """
SELECT
    cc.id::text AS value,
    cc.name AS label
FROM catalog_categories cc
WHERE cc.tenant_id = %(tenant_id)s
ORDER BY cc.position ASC, lower(cc.name) ASC, cc.id ASC
"""


# ---------------------------------------------------------------------------
# Window / filter helpers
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
    """Validate the requested range; default to the last 90 days."""
    if start is None and end is None:
        window_end = now
        window_start = window_end - timedelta(days=_DEFAULT_WINDOW_DAYS)
        return window_start, window_end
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


def parse_uuid_list(raw: Optional[str], *, field: str) -> Optional[str]:
    """Normalise a comma-separated UUID filter to a canonical comma string."""
    if raw is None:
        return None
    tokens = [part.strip() for part in raw.split(",") if part.strip()]
    if not tokens:
        return None
    normalized: List[str] = []
    for token in tokens:
        try:
            normalized.append(str(UUID(token)))
        except (ValueError, AttributeError, TypeError) as exc:
            raise ValidationException(
                f"'{field}' must be a comma-separated list of UUIDs", field=field
            ) from exc
    # Drop duplicates while keeping the caller's order.
    return ",".join(dict.fromkeys(normalized))


def _delta(current: int, previous: int) -> Optional[float]:
    """Percent change against the previous window; None without a baseline."""
    if previous <= 0:
        return None
    return round((current - previous) / previous * 100, 1)


def _count(row: Mapping[str, Any], key: str) -> int:
    """Read one count out of a result row, treating NULL as zero."""
    return int(row.get(key) or 0)


def _breakdown_rows(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Map one dimension's SQL rows onto the shared table row shape."""
    result: List[Dict[str, Any]] = []
    for row in rows:
        sublabel = row.get("dim_sublabel")
        result.append(
            {
                "key": str(row["dim_key"]),
                "label": str(row.get("dim_label") or ""),
                "sublabel": str(sublabel) if sublabel else None,
                "leads": _count(row, "leads"),
                "active": _count(row, "active"),
                "closed": _count(row, "closed"),
                "sale": _count(row, "sale"),
            }
        )
    return result


def _stage_rows(
    stages: Sequence[Mapping[str, Any]],
    count_rows: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """Lay the cohort's open leads out in pipeline order, zero-filled."""
    counts: Dict[str, int] = {
        str(row["bucket_key"]): _count(row, "lead_count")
        for row in count_rows
        if row.get("bucket_key") is not None
    }
    rows: List[Dict[str, Any]] = []
    for stage in stages:
        key = str(stage["id"])
        rows.append(
            {
                "key": key,
                "name": str(stage["name"]),
                "count": counts.pop(key, 0),
            }
        )
    unassigned = counts.pop(_UNASSIGNED_BUCKET_KEY, 0)
    if unassigned:
        rows.append(
            {
                "key": _UNASSIGNED_BUCKET_KEY,
                "name": _UNASSIGNED_BUCKET_NAME,
                "count": unassigned,
            }
        )
    rows.extend(
        {"key": key, "name": key, "count": counts[key]} for key in sorted(counts)
    )
    total = sum(row["count"] for row in rows)
    for row in rows:
        row["percent"] = round(row["count"] / total * 100, 1) if total > 0 else 0.0
    return rows


def _age_buckets(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Ageing buckets in canonical order; empty when nothing is open."""
    counts = {str(row["bucket"]): _count(row, "lead_count") for row in rows}
    if not any(counts.values()):
        return []
    return [
        {"id": bucket_id, "count": counts.get(bucket_id, 0)}
        for bucket_id in _AGE_BUCKET_IDS
    ]


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class AnalyticsService:
    """Tenant-scoped analytics report over the leads captured in a window."""

    async def get_lead_report(
        self,
        *,
        tenant_id: str,
        start_at: Optional[datetime] = None,
        end_at: Optional[datetime] = None,
        user_ids: Optional[str] = None,
        category_ids: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        window_start, window_end = resolve_window(start_at, end_at, now=now)
        previous_start = window_start - (window_end - window_start)
        user_filter = parse_uuid_list(user_ids, field="user_ids")
        category_filter = parse_uuid_list(category_ids, field="category_ids")

        params: Dict[str, Any] = {
            "tenant_id": tenant_id,
            "previous_start": previous_start,
            "current_start": window_start,
            "current_end": window_end,
            "user_ids": user_filter,
            "category_ids": category_filter,
        }

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(_COHORT_CTE + _METRICS_SQL, params)
                    metrics = await cur.fetchone() or {}

                    await cur.execute(_COHORT_CTE + _WON_VALUE_SQL, params)
                    won_row = await cur.fetchone() or {}

                    await cur.execute(_COHORT_CTE + _TREND_SQL, params)
                    trend_rows = list(await cur.fetchall())

                    await cur.execute(_COHORT_CTE + _STAGE_DISTRIBUTION_SQL, params)
                    stage_count_rows = list(await cur.fetchall())

                    await cur.execute(_COHORT_CTE + _AGEING_SQL, params)
                    ageing_rows = list(await cur.fetchall())

                    await cur.execute(_COHORT_CTE + _OWNER_BREAKDOWN_SQL, params)
                    owner_rows = list(await cur.fetchall())

                    await cur.execute(_COHORT_CTE + _SOURCE_BREAKDOWN_SQL, params)
                    source_rows = list(await cur.fetchall())

                    await cur.execute(_COHORT_CTE + _PRODUCT_BREAKDOWN_SQL, params)
                    product_rows = list(await cur.fetchall())

                    await cur.execute(_COHORT_CTE + _CITY_BREAKDOWN_SQL, params)
                    city_rows = list(await cur.fetchall())

                    await cur.execute(_STAGES_SQL, {"tenant_id": tenant_id})
                    stage_rows = list(await cur.fetchall())

                    await cur.execute(_USER_OPTIONS_SQL, {"tenant_id": tenant_id})
                    user_option_rows = list(await cur.fetchall())

                    await cur.execute(_CATEGORY_OPTIONS_SQL, {"tenant_id": tenant_id})
                    category_option_rows = list(await cur.fetchall())

            leads_current = _count(metrics, "leads")
            leads_previous = _count(metrics, "previous_leads")
            active_current = _count(metrics, "active")
            sales_current = _count(metrics, "sale")
            sales_previous = _count(metrics, "previous_sale")
            lost_current = _count(metrics, "lost")
            lost_previous = _count(metrics, "previous_lost")

            kpis = [
                {
                    "id": "total-leads",
                    "label": "Total Leads",
                    "value": leads_current,
                    "previous_value": leads_previous,
                    "delta": _delta(leads_current, leads_previous),
                    "hint": "Captured in the selected period",
                },
                {
                    "id": "active",
                    "label": "Active Leads",
                    "value": active_current,
                    "previous_value": None,
                    "delta": None,
                    "hint": "Still open today",
                },
                {
                    "id": "sale",
                    "label": "Sales",
                    "value": sales_current,
                    "previous_value": sales_previous,
                    "delta": _delta(sales_current, sales_previous),
                    "hint": "Sale stage reached inside the selected period",
                },
                {
                    "id": "lost",
                    "label": "Lost Leads",
                    "value": lost_current,
                    "previous_value": lost_previous,
                    "delta": _delta(lost_current, lost_previous),
                    "hint": "Closed without reaching the Sale stage",
                },
            ]

            health = {
                "won_value": float(won_row.get("won_value") or 0.0),
                "currency": str(won_row.get("currency") or "PKR").strip() or "PKR",
                "overdue_follow_ups": _count(metrics, "overdue_follow_ups"),
            }

            trend = [
                {
                    "period_start": row["period_start"],
                    "leads": _count(row, "leads"),
                    "sales": _count(row, "sales"),
                    "lost": _count(row, "lost"),
                }
                for row in trend_rows
            ]

            return {
                "start_at": window_start,
                "end_at": window_end,
                "kpis": kpis,
                "health": health,
                "trend": trend,
                "stages": _stage_rows(stage_rows, stage_count_rows),
                "aging": _age_buckets(ageing_rows),
                "users": _breakdown_rows(owner_rows),
                "sources": _breakdown_rows(source_rows),
                "products": _breakdown_rows(product_rows),
                "cities": _breakdown_rows(city_rows),
                "user_options": [
                    {"value": str(row["value"]), "label": str(row["label"])}
                    for row in user_option_rows
                ],
                "category_options": [
                    {"value": str(row["value"]), "label": str(row["label"])}
                    for row in category_option_rows
                ],
            }

        result = await with_connection_retry(_query)
        logger.info(
            "Lead analytics computed: tenant_id=%s leads=%d trend_points=%d",
            tenant_id,
            result["kpis"][0]["value"],
            len(result["trend"]),
        )
        return result


_analytics_service: Optional[AnalyticsService] = None


def get_analytics_service() -> AnalyticsService:
    """Return the process-wide analytics service."""
    global _analytics_service
    if _analytics_service is None:
        _analytics_service = AnalyticsService()
    return _analytics_service
