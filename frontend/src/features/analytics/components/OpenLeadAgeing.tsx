import { Card, Flex, Skeleton, Typography, theme } from 'antd'
import { EmptyState } from '@/components/ui/EmptyState'
import { RatioBar } from '@/features/analytics/components/RatioBar'
import type { AgingBucketId, AnalyticsAgeBucket } from '@/features/analytics/types'
import { formatNumber, formatPercent } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

interface OpenLeadAgeingProps {
  rows: AnalyticsAgeBucket[]
  loading?: boolean
}

const BUCKET_LABELS: Record<AgingBucketId, string> = {
  '0-7d': '0 – 7 days',
  '8-14d': '8 – 14 days',
  '15-30d': '15 – 30 days',
  '31d+': 'Over 30 days',
}

const OVER_30_BUCKET: AgingBucketId = '31d+'

/** How long the cohort's open leads have been waiting, bucketed by age. */
export function OpenLeadAgeing({ rows, loading = false }: OpenLeadAgeingProps) {
  const { token } = theme.useToken()
  const total = rows.reduce((sum, row) => sum + row.count, 0)
  const over30 = rows.find((row) => row.id === OVER_30_BUCKET)?.count ?? 0

  return (
    <Card
      variant="outlined"
      title="Open lead ageing"
      extra={
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {`${formatNumber(total)} open`}
        </Typography.Text>
      }
      style={{ height: '100%' }}
    >
      {loading ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : total === 0 ? (
        <EmptyState
          title="No open leads"
          description="Nothing is waiting for a follow-up in this period."
        />
      ) : (
        <Flex vertical gap={14}>
          {rows.map((row) => {
            const percent = total > 0 ? (row.count / total) * 100 : 0
            return (
              <div key={row.id}>
                <Flex justify="space-between" align="baseline" gap={8} style={{ marginBottom: 6 }}>
                  <Typography.Text>{BUCKET_LABELS[row.id]}</Typography.Text>
                  <Typography.Text
                    type="secondary"
                    style={{ fontSize: typography.size.small, whiteSpace: 'nowrap' }}
                  >
                    {`${formatNumber(row.count)} · ${formatPercent(percent)}`}
                  </Typography.Text>
                </Flex>
                <RatioBar
                  percent={percent}
                  color={row.id === OVER_30_BUCKET ? token.colorWarning : token.colorPrimary}
                />
              </div>
            )
          })}
          <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
            {over30 > 0
              ? `${formatNumber(over30)} of these open leads have been waiting for over 30 days — worth a follow-up pass.`
              : 'No open lead has been waiting longer than 30 days.'}
          </Typography.Text>
        </Flex>
      )}
    </Card>
  )
}
