import { Card, Flex, Table, Typography, theme } from 'antd'
import type { TableColumnsType } from 'antd'
import { EmptyState } from '@/components/ui/EmptyState'
import { RatioBar } from '@/features/analytics/components/RatioBar'
import type { AnalyticsBreakdownRow } from '@/features/analytics/types'
import { formatNumber, formatPercent } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

interface BreakdownTableProps {
  title: string
  description: string
  /** Header of the dimension column, e.g. "Team member" or "Product". */
  firstColumnTitle: string
  rows: AnalyticsBreakdownRow[]
  loading?: boolean
}

type SortableRow = AnalyticsBreakdownRow & {
  convRatio: number
  closedRatio: number
}

function percentOf(numerator: number, denominator: number): number {
  return denominator > 0 ? (numerator / denominator) * 100 : 0
}

/** Numeric column that sorts on the raw count. */
function countColumn(title: string, field: 'leads' | 'active' | 'closed' | 'sale') {
  return {
    title,
    dataIndex: field,
    key: field,
    align: 'right' as const,
    width: 84,
    sorter: (a: SortableRow, b: SortableRow) => a[field] - b[field],
    render: (value: number) => formatNumber(value),
  }
}

/**
 * Sortable performance table shared by the team, source and product panels:
 * leads, active, closed, sales and the two ratio columns drawn as thin bars
 * (green when the ratio reaches 100%).
 */
export function BreakdownTable({
  title,
  description,
  firstColumnTitle,
  rows,
  loading = false,
}: BreakdownTableProps) {
  const { token } = theme.useToken()

  const data: SortableRow[] = rows.map((row) => ({
    ...row,
    convRatio: percentOf(row.sale, row.leads),
    closedRatio: percentOf(row.closed, row.leads),
  }))

  const totalLeads = rows.reduce((sum, row) => sum + row.leads, 0)
  const totalSales = rows.reduce((sum, row) => sum + row.sale, 0)

  const ratioColumn = (
    columnTitle: string,
    field: 'convRatio' | 'closedRatio',
  ): TableColumnsType<SortableRow>[number] => ({
    title: columnTitle,
    dataIndex: field,
    key: field,
    align: 'right',
    width: 140,
    sorter: (a, b) => a[field] - b[field],
    render: (value: number) => (
      <Flex align="center" gap={8} justify="flex-end">
        <div style={{ width: 64 }}>
          <RatioBar
            percent={value}
            height={5}
            color={value >= 100 ? token.colorSuccess : token.colorPrimary}
          />
        </div>
        <span style={{ whiteSpace: 'nowrap' }}>{formatPercent(value)}</span>
      </Flex>
    ),
  })

  const columns: TableColumnsType<SortableRow> = [
    {
      title: firstColumnTitle,
      dataIndex: 'label',
      key: 'label',
      sorter: (a, b) => a.label.localeCompare(b.label),
      render: (_value, row) => (
        <Flex vertical gap={0}>
          <Typography.Text strong>{row.label}</Typography.Text>
          {row.sublabel ? (
            <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
              {row.sublabel}
            </Typography.Text>
          ) : null}
        </Flex>
      ),
    },
    countColumn('Leads', 'leads'),
    countColumn('Active', 'active'),
    countColumn('Closed', 'closed'),
    countColumn('Sale', 'sale'),
    ratioColumn('Conv ratio', 'convRatio'),
    ratioColumn('Closed ratio', 'closedRatio'),
  ]

  return (
    <Card
      variant="outlined"
      title={
        <Flex vertical gap={2}>
          <span>{title}</span>
          <Typography.Text
            type="secondary"
            style={{ fontSize: typography.size.caption, fontWeight: 400 }}
          >
            {description}
          </Typography.Text>
        </Flex>
      }
      extra={
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {`${formatNumber(totalLeads)} leads · ${formatNumber(totalSales)} sales`}
        </Typography.Text>
      }
      style={{ height: '100%' }}
    >
      <Table<SortableRow>
        columns={columns}
        dataSource={data}
        rowKey="key"
        loading={loading}
        size="small"
        pagination={false}
        scroll={{ x: 'max-content' }}
        locale={{
          emptyText: (
            <EmptyState
              title="No leads in this slice"
              description="Try a wider period or clear the filters."
            />
          ),
        }}
      />
    </Card>
  )
}
