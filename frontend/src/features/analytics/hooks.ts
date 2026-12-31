import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { getLeadAnalytics } from '@/features/analytics/api'
import type { AnalyticsQuery } from '@/features/analytics/types'

export const analyticsKeys = {
  all: ['analytics'] as const,
  report: (query: AnalyticsQuery) => [...analyticsKeys.all, 'report', query] as const,
}

/** Admin-only lead analytics report for a resolved window and filters. */
export function useLeadAnalytics(
  query: AnalyticsQuery,
  options: { enabled?: boolean } = {},
) {
  return useQuery({
    queryKey: analyticsKeys.report(query),
    queryFn: () => getLeadAnalytics(query),
    placeholderData: keepPreviousData,
    enabled: options.enabled ?? true,
  })
}
