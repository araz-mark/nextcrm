/** Dashboard domain models. Responses arrive snake_case from the backend and are
 *  normalised in `api.ts`. */

export type TrendGranularity = 'hour' | 'day' | 'week' | 'month'

export type DashboardRangePreset =
  | 'today'
  | 'yesterday'
  | 'this-week'
  | 'this-month'
  | 'last-3-months'
  | 'custom'

export interface DashboardKpi {
  /** Stable id: `leads` | `active` | `sales` | `lost`. */
  id: string
  label: string
  value: number
  previousValue: number | null
  /** Percent change against the previous window; null when there is no baseline. */
  delta: number | null
  hint: string
}

export interface DashboardTrendPoint {
  periodStart: string
  leads: number
  sales: number
  lost: number
}

export interface DashboardFunnelRow {
  key: string
  name: string
  count: number
  /** Share of all open leads, 0..100. */
  percent: number
}

export interface DashboardSummary {
  startAt: string
  endAt: string
  granularity: TrendGranularity
  kpis: DashboardKpi[]
  trend: DashboardTrendPoint[]
  funnel: DashboardFunnelRow[]
}

/** Query for `GET /leads/dashboard`; the http layer snake-cases the keys. */
export interface DashboardQuery {
  /** ISO 8601 window start. */
  from: string
  /** ISO 8601 window end. */
  to: string
  /** Viewer UTC offset in minutes, used to align trend buckets to local days. */
  tzOffset: number
}
