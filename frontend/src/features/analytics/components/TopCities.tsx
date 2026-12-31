import { Card, Flex, Skeleton, Typography } from 'antd'
import { EmptyState } from '@/components/ui/EmptyState'
import { RatioBar } from '@/features/analytics/components/RatioBar'
import type { AnalyticsBreakdownRow } from '@/features/analytics/types'
import { formatNumber, formatPercent } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

interface TopCitiesProps {
  rows: AnalyticsBreakdownRow[]
  loading?: boolean
}

/** The card is a "top" list; the full city table is exported in the CSV. */
const MAX_CITIES = 6

/** Leading cities by captured leads, with sales and conversion sublines. */
export function TopCities({ rows, loading = false }: TopCitiesProps) {
  const visible = rows.slice(0, MAX_CITIES)
  const total = rows.reduce((sum, row) => sum + row.leads, 0)

  return (
    <Card
      variant="outlined"
      title="Top cities"
      extra={
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          By leads
        </Typography.Text>
      }
      style={{ height: '100%' }}
    >
      {loading ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : visible.length === 0 ? (
        <EmptyState
          title="No city data"
          description="Captured leads appear here grouped by city."
        />
      ) : (
        <Flex vertical gap={14}>
          {visible.map((row) => {
            const share = total > 0 ? (row.leads / total) * 100 : 0
            const conversion = row.leads > 0 ? (row.sale / row.leads) * 100 : 0
            return (
              <div key={row.key}>
                <Flex justify="space-between" align="baseline" gap={8}>
                  <Typography.Text ellipsis>{row.label}</Typography.Text>
                  <Typography.Text
                    type="secondary"
                    style={{ fontSize: typography.size.small, whiteSpace: 'nowrap' }}
                  >
                    {`${formatNumber(row.leads)} · ${formatPercent(share)}`}
                  </Typography.Text>
                </Flex>
                <Typography.Text
                  type="secondary"
                  style={{ display: 'block', fontSize: typography.size.caption, marginBottom: 6 }}
                >
                  {`${formatNumber(row.sale)} sales · ${formatPercent(conversion)} conversion`}
                </Typography.Text>
                <RatioBar percent={share} />
              </div>
            )
          })}
        </Flex>
      )}
    </Card>
  )
}
