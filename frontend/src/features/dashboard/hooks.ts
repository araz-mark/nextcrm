import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { getDashboardSummary } from '@/features/dashboard/api'
import type { DashboardQuery } from '@/features/dashboard/types'

export const dashboardKeys = {
  all: ['dashboard'] as const,
  summary: (query: DashboardQuery) => [...dashboardKeys.all, 'summary', query] as const,
}

/** Dashboard KPIs, trend and funnel for a resolved date window. */
export function useDashboardSummary(
  query: DashboardQuery,
  options: { enabled?: boolean } = {},
) {
  return useQuery({
    queryKey: dashboardKeys.summary(query),
    queryFn: () => getDashboardSummary(query),
    placeholderData: keepPreviousData,
    enabled: options.enabled ?? true,
  })
}
