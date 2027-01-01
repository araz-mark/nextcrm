import { ReloadOutlined } from '@ant-design/icons'
import {
  Alert,
  Button,
  Card,
  Col,
  DatePicker,
  Flex,
  Row,
  Segmented,
  Space,
  Tag,
  Typography,
  theme,
} from 'antd'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'
import { useState } from 'react'
import { StatCard } from '@/components/ui/StatCard'
import { formatAccountingMoney, roundMoney } from '@/features/accounts/helpers'
import { useBalanceSheet, useProfitLoss } from '@/features/accounts/hooks'
import type { BalanceSheetLine, ProfitLossLine } from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDate } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

type ReportKey = 'profit-loss' | 'balance-sheet'

const REPORT_OPTIONS: { label: string; value: ReportKey }[] = [
  { label: 'Profit & loss', value: 'profit-loss' },
  { label: 'Balance sheet', value: 'balance-sheet' },
]

const DATE_FORMAT = 'YYYY-MM-DD'

/** Profit & loss statement and balance sheet, computed live from the ledger. */
export function ReportsTab() {
  const [report, setReport] = useState<ReportKey>('profit-loss')

  return (
    <Flex vertical gap={16}>
      <Flex justify="space-between" align="center" wrap gap={12}>
        <Flex vertical gap={2}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            Financial statements
          </Typography.Title>
          <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
            Computed live from every posted double-entry journal.
          </Typography.Text>
        </Flex>
        <Segmented
          value={report}
          options={REPORT_OPTIONS}
          onChange={(value) => setReport(value as ReportKey)}
        />
      </Flex>

      {report === 'profit-loss' ? <ProfitLossReportView /> : <BalanceSheetView />}
    </Flex>
  )
}

