import { ReloadOutlined } from '@ant-design/icons'
import { Alert, Button, Card, Col, Row } from 'antd'
import type { Dayjs } from 'dayjs'
import { useMemo } from 'react'
import { AnalyticsSummary } from '@/features/analytics/components/AnalyticsSummary'
import { AnalyticsToolbar } from '@/features/analytics/components/AnalyticsToolbar'
import { BreakdownTable } from '@/features/analytics/components/BreakdownTable'
import { MonthlyFlowCard } from '@/features/analytics/components/MonthlyFlowCard'
import { OpenLeadAgeing } from '@/features/analytics/components/OpenLeadAgeing'
import { OpenLeadsByStage } from '@/features/analytics/components/OpenLeadsByStage'
import { TopCities } from '@/features/analytics/components/TopCities'
import { buildAnalyticsCsv, downloadCsv } from '@/features/analytics/csv'
import { useLeadAnalytics } from '@/features/analytics/hooks'
import { resolveAnalyticsRange } from '@/features/analytics/range'
import type { AnalyticsQuery } from '@/features/analytics/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDate } from '@/lib/utils/format'

interface AnalyticsPanelProps {
  /** Selected whole-day period. */
  range: [Dayjs, Dayjs]
  onRangeChange: (range: [Dayjs, Dayjs]) => void
  userIds: string[]
  onUserIdsChange: (ids: string[]) => void
  categoryIds: string[]
  onCategoryIdsChange: (ids: string[]) => void
  onClearFilters: () => void
}

/**
 * Admin analytics body: filter bar, KPI cards and health strip, the month-wise
 * Leads Created / Won / Lost line chart, then the stage, ageing and city
 * panels followed by the team, source and product tables.
 */
export function AnalyticsPanel({
  range,
  onRangeChange,
  userIds,
  onUserIdsChange,
  categoryIds,
  onCategoryIdsChange,
  onClearFilters,
}: AnalyticsPanelProps) {
  const query = useMemo<AnalyticsQuery>(() => {
    const resolved = resolveAnalyticsRange(range)
    return {
      from: resolved[0].toISOString(),
      to: resolved[1].toISOString(),
      ...(userIds.length > 0 ? { userIds: userIds.join(',') } : {}),
      ...(categoryIds.length > 0 ? { categoryIds: categoryIds.join(',') } : {}),
    }
  }, [range, userIds, categoryIds])

  const reportQuery = useLeadAnalytics(query)
  const data = reportQuery.data
  const error = reportQuery.error
  const loading = reportQuery.isLoading && !data

  const handleExport = () => {
    if (!data) {
      return
    }
    const filename = `lead-analytics-${formatDate(data.startAt, 'YYYY-MM-DD')}-to-${formatDate(data.endAt, 'YYYY-MM-DD')}.csv`
    downloadCsv(filename, buildAnalyticsCsv(data))
  }

  const retryButton = (
    <Button
      size="small"
      icon={<ReloadOutlined />}
      onClick={() => void reportQuery.refetch()}
    >
      Retry
    </Button>
  )

  return (
    <>
      <AnalyticsToolbar
        range={range}
        onRangeChange={onRangeChange}
        userOptions={data?.userOptions ?? []}
        categoryOptions={data?.categoryOptions ?? []}
        userIds={userIds}
        categoryIds={categoryIds}
        onUserIdsChange={onUserIdsChange}
        onCategoryIdsChange={onCategoryIdsChange}
        onClearFilters={onClearFilters}
        onExport={handleExport}
        exportDisabled={!data}
        optionsLoading={loading}
      />

      {reportQuery.isError && !data ? (
        <Card variant="outlined">
          <Alert
            type="error"
            showIcon
            message="Could not load the analytics report"
            description={getErrorMessage(error)}
            action={retryButton}
          />
        </Card>
      ) : (
        <>
          {reportQuery.isError ? (
            <Alert
              type="warning"
              showIcon
              message="Showing the last loaded report"
              description={getErrorMessage(error)}
              style={{ marginBottom: 16 }}
              action={retryButton}
            />
          ) : null}

          <AnalyticsSummary kpis={data?.kpis ?? []} health={data?.health ?? null} loading={loading} />

          <MonthlyFlowCard points={data?.trend ?? []} loading={loading} />

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} xl={8}>
              <OpenLeadsByStage rows={data?.stages ?? []} loading={loading} />
            </Col>
            <Col xs={24} xl={8}>
              <OpenLeadAgeing rows={data?.aging ?? []} loading={loading} />
            </Col>
            <Col xs={24} xl={8}>
              <TopCities rows={data?.cities ?? []} loading={loading} />
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} xl={12}>
              <BreakdownTable
                title="Team performance"
                description="Who captured the leads, and how many of them converted."
                firstColumnTitle="Team member"
                rows={data?.users ?? []}
                loading={loading}
              />
            </Col>
            <Col xs={24} xl={12}>
              <BreakdownTable
                title="Source performance"
                description="Where the leads came from, and how many of them converted."
                firstColumnTitle="Lead source"
                rows={data?.sources ?? []}
                loading={loading}
              />
            </Col>
          </Row>

          <div style={{ marginTop: 16 }}>
            <BreakdownTable
              title="Product performance"
              description="What the leads asked for, and how many of them converted."
              firstColumnTitle="Product"
              rows={data?.products ?? []}
              loading={loading}
            />
          </div>
        </>
      )}
    </>
  )
}
