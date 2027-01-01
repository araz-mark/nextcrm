import {
  AccountBookOutlined,
  ArrowDownOutlined,
  ArrowUpOutlined,
  FileTextOutlined,
  ReloadOutlined,
  TeamOutlined,
  WalletOutlined,
} from '@ant-design/icons'
import { Alert, Button, Card, Col, Flex, Row, Select, Space, Tag, Tooltip, Typography } from 'antd'
import type { TableProps } from 'antd'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { StatCard } from '@/components/ui/StatCard'
import { formatAccountingMoney, FINANCIAL_KIND_LABELS } from '@/features/accounts/helpers'
import { useAccountingOverview } from '@/features/accounts/hooks'
import type {
  AccountingPayment,
  ChannelSummary,
  DailyCashflowPoint,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDate } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const WINDOW_OPTIONS = [
  { value: 30, label: 'Last 30 days' },
  { value: 60, label: 'Last 60 days' },
  { value: 90, label: 'Last 90 days' },
  { value: 180, label: 'Last 180 days' },
]

interface OverviewTabProps {
  onOpenTab: (key: string) => void
  days: number
  onDaysChange: (days: number) => void
}

/**
 * Accounting overview: amount received, amount paid, profit/loss and balance
 * cards, a daily cashflow strip, the per-channel breakdown and recent
 * receipts/payments. The backend caches the trailing window per tenant.
 */
