/** Analytics domain models. Responses arrive snake_case from the backend and are
 *  normalised in `api.ts`. */

export interface AnalyticsKpi {
  /** Stable id: `total-leads` | `active` | `sale` | `lost`. */
  id: string
  label: string
  value: number
  previousValue: number | null
  /** Percent change against the previous window; null when there is no baseline. */
  delta: number | null
  hint: string
}

export interface AnalyticsHealth {
  /** Catalogue value of the products on the won leads. */
  wonValue: number
  currency: string
  overdueFollowUps: number
}

export interface AnalyticsTrendPoint {
  periodStart: string
  leads: number
  sales: number
  lost: number
}

export interface AnalyticsStageRow {
  key: string
  name: string
  count: number
  /** Share of all open cohort leads, 0..100. */
  percent: number
}

export type AgingBucketId = '0-7d' | '8-14d' | '15-30d' | '31d+'

export interface AnalyticsAgeBucket {
  id: AgingBucketId
  count: number
}

export interface AnalyticsBreakdownRow {
  key: string
  label: string
  sublabel: string | null
  leads: number
  active: number
  closed: number
  /** Of the row's leads, those won inside the window. */
  sale: number
}

export interface AnalyticsFilterOption {
  value: string
  label: string
}

export interface AnalyticsReport {
  startAt: string
  endAt: string
  kpis: AnalyticsKpi[]
  health: AnalyticsHealth
  trend: AnalyticsTrendPoint[]
  stages: AnalyticsStageRow[]
  aging: AnalyticsAgeBucket[]
  users: AnalyticsBreakdownRow[]
  sources: AnalyticsBreakdownRow[]
  products: AnalyticsBreakdownRow[]
  cities: AnalyticsBreakdownRow[]
  userOptions: AnalyticsFilterOption[]
  categoryOptions: AnalyticsFilterOption[]
}

/** Query for `GET /analytics/leads`; the http layer snake-cases the keys. */
export interface AnalyticsQuery {
  /** ISO 8601 window start. */
  from: string
  /** ISO 8601 window end. */
  to: string
  /** Comma-separated user ids; omit for every team member. */
  userIds?: string
  /** Comma-separated catalogue category ids; omit for every product type. */
  categoryIds?: string
}
