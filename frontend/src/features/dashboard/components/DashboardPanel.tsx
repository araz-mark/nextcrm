import {
  CloseCircleOutlined,
  ReloadOutlined,
  TeamOutlined,
  TrophyOutlined,
  UserAddOutlined,
} from '@ant-design/icons'
import { Alert, Button, Card, Col, Row, Typography } from 'antd'
import dayjs from 'dayjs'
import { useMemo } from 'react'
import type { ReactNode } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { StatCard } from '@/components/ui/StatCard'
import { PipelineFunnel } from '@/features/dashboard/components/PipelineFunnel'
import { TrendLineChart } from '@/features/dashboard/components/TrendLineChart'
import { useDashboardSummary } from '@/features/dashboard/hooks'
import type { ResolvedRange } from '@/features/dashboard/range'
import type { DashboardKpi, DashboardQuery, TrendGranularity } from '@/features/dashboard/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatNumber } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'
import { typography } from '@/theme/tokens'

interface DashboardPanelProps {
  /** Resolved local-day range from the page-level date filter. */
  range: ResolvedRange
}

const KPI_ICONS: Record<string, ReactNode> = {
  leads: <UserAddOutlined />,
  active: <TeamOutlined />,
  sales: <TrophyOutlined />,
  lost: <CloseCircleOutlined />,
}

/** Keeps the four-column card grid in place while the first load is pending. */
const KPI_PLACEHOLDERS: DashboardKpi[] = ['leads', 'active', 'sales', 'lost'].map((id) => ({
  id,
  label: '',
  value: 0,
  previousValue: null,
  delta: null,
  hint: '',
}))

const GRANULARITY_LABELS: Record<TrendGranularity, string> = {
  hour: 'Hourly buckets',
  day: 'Daily buckets',
  week: 'Weekly buckets',
  month: 'Monthly buckets',
}

/**
 * Dashboard body shared by every role: KPI stat cards, the leads vs sales &
 * lost trend chart and the open-lead pipeline funnel. Metrics are tenant-wide
 * and readable by any authenticated member; the superadmin (no tenant) gets a
 * scoped explanatory state instead of a failing request.
 */
export function DashboardPanel({ range }: DashboardPanelProps) {
  const user = useAuthStore((state) => state.user)
  const isSuperadmin = user?.role === 'superadmin'

  const query = useMemo<DashboardQuery>(
    () => ({
      from: range.from.toISOString(),
      to: range.to.toISOString(),
      tzOffset: dayjs().utcOffset(),
    }),
    [range],
  )

  const dashboardQuery = useDashboardSummary(query, { enabled: !isSuperadmin })
  const data = dashboardQuery.data
  const error = dashboardQuery.error

  if (isSuperadmin) {
    return (
      <Card variant="outlined">
        <EmptyState
          title="Dashboard is tenant-scoped"
          description="Lead metrics belong to a tenant workspace. Use a tenant admin or user account to view this dashboard."
        />
      </Card>
    )
  }

  if (dashboardQuery.isError && !data) {
    return (
      <Card variant="outlined">
        <Alert
          type="error"
          showIcon
          message="Could not load dashboard metrics"
          description={getErrorMessage(error)}
          action={
            <Button
              size="small"
              icon={<ReloadOutlined />}
              onClick={() => void dashboardQuery.refetch()}
            >
              Retry
            </Button>
          }
        />
      </Card>
    )
  }

  const loading = dashboardQuery.isLoading && !data
  const kpis = data && data.kpis.length > 0 ? data.kpis : KPI_PLACEHOLDERS
  const funnel = data?.funnel ?? []
  const totalOpen = funnel.reduce((sum, row) => sum + row.count, 0)

  return (
    <>
      {dashboardQuery.isError ? (
        <Alert
          type="warning"
          showIcon
          message="Showing the last loaded metrics"
          description={getErrorMessage(error)}
          style={{ marginBottom: 16 }}
          action={
            <Button
              size="small"
              icon={<ReloadOutlined />}
              onClick={() => void dashboardQuery.refetch()}
            >
              Retry
            </Button>
          }
        />
      ) : null}

      <Row gutter={[16, 16]}>
        {kpis.map((kpi) => (
          <Col key={kpi.id} xs={24} sm={12} xl={6}>
            <StatCard
              label={kpi.label}
              value={formatNumber(kpi.value)}
              delta={kpi.delta ?? undefined}
              deltaLabel="vs previous period"
              icon={KPI_ICONS[kpi.id]}
              hint={kpi.hint}
              loading={loading}
            />
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} xl={16}>
          <Card
            variant="outlined"
            title="Leads vs Sales & Lost"
            extra={
              data ? (
                <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
                  {GRANULARITY_LABELS[data.granularity]}
                </Typography.Text>
              ) : null
            }
            style={{ height: '100%' }}
          >
            <TrendLineChart
              points={data?.trend ?? []}
              granularity={data?.granularity ?? 'day'}
              loading={loading}
            />
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <Card
            variant="outlined"
            title="Pipeline Funnel"
            extra={
              data ? (
                <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
                  {`${formatNumber(totalOpen)} open leads`}
                </Typography.Text>
              ) : null
            }
            style={{ height: '100%' }}
          >
            <PipelineFunnel rows={funnel} loading={loading} />
          </Card>
        </Col>
      </Row>
    </>
  )
}