export function OverviewTab({ onOpenTab, days, onDaysChange }: OverviewTabProps) {
  const overviewQuery = useAccountingOverview(days)
  const data = overviewQuery.data
  const metrics = data?.metrics
  const loading = overviewQuery.isLoading && !data

  const channels = data?.channels ?? []
  const recentPayments = data?.recentPayments ?? []
  const dailySeries = data?.dailySeries ?? []

  const channelColumns: Columns<ChannelSummary> = [
    {
      title: 'Channel',
      dataIndex: 'name',
      key: 'name',
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text strong>{record.name}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {[record.provider, FINANCIAL_KIND_LABELS[record.kind]].filter(Boolean).join(' · ')}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'isActive',
      key: 'isActive',
      width: 96,
      render: (value: boolean) => (
        <Tag color={value ? 'success' : 'default'}>{value ? 'Active' : 'Inactive'}</Tag>
      ),
    },
    {
      title: 'Received',
      dataIndex: 'received',
      key: 'received',
      align: 'right',
      width: 150,
      render: (_value, record) => (
        <Typography.Text style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          {formatAccountingMoney(record.received, record.currency)}
        </Typography.Text>
      ),
    },
    {
      title: 'Paid',
      dataIndex: 'paid',
      key: 'paid',
      align: 'right',
      width: 150,
      render: (_value, record) => (
        <Typography.Text style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          {formatAccountingMoney(record.paid, record.currency)}
        </Typography.Text>
      ),
    },
    {
      title: 'Balance',
      dataIndex: 'balance',
      key: 'balance',
      align: 'right',
      width: 150,
      render: (_value, record) => (
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {formatAccountingMoney(record.balance, record.currency)}
        </Typography.Text>
      ),
    },
  ]

  const recentColumns: Columns<AccountingPayment> = [
    {
      title: 'Date',
      dataIndex: 'paymentDate',
      key: 'paymentDate',
      width: 110,
      render: (value: string) => (
        <Typography.Text type="secondary">{formatDate(value)}</Typography.Text>
      ),
    },
    {
      title: 'Entry',
      dataIndex: 'paymentNumber',
      key: 'paymentNumber',
      width: 170,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text
            strong
            style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
          >
            {record.paymentNumber}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {record.partyName}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Direction',
      dataIndex: 'direction',
      key: 'direction',
      width: 104,
      render: (value: string) =>
        value === 'in' ? <Tag color="success">Received</Tag> : <Tag color="warning">Paid</Tag>,
    },
    {
      title: 'Applied to',
      key: 'appliedTo',
      width: 180,
      render: (_value, record) => (
        <Typography.Text>
          {record.invoiceNumber ??
            record.billNumber ??
            record.categoryAccountName ??
            'Unapplied'}
        </Typography.Text>
      ),
    },
    {
      title: 'Channel',
      dataIndex: 'financialAccountName',
      key: 'financialAccountName',
      width: 150,
      render: (value: string | null) => (
        <Typography.Text type={value ? undefined : 'secondary'}>{value ?? '—'}</Typography.Text>
      ),
    },
    {
      title: 'Amount',
      dataIndex: 'amount',
      key: 'amount',
      align: 'right',
      width: 140,
      render: (_value, record) => (
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {formatAccountingMoney(record.amount)}
        </Typography.Text>
      ),
    },
  ]

  return (
    <Flex vertical gap={16}>
      {overviewQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load accounting overview"
          description={getErrorMessage(overviewQuery.error)}
          action={
            <Button size="small" onClick={() => void overviewQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <Flex justify="space-between" align="center" gap={12} wrap="wrap">
        <Flex vertical gap={2}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            Cashflow & financial health
          </Typography.Title>
          <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
            {data
              ? `${formatDate(data.window.startDate)} – ${formatDate(data.window.endDate)}`
              : 'Metrics and channel activity for the selected window'}
          </Typography.Text>
        </Flex>
        <Space wrap>
          <Select
            value={days}
            options={WINDOW_OPTIONS}
            onChange={onDaysChange}
            style={{ width: 160 }}
            aria-label="Overview window"
          />
          <Button
            icon={<ReloadOutlined />}
            loading={overviewQuery.isFetching}
            onClick={() => void overviewQuery.refetch()}
          >
            Refresh
          </Button>
        </Space>
      </Flex>

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} xl={8}>
          <StatCard
            label="Amount received"
            value={formatAccountingMoney(metrics?.amountReceived)}
            icon={<ArrowDownOutlined />}
            hint={`Net cash flow ${formatAccountingMoney(metrics?.netCashFlow)}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={8}>
          <StatCard
            label="Amount paid"
            value={formatAccountingMoney(metrics?.amountPaid)}
            icon={<ArrowUpOutlined />}
            hint={`Expenses ${formatAccountingMoney(metrics?.totalExpense)}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={8}>
          <StatCard
            label="Profit / Loss"
            value={formatAccountingMoney(metrics?.profitLoss)}
            icon={<AccountBookOutlined />}
            hint={`Income ${formatAccountingMoney(metrics?.totalIncome)} · Gross ${formatAccountingMoney(metrics?.grossProfit)}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={8}>
          <StatCard
            label="Receivables outstanding"
            value={formatAccountingMoney(metrics?.receivablesOutstanding)}
            icon={<FileTextOutlined />}
            hint="Invoices awaiting collection"
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={8}>
          <StatCard
            label="Payables outstanding"
            value={formatAccountingMoney(metrics?.payablesOutstanding)}
            icon={<TeamOutlined />}
            hint="Bills owed to vendors"
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={8}>
          <StatCard
            label="Money balance"
            value={formatAccountingMoney(metrics?.moneyBalance)}
            icon={<WalletOutlined />}
            hint="Cash, bank, wallets and cards"
            loading={loading}
          />
        </Col>
      </Row>

      <Card
        variant="outlined"
        title="Daily cashflow"
        extra={
          <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
            Received vs paid per day
          </Typography.Text>
        }
      >
        <DailyCashflowChart points={dailySeries} loading={loading} />
      </Card>

      <Card
        variant="outlined"
        title="Channels"
        extra={
          <Button type="link" size="small" onClick={() => onOpenTab('setup')}>
            Manage money accounts
          </Button>
        }
      >
        <DataTable<ChannelSummary>
          columns={channelColumns}
          data={data ? channels : undefined}
          loading={overviewQuery.isFetching}
          rowKey="id"
          size="small"
          empty={
            <EmptyState
              title="No money accounts yet"
              description="Add a bank account, cash box, JazzCash or card wallet to start recording money in and out."
              action={
                <Button type="primary" onClick={() => onOpenTab('setup')}>
                  Add money account
                </Button>
              }
            />
          }
        />
      </Card>

      <Card
        variant="outlined"
        title="Recent receipts & payments"
        extra={
          <Button type="link" size="small" onClick={() => onOpenTab('payments')}>
            View all payments
          </Button>
        }
      >
        <DataTable<AccountingPayment>
          columns={recentColumns}
          data={data ? recentPayments : undefined}
          loading={overviewQuery.isFetching}
          rowKey="id"
          size="small"
          empty={
            <EmptyState
              title="No money moved yet"
              description="Record a receipt against an invoice or a payment against a vendor bill."
              action={
                <Button type="primary" onClick={() => onOpenTab('payments')}>
                  Record entry
                </Button>
              }
            />
          }
        />
      </Card>
    </Flex>
  )
}

interface DailyCashflowChartProps {
  points: DailyCashflowPoint[]
  loading: boolean
}

/** Lightweight two-bar-per-day strip; no chart dependency needed. */
function DailyCashflowChart({ points, loading }: DailyCashflowChartProps) {
  const maxValue = points.reduce(
    (max, point) => Math.max(max, point.received, point.paid),
    0,
  )

  if (loading) {
    return (
      <Flex align="center" justify="center" style={{ height: 150 }}>
        <Typography.Text type="secondary">Loading cashflow…</Typography.Text>
      </Flex>
    )
  }

  if (points.length === 0 || maxValue <= 0) {
    return (
      <Flex align="center" justify="center" style={{ height: 150 }}>
        <Typography.Text type="secondary">
          No receipts or payments in this window yet.
        </Typography.Text>
      </Flex>
    )
  }

  return (
    <Flex vertical gap={10}>
      <Flex align="flex-end" gap={3} style={{ height: 140 }}>
        {points.map((point) => {
          const receivedHeight = Math.round((point.received / maxValue) * 100)
          const paidHeight = Math.round((point.paid / maxValue) * 100)
          return (
            <Tooltip
              key={point.date}
              title={`${formatDate(point.date)} · Received ${formatAccountingMoney(point.received)} · Paid ${formatAccountingMoney(point.paid)}`}
            >
              <Flex
                align="flex-end"
                gap={1}
                style={{ flex: 1, height: '100%', minWidth: 3 }}
              >
                <div
                  style={{
                    flex: 1,
                    height: `${Math.max(receivedHeight, point.received > 0 ? 4 : 0)}%`,
                    background: '#2f9e44',
                    borderRadius: 2,
                  }}
                />
                <div
                  style={{
                    flex: 1,
                    height: `${Math.max(paidHeight, point.paid > 0 ? 4 : 0)}%`,
                    background: '#e8590c',
                    borderRadius: 2,
                  }}
                />
              </Flex>
            </Tooltip>
          )
        })}
      </Flex>
      <Flex justify="space-between" align="center" gap={12} wrap>
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {formatDate(points[0]?.date)}
        </Typography.Text>
        <Flex gap={16} align="center">
          <Flex align="center" gap={6}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: '#2f9e44' }} />
            <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
              Received
            </Typography.Text>
          </Flex>
          <Flex align="center" gap={6}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: '#e8590c' }} />
            <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
              Paid
            </Typography.Text>
          </Flex>
        </Flex>
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {formatDate(points[points.length - 1]?.date)}
        </Typography.Text>
      </Flex>
    </Flex>
  )
}
