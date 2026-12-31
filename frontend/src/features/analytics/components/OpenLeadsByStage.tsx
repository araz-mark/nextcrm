import { Card, Flex, Skeleton, Typography } from 'antd'
import { EmptyState } from '@/components/ui/EmptyState'
import { RatioBar } from '@/features/analytics/components/RatioBar'
import type { AnalyticsStageRow } from '@/features/analytics/types'
import { formatNumber, formatPercent } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

interface OpenLeadsByStageProps {
  rows: AnalyticsStageRow[]
  loading?: boolean
}

/** Open cohort leads per pipeline stage, in pipeline order. */
export function OpenLeadsByStage({ rows, loading = false }: OpenLeadsByStageProps) {
  const visible = rows.filter((row) => row.count > 0)
  const total = rows.reduce((sum, row) => sum + row.count, 0)

  return (
    <Card
      variant="outlined"
      title="Open leads by stage"
      extra={
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {`${formatNumber(total)} open`}
        </Typography.Text>
      }
      style={{ height: '100%' }}
    >
      {loading ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : visible.length === 0 ? (
        <EmptyState
          title="No open leads"
          description="Open leads captured in this period appear here by stage."
        />
      ) : (
        <Flex vertical gap={14}>
          {visible.map((row) => (
            <div key={row.key}>
              <Flex justify="space-between" align="baseline" gap={8} style={{ marginBottom: 6 }}>
                <Typography.Text ellipsis>{row.name}</Typography.Text>
                <Typography.Text
                  type="secondary"
                  style={{ fontSize: typography.size.small, whiteSpace: 'nowrap' }}
                >
                  {`${formatNumber(row.count)} · ${formatPercent(row.percent)}`}
                </Typography.Text>
              </Flex>
              <RatioBar percent={row.percent} />
            </div>
          ))}
        </Flex>
      )}
    </Card>
  )
}