function ProfitLossReportView() {
  const { token } = theme.useToken()
  const [range, setRange] = useState<[Dayjs, Dayjs] | null>(() => [
    dayjs().startOf('year'),
    dayjs(),
  ])

  const fromDate = range ? range[0].format(DATE_FORMAT) : undefined
  const toDate = range ? range[1].format(DATE_FORMAT) : undefined
  const reportQuery = useProfitLoss({ fromDate, toDate })

  const report = reportQuery.data
  const loading = reportQuery.isLoading && !report
  const income = report?.income ?? []
  const expenses = report?.expenses ?? []
  const cogsLines = expenses.filter((line) => line.accountSubtype === 'cost_of_goods_sold')
  const operatingLines = expenses.filter((line) => line.accountSubtype !== 'cost_of_goods_sold')
  const totalExpense = report?.totalExpense ?? 0
  const cogs = report?.cogs ?? 0
  const operatingExpenses = roundMoney(totalExpense - cogs)
  const grossProfit = report?.grossProfit ?? 0
  const netProfit = report?.netProfit ?? 0

  const periodLabel = report
    ? report.fromDate && report.toDate
      ? `${formatDate(report.fromDate)} – ${formatDate(report.toDate)}`
      : 'All time'
    : 'Income and expenses for the selected period'

  return (
    <Flex vertical gap={16}>
      {reportQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load the profit & loss statement"
          description={getErrorMessage(reportQuery.error)}
          action={
            <Button size="small" onClick={() => void reportQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <Flex justify="space-between" align="center" wrap gap={12}>
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {periodLabel}
        </Typography.Text>
        <Space wrap>
          <DatePicker.RangePicker
            allowClear
            value={range}
            format="DD MMM YYYY"
            placeholder={['From date', 'To date']}
            onChange={(values) => {
              const start = values?.[0]
              const end = values?.[1]
              setRange(start && end ? [start, end] : null)
            }}
          />
          <Button
            icon={<ReloadOutlined />}
            loading={reportQuery.isFetching}
            onClick={() => void reportQuery.refetch()}
          >
            Refresh
          </Button>
        </Space>
      </Flex>

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total income"
            value={formatAccountingMoney(report?.totalIncome)}
            hint={`${income.length} income ${income.length === 1 ? 'account' : 'accounts'}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total expenses"
            value={formatAccountingMoney(report?.totalExpense)}
            hint={`Includes COGS ${formatAccountingMoney(cogs)}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Gross profit"
            value={formatAccountingMoney(report?.grossProfit)}
            hint="Income minus cost of goods sold"
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label={netProfit < 0 ? 'Net loss' : 'Net profit'}
            value={formatAccountingMoney(netProfit)}
            hint="Income minus all expenses"
            loading={loading}
          />
        </Col>
      </Row>

      <Card variant="outlined" title="Profit & loss statement">
        {loading ? (
          <EmptyLine text="Loading statement…" />
        ) : report ? (
          <Flex vertical gap={0}>
            <StatementSectionHeader label="Income" />
            {income.length === 0 ? (
              <EmptyLine text="No income posted in this period." />
            ) : (
              income.map((line) => <ProfitLossLineRow key={line.id} line={line} />)
            )}
            <StatementRow label="Total income" amount={report.totalIncome} strong bordered />

            <StatementSectionHeader label="Cost of goods sold" />
            {cogsLines.length === 0 ? (
              <EmptyLine text="No cost of goods sold posted in this period." />
            ) : (
              cogsLines.map((line) => <ProfitLossLineRow key={line.id} line={line} />)
            )}
            <StatementRow
              label="Total cost of goods sold"
              amount={cogs}
              strong
              bordered
            />
            <StatementRow
              label="Gross profit"
              amount={grossProfit}
              strong
              bordered
              color={grossProfit < 0 ? token.colorError : undefined}
            />

            <StatementSectionHeader label="Operating & other expenses" />
            {operatingLines.length === 0 ? (
              <EmptyLine text="No operating expenses posted in this period." />
            ) : (
              operatingLines.map((line) => <ProfitLossLineRow key={line.id} line={line} />)
            )}
            <StatementRow
              label="Total operating expenses"
              amount={operatingExpenses}
              strong
              bordered
            />
            <StatementRow
              label="Total expenses"
              amount={totalExpense}
              sublabel="Cost of goods sold plus operating expenses"
              bordered
            />

            <StatementRow
              label={netProfit < 0 ? 'Net loss' : 'Net profit'}
              amount={netProfit}
              strong
              large
              bordered
              color={netProfit < 0 ? token.colorError : token.colorSuccess}
            />
          </Flex>
        ) : (
          <EmptyLine text="Statement unavailable." />
        )}
      </Card>
    </Flex>
  )
}

function ProfitLossLineRow({ line }: { line: ProfitLossLine }) {
  return (
    <StatementRow
      label={`${line.code} · ${line.name}`}
      amount={line.amount}
      sublabel={line.accountSubtype ? humanizeSubtype(line.accountSubtype) : undefined}
    />
  )
}

function BalanceSheetView() {
  const [asOf, setAsOf] = useState<Dayjs | null>(() => dayjs())
  const asOfParam = asOf ? asOf.format(DATE_FORMAT) : undefined
  const reportQuery = useBalanceSheet(asOfParam)

  const report = reportQuery.data
  const loading = reportQuery.isLoading && !report
  const assets = report?.assets ?? []
  const liabilities = report?.liabilities ?? []
  const equity = report?.equity ?? []
  const totalLiabilitiesAndEquity = report
    ? roundMoney(report.totalLiabilities + report.totalEquity)
    : 0

  return (
    <Flex vertical gap={16}>
      {reportQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load the balance sheet"
          description={getErrorMessage(reportQuery.error)}
          action={
            <Button size="small" onClick={() => void reportQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <Flex justify="space-between" align="center" wrap gap={12}>
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {report ? `As of ${formatDate(report.asOf)}` : 'Assets, liabilities and equity at a point in time'}
        </Typography.Text>
        <Space wrap>
          <DatePicker
            allowClear
            value={asOf}
            format="DD MMM YYYY"
            placeholder="As of date"
            onChange={(value: Dayjs | null) => setAsOf(value)}
          />
          <Button
            icon={<ReloadOutlined />}
            loading={reportQuery.isFetching}
            onClick={() => void reportQuery.refetch()}
          >
            Refresh
          </Button>
        </Space>
      </Flex>

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total assets"
            value={formatAccountingMoney(report?.totalAssets)}
            hint={`${assets.length} asset ${assets.length === 1 ? 'account' : 'accounts'}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total liabilities"
            value={formatAccountingMoney(report?.totalLiabilities)}
            hint={`${liabilities.length} liability ${liabilities.length === 1 ? 'account' : 'accounts'}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total equity"
            value={formatAccountingMoney(report?.totalEquity)}
            hint={`Includes retained earnings ${formatAccountingMoney(report?.retainedEarnings)}`}
            loading={loading}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Position check"
            value={
              report ? (
                <Tag
                  color={report.isBalanced ? 'success' : 'error'}
                  style={{ fontSize: typography.size.bodyStrong, padding: '4px 12px' }}
                >
                  {report.isBalanced ? 'Balanced' : 'Out of balance'}
                </Tag>
              ) : (
                '—'
              )
            }
            hint="Assets = liabilities + equity"
            loading={loading}
          />
        </Col>
      </Row>

      <Card variant="outlined" title="Statement of financial position">
        {loading ? (
          <EmptyLine text="Loading statement…" />
        ) : report ? (
          <Flex vertical gap={0}>
            <StatementSectionHeader label="Assets" />
            {assets.length === 0 ? (
              <EmptyLine text="No asset balances yet." />
            ) : (
              assets.map((line) => <BalanceSheetLineRow key={line.id} line={line} />)
            )}
            <StatementRow label="Total assets" amount={report.totalAssets} strong bordered />

            <StatementSectionHeader label="Liabilities" />
            {liabilities.length === 0 ? (
              <EmptyLine text="No liability balances yet." />
            ) : (
              liabilities.map((line) => <BalanceSheetLineRow key={line.id} line={line} />)
            )}
            <StatementRow
              label="Total liabilities"
              amount={report.totalLiabilities}
              strong
              bordered
            />

            <StatementSectionHeader label="Equity" />
            {equity.length === 0 ? (
              <EmptyLine text="No equity balances yet." />
            ) : (
              equity.map((line) => <BalanceSheetLineRow key={line.id} line={line} />)
            )}
            <StatementRow label="Total equity" amount={report.totalEquity} strong bordered />

            <StatementRow
              label="Total liabilities & equity"
              amount={totalLiabilitiesAndEquity}
              strong
              large
              bordered
            />

            <Flex
              justify="space-between"
              align="center"
              gap={12}
              wrap
              style={{ paddingTop: 12 }}
            >
              <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
                Assets must equal liabilities plus equity.
              </Typography.Text>
              <Tag color={report.isBalanced ? 'success' : 'error'} style={{ marginInlineEnd: 0 }}>
                {report.isBalanced ? 'Balanced' : 'Out of balance'}
              </Tag>
            </Flex>
          </Flex>
        ) : (
          <EmptyLine text="Statement unavailable." />
        )}
      </Card>
    </Flex>
  )
}

function BalanceSheetLineRow({ line }: { line: BalanceSheetLine }) {
  const isRetained = line.id === 'retained-earnings'
  return (
    <StatementRow
      label={`${line.code} · ${line.name}`}
      amount={line.balance}
      sublabel={
        isRetained
          ? 'Accumulated income less expenses not yet closed to equity'
          : line.accountSubtype
            ? humanizeSubtype(line.accountSubtype)
            : undefined
      }
    />
  )
}

function StatementSectionHeader({ label }: { label: string }) {
  return (
    <Typography.Text
      type="secondary"
      style={{
        display: 'block',
        marginTop: 16,
        marginBottom: 4,
        fontSize: typography.size.caption,
        textTransform: 'uppercase',
        letterSpacing: 0.6,
        fontWeight: 600,
      }}
    >
      {label}
    </Typography.Text>
  )
}

interface StatementRowProps {
  label: string
  amount: number
  sublabel?: string
  strong?: boolean
  bordered?: boolean
  large?: boolean
  color?: string
}

function StatementRow({
  label,
  amount,
  sublabel,
  strong = false,
  bordered = false,
  large = false,
  color,
}: StatementRowProps) {
  const { token } = theme.useToken()
  return (
    <Flex
      justify="space-between"
      align="center"
      gap={16}
      style={{
        padding: large ? '12px 0 4px' : '8px 0',
        borderTop: bordered ? `1px solid ${token.colorBorderSecondary}` : undefined,
      }}
    >
      <Flex vertical gap={0} style={{ minWidth: 0 }}>
        <Typography.Text strong={strong}>{label}</Typography.Text>
        {sublabel ? (
          <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
            {sublabel}
          </Typography.Text>
        ) : null}
      </Flex>
      <Typography.Text
        strong={strong}
        style={{
          fontVariantNumeric: 'tabular-nums',
          whiteSpace: 'nowrap',
          fontSize: large ? typography.size.metric : undefined,
          color,
        }}
      >
        {formatAccountingMoney(amount)}
      </Typography.Text>
    </Flex>
  )
}

function EmptyLine({ text }: { text: string }) {
  return (
    <Typography.Text
      type="secondary"
      style={{ display: 'block', padding: '8px 0', fontSize: typography.size.caption }}
    >
      {text}
    </Typography.Text>
  )
}

function humanizeSubtype(value: string): string {
  return value
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}
