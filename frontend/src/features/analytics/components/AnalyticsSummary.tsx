import {
  CloseCircleOutlined,
  TeamOutlined,
  TrophyOutlined,
  UserAddOutlined,
} from '@ant-design/icons'
import { Card, Col, Flex, Row, Skeleton, Typography, theme } from 'antd'
import type { ReactNode } from 'react'
import { StatCard } from '@/components/ui/StatCard'
import type { AnalyticsHealth, AnalyticsKpi } from '@/features/analytics/types'
import { formatCurrency, formatNumber, formatPercent } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

interface AnalyticsSummaryProps {
  kpis: AnalyticsKpi[]
  health: AnalyticsHealth | null
  loading?: boolean
}

const KPI_ICONS: Record<string, ReactNode> = {
  'total-leads': <UserAddOutlined />,
  active: <TeamOutlined />,
  sale: <TrophyOutlined />,
  lost: <CloseCircleOutlined />,
}

/** Keeps the four-column card grid in place while the first load is pending. */
const KPI_PLACEHOLDERS: AnalyticsKpi[] = [
  { id: 'total-leads', label: 'Total Leads', hint: '' },
  { id: 'active', label: 'Active Leads', hint: '' },
  { id: 'sale', label: 'Sales', hint: '' },
  { id: 'lost', label: 'Lost Leads', hint: '' },
].map((item) => ({ ...item, value: 0, previousValue: null, delta: null }))

interface HealthMetric {
  label: string
  value: string
  hint: string
  /** Draws the value in the warning colour (e.g. overdue follow-ups). */
  alert?: boolean
}

/**
 * Headline cards plus the health strip. Everything is derived from the same
 * report payload so the ratios always match the cards above them:
 * conversion = sales / leads, closed = (leads - active) / leads, average deal
 * = catalogue value of the won leads / sales.
 */
export function AnalyticsSummary({ kpis, health, loading = false }: AnalyticsSummaryProps) {
  const { token } = theme.useToken()

  const cards = kpis.length > 0 ? kpis : KPI_PLACEHOLDERS
  const kpiValue = (id: string) => kpis.find((kpi) => kpi.id === id)?.value ?? 0

  const total = kpiValue('total-leads')
  const active = kpiValue('active')
  const sales = kpiValue('sale')
  const closed = Math.max(total - active, 0)

  const wonValue = health?.wonValue ?? 0
  const currency = health?.currency ?? 'PKR'
  const overdue = health?.overdueFollowUps ?? 0

  const metrics: HealthMetric[] = [
    {
      label: 'Conversion rate',
      value: formatPercent(total > 0 ? (sales / total) * 100 : 0),
      hint: 'Sales ÷ leads captured',
    },
    {
      label: 'Closed rate',
      value: formatPercent(total > 0 ? (closed / total) * 100 : 0),
      hint: 'Leads no longer open ÷ leads captured',
    },
    {
      label: 'Won value',
      value: formatCurrency(wonValue, currency),
      hint: 'Catalogue value of the leads sold',
    },
    {
      label: 'Average deal',
      value: formatCurrency(sales > 0 ? wonValue / sales : 0, currency),
      hint: 'Won value ÷ sales',
    },
    {
      label: 'Overdue follow-ups',
      value: formatNumber(overdue),
      hint: 'Open leads past their follow-up date',
      alert: overdue > 0,
    },
  ]

  return (
    <>
      <Row gutter={[16, 16]}>
        {cards.map((kpi) => (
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

      <Card variant="outlined" style={{ marginTop: 16 }}>
        {loading ? (
          <Skeleton active paragraph={{ rows: 2 }} title={false} />
        ) : (
          <Flex wrap gap="16px 32px" align="flex-start" justify="space-between">
            {metrics.map((metric) => (
              <Flex
                key={metric.label}
                vertical
                gap={2}
                style={{ minWidth: 150, flex: '1 1 150px' }}
              >
                <Typography.Text type="secondary" style={{ fontSize: typography.size.small }}>
                  {metric.label}
                </Typography.Text>
                <Typography.Text
                  strong
                  style={{
                    fontSize: typography.size.sectionTitle,
                    color: metric.alert ? token.colorWarning : undefined,
                  }}
                >
                  {metric.value}
                </Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
                  {metric.hint}
                </Typography.Text>
              </Flex>
            ))}
          </Flex>
        )}
      </Card>
    </>
  )
}
