import { Card, Typography } from 'antd'
import type { AnalyticsTrendPoint } from '@/features/analytics/types'
import { TrendLineChart } from '@/features/dashboard/components/TrendLineChart'
import { typography } from '@/theme/tokens'

interface MonthlyFlowCardProps {
  points: AnalyticsTrendPoint[]
  loading?: boolean
}

/** Analytics series names: Leads Created, Won and Lost. */
const SERIES_LABELS = {
  leads: 'Leads Created',
  sales: 'Won',
  lost: 'Lost',
} as const

/**
 * Month-wise flow of the cohort: leads captured, won and lost in each month of
 * the selected window. Sits between the summary cards and the lower panels.
 */
export function MonthlyFlowCard({ points, loading = false }: MonthlyFlowCardProps) {
  return (
    <Card
      variant="outlined"
      title="Monthly lead flow"
      extra={
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          Leads Created, Won &amp; Lost
        </Typography.Text>
      }
      style={{ marginTop: 16 }}
    >
      <TrendLineChart
        points={points}
        granularity="month"
        loading={loading}
        seriesLabels={SERIES_LABELS}
      />
    </Card>
  )
}
