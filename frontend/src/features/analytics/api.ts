import type {
  AgingBucketId,
  AnalyticsAgeBucket,
  AnalyticsBreakdownRow,
  AnalyticsFilterOption,
  AnalyticsHealth,
  AnalyticsKpi,
  AnalyticsQuery,
  AnalyticsReport,
  AnalyticsStageRow,
  AnalyticsTrendPoint,
} from '@/features/analytics/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for the lead analytics report (`GET /api/v1/analytics/leads`).
 * Admin-only read: the backend answers 403 for every other role.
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

interface WireHealth {
  wonValue?: unknown
  currency?: string
  overdueFollowUps?: unknown
}

interface WireTrendPoint {
  periodStart?: string
  leads?: unknown
  sales?: unknown
  lost?: unknown
}

interface WireStageRow {
  key?: string
  name?: string
  count?: unknown
  percent?: unknown
}

interface WireAgeBucket {
  id?: string
  count?: unknown
}

interface WireBreakdownRow {
  key?: string
  label?: string
  sublabel?: string | null
  leads?: unknown
  active?: unknown
  closed?: unknown
  sale?: unknown
}

interface WireFilterOption {
  value?: string
  label?: string
}

interface WireReport {
  startAt?: string
  endAt?: string
  kpis?: WireKpi[]
  health?: WireHealth
  trend?: WireTrendPoint[]
  stages?: WireStageRow[]
  aging?: WireAgeBucket[]
  users?: WireBreakdownRow[]
  sources?: WireBreakdownRow[]
  products?: WireBreakdownRow[]
  cities?: WireBreakdownRow[]
  userOptions?: WireFilterOption[]
  categoryOptions?: WireFilterOption[]
}

// ---------------------------------------------------------------------------
// Normalizers
// ---------------------------------------------------------------------------

const AGING_BUCKETS: AgingBucketId[] = ['0-7d', '8-14d', '15-30d', '31d+']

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

function toKpi(wire: WireKpi): AnalyticsKpi {
  return {
    id: wire.id ?? '',
    label: wire.label ?? '',
    value: toNumber(wire.value),
    previousValue: toNullableNumber(wire.previousValue),
    delta: toNullableNumber(wire.delta),
    hint: wire.hint ?? '',
  }
}

function toHealth(wire: WireHealth | undefined): AnalyticsHealth {
  return {
    wonValue: toNumber(wire?.wonValue),
    currency: wire?.currency?.trim() || 'PKR',
    overdueFollowUps: toNumber(wire?.overdueFollowUps),
  }
}

function toTrendPoint(wire: WireTrendPoint): AnalyticsTrendPoint {
  return {
    periodStart: wire.periodStart ?? '',
    leads: toNumber(wire.leads),
    sales: toNumber(wire.sales),
    lost: toNumber(wire.lost),
  }
}

function toStageRow(wire: WireStageRow): AnalyticsStageRow {
  return {
    key: wire.key ?? '',
    name: wire.name ?? '',
    count: toNumber(wire.count),
    percent: toNumber(wire.percent),
  }
}

function toAgeBucket(wire: WireAgeBucket): AnalyticsAgeBucket | null {
  const id = AGING_BUCKETS.find((bucket) => bucket === wire.id)
  return id ? { id, count: toNumber(wire.count) } : null
}

function toBreakdownRow(wire: WireBreakdownRow): AnalyticsBreakdownRow {
  return {
    key: wire.key ?? '',
    label: wire.label ?? '',
    sublabel: wire.sublabel?.trim() || null,
    leads: toNumber(wire.leads),
    active: toNumber(wire.active),
    closed: toNumber(wire.closed),
    sale: toNumber(wire.sale),
  }
}

function toFilterOption(wire: WireFilterOption): AnalyticsFilterOption {
  return {
    value: wire.value ?? '',
    label: wire.label ?? '',
  }
}

function toRows(rows: WireBreakdownRow[] | undefined): AnalyticsBreakdownRow[] {
  return (rows ?? []).map(toBreakdownRow)
}

// ---------------------------------------------------------------------------
// Analytics
// ---------------------------------------------------------------------------

/** KPIs, health facts, monthly flow and every breakdown table for one window. */
export async function getLeadAnalytics(query: AnalyticsQuery): Promise<AnalyticsReport> {
  const wire = await http.get<WireReport>(endpoints.analytics.leads, {
    params: {
      from: query.from,
      to: query.to,
      ...(query.userIds ? { userIds: query.userIds } : {}),
      ...(query.categoryIds ? { categoryIds: query.categoryIds } : {}),
    },
  })
  return {
    startAt: wire.startAt ?? '',
    endAt: wire.endAt ?? '',
    kpis: (wire.kpis ?? []).map(toKpi),
    health: toHealth(wire.health),
    trend: (wire.trend ?? []).map(toTrendPoint),
    stages: (wire.stages ?? []).map(toStageRow),
    aging: (wire.aging ?? [])
      .map(toAgeBucket)
      .filter((bucket): bucket is AnalyticsAgeBucket => bucket !== null),
    users: toRows(wire.users),
    sources: toRows(wire.sources),
    products: toRows(wire.products),
    cities: toRows(wire.cities),
    userOptions: (wire.userOptions ?? []).map(toFilterOption),
    categoryOptions: (wire.categoryOptions ?? []).map(toFilterOption),
  }
}
