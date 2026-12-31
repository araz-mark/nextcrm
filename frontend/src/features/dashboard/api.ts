import type {
  DashboardFunnelRow,
  DashboardKpi,
  DashboardQuery,
  DashboardSummary,
  DashboardTrendPoint,
  TrendGranularity,
} from '@/features/dashboard/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for the lead dashboard (`GET /api/v1/leads/dashboard`).
 * Read-only aggregation open to every authenticated tenant member.
 */

// ---------------------------------------------------------------------------
// Wire shapes (backend payloads after the camelCase transform)
// ---------------------------------------------------------------------------

interface WireKpi {
  id?: string
  label?: string
  value?: unknown
  previousValue?: unknown
  delta?: unknown
  hint?: string
}

interface WireTrendPoint {
  periodStart?: string
  leads?: unknown
  sales?: unknown
  lost?: unknown
}

interface WireFunnelRow {
  key?: string
  name?: string
  count?: unknown
  percent?: unknown
}

interface WireDashboard {
  startAt?: string
  endAt?: string
  granularity?: string
  kpis?: WireKpi[]
  trend?: WireTrendPoint[]
  funnel?: WireFunnelRow[]
}

// ---------------------------------------------------------------------------
// Normalizers
// ---------------------------------------------------------------------------

function toNumber(value: unknown, fallback = 0): number {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value
  }
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) {
      return parsed
    }
  }
  return fallback
}

function toNullableNumber(value: unknown): number | null {
  if (value === null || value === undefined) {
    return null
  }
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value
  }
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) {
      return parsed
    }
  }
  return null
}

function toGranularity(value: unknown): TrendGranularity {
  return value === 'hour' || value === 'day' || value === 'week' || value === 'month'
    ? value
    : 'day'
}

function toKpi(wire: WireKpi): DashboardKpi {
  return {
    id: wire.id ?? '',
    label: wire.label ?? '',
    value: toNumber(wire.value),
    previousValue: toNullableNumber(wire.previousValue),
    delta: toNullableNumber(wire.delta),
    hint: wire.hint ?? '',
  }
}

function toTrendPoint(wire: WireTrendPoint): DashboardTrendPoint {
  return {
    periodStart: wire.periodStart ?? '',
    leads: toNumber(wire.leads),
    sales: toNumber(wire.sales),
    lost: toNumber(wire.lost),
  }
}

function toFunnelRow(wire: WireFunnelRow): DashboardFunnelRow {
  return {
    key: wire.key ?? '',
    name: wire.name ?? '',
    count: toNumber(wire.count),
    percent: toNumber(wire.percent),
  }
}

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------

/** KPIs, zero-filled trend series and the open-lead funnel for one window. */
export async function getDashboardSummary(query: DashboardQuery): Promise<DashboardSummary> {
  const wire = await http.get<WireDashboard>(endpoints.leads.dashboard, {
    params: {
      from: query.from,
      to: query.to,
      tzOffset: query.tzOffset,
    },
  })
  return {
    startAt: wire.startAt ?? '',
    endAt: wire.endAt ?? '',
    granularity: toGranularity(wire.granularity),
    kpis: (wire.kpis ?? []).map(toKpi),
    trend: (wire.trend ?? []).map(toTrendPoint),
    funnel: (wire.funnel ?? []).map(toFunnelRow),
  }
}
