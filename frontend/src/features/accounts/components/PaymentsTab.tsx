import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  DatePicker,
  Flex,
  Select,
  Space,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import type { TableProps } from 'antd'
import type { Dayjs } from 'dayjs'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { PaymentDrawer } from '@/features/accounts/components/PaymentDrawer'
import { DIRECTION_OPTIONS, formatAccountingMoney } from '@/features/accounts/helpers'
import { useDeletePayment, useFinancialAccounts, usePayments } from '@/features/accounts/hooks'
import type {
  AccountingPayment,
  PaymentDirection,
  PaymentListParams,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const DEFAULT_PAGE_SIZE = 10
const DATE_FORMAT = 'YYYY-MM-DD'

/**
 * Every receipt and payment across the tenant: who paid or received money,
 * through which money account / channel, and which invoice, bill or income /
 * expense category it was applied to.
 */
export function PaymentsTab() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canDelete = currentUser?.role === 'admin'

  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [direction, setDirection] = useState<PaymentDirection | undefined>(undefined)
  const [financialAccountId, setFinancialAccountId] = useState<string | undefined>(undefined)
  const [dateRange, setDateRange] = useState<[Dayjs, Dayjs] | null>(null)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editingPayment, setEditingPayment] = useState<AccountingPayment | null>(null)
  const [newDirection, setNewDirection] = useState<PaymentDirection>('in')

  const params: PaymentListParams = {
    page,
    pageSize,
    direction,
    financialAccountId: financialAccountId || undefined,
    fromDate: dateRange ? dateRange[0].format(DATE_FORMAT) : undefined,
    toDate: dateRange ? dateRange[1].format(DATE_FORMAT) : undefined,
    q: debouncedSearch.trim() || undefined,
  }

  const paymentsQuery = usePayments(params)
  const accountsQuery = useFinancialAccounts(false)
  const deleteMutation = useDeletePayment()

  const result = paymentsQuery.data
  const items = result?.items ?? []
  const total = result?.total ?? 0
  const accounts = accountsQuery.data ?? []
  const hasActiveFilters =
    search.trim() !== '' ||
    direction !== undefined ||
    Boolean(financialAccountId) ||
    dateRange !== null

  const handleSearchChange = (value: string) => {
    setSearch(value)
    setPage(1)
  }

  const handleReset = () => {
    setSearch('')
    setDirection(undefined)
    setFinancialAccountId(undefined)
    setDateRange(null)
    setPage(1)
  }

  const handlePageChange = (nextPage: number, nextPageSize: number) => {
    if (nextPageSize !== pageSize) {
      setPageSize(nextPageSize)
      setPage(1)
      return
    }
    setPage(nextPage)
  }

  const openCreate = (dir: PaymentDirection) => {
    setEditingPayment(null)
    setNewDirection(dir)
    setDrawerOpen(true)
  }

  const openEdit = (payment: AccountingPayment) => {
    setEditingPayment(payment)
    setDrawerOpen(true)
  }

  const closeDrawer = () => {
    setDrawerOpen(false)
    setEditingPayment(null)
  }

  const handleDelete = async (payment: AccountingPayment) => {
    try {
      await deleteMutation.mutateAsync(payment.id)
      message.success(`${payment.paymentNumber} deleted`)
      if (items.length === 1 && page > 1) {
        setPage(page - 1)
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<AccountingPayment> = [
    {
      title: 'Date',
      dataIndex: 'paymentDate',
      key: 'paymentDate',
      width: 112,
      render: (value: string) => (
        <Typography.Text type="secondary" style={{ whiteSpace: 'nowrap' }}>
          {formatDate(value)}
        </Typography.Text>
      ),
    },
    {
      title: 'Entry',
      dataIndex: 'paymentNumber',
      key: 'paymentNumber',
      width: 190,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text
            strong
            style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
            ellipsis
          >
            {record.paymentNumber}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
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
      render: (value: PaymentDirection) =>
        value === 'in' ? <Tag color="success">Received</Tag> : <Tag color="warning">Paid</Tag>,
    },
    {
      title: 'Received from / paid to',
      dataIndex: 'partyName',
      key: 'partyName',
      width: 190,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text ellipsis>{record.partyName}</Typography.Text>
          {record.contactName && record.contactName !== record.partyName ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
              {record.contactName}
            </Typography.Text>
          ) : null}
        </Flex>
      ),
    },
    {
      title: 'Applied to',
      key: 'appliedTo',
      width: 180,
      render: (_value, record) => {
        const target = record.invoiceNumber
          ? `Invoice ${record.invoiceNumber}`
          : record.billNumber
            ? `Bill ${record.billNumber}`
            : record.categoryAccountName
        return target ? (
          <Typography.Text ellipsis>{target}</Typography.Text>
        ) : (
          <Typography.Text type="secondary">Unapplied</Typography.Text>
        )
      },
    },
    {
      title: 'Channel',
      dataIndex: 'financialAccountName',
      key: 'financialAccountName',
      width: 160,
      render: (value: string | null) => (
        <Typography.Text type={value ? undefined : 'secondary'} ellipsis>
          {value ?? '—'}
        </Typography.Text>
      ),
    },
    {
      title: 'Reference',
      dataIndex: 'reference',
      key: 'reference',
      width: 150,
      render: (value: string | null) =>
        value ? (
          <Typography.Text type="secondary" ellipsis>
            {value}
          </Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Amount',
      dataIndex: 'amount',
      key: 'amount',
      width: 150,
      align: 'right',
      render: (_value, record) => (
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {record.direction === 'in' ? '+' : '−'}
          {formatAccountingMoney(record.amount)}
        </Typography.Text>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: canDelete ? 84 : 52,
      align: 'right',
      render: (_value, record) => (
        <Space size={0}>
          <Tooltip title="Edit entry">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              aria-label="Edit entry"
              onClick={() => openEdit(record)}
            />
          </Tooltip>
          {canDelete ? (
            <ConfirmDelete
              title={`Delete ${record.paymentNumber}?`}
              description="This reverses the journal entry and restores the linked invoice or bill balance."
              onConfirm={() => handleDelete(record)}
            >
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                aria-label="Delete entry"
                title="Delete entry"
              />
            </ConfirmDelete>
          ) : null}
        </Space>
      ),
    },
  ]

  const newReceiptButton = (
    <Button icon={<PlusOutlined />} onClick={() => openCreate('in')}>
      New receipt
    </Button>
  )

  const newPaymentButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={() => openCreate('out')}>
      New payment
    </Button>
  )

  return (
    <Flex vertical gap={16}>
      {paymentsQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load receipts and payments"
          description={getErrorMessage(paymentsQuery.error)}
          action={
            <Button size="small" onClick={() => void paymentsQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <FilterBar
        searchValue={search}
        onSearchChange={handleSearchChange}
        searchPlaceholder="Search by number, party or reference…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={
          <Space wrap>
            {newReceiptButton}
            {newPaymentButton}
          </Space>
        }
      >
        <Select
          allowClear
          placeholder="Direction"
          value={direction}
          style={{ width: 160 }}
          options={DIRECTION_OPTIONS}
          onChange={(value: PaymentDirection | undefined) => {
            setDirection(value)
            setPage(1)
          }}
        />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          placeholder="Money account"
          value={financialAccountId}
          style={{ width: 200 }}
          options={accounts.map((account) => ({
            value: account.id,
            label: `${account.name} · ${account.currency}`,
          }))}
          onChange={(value: string | undefined) => {
            setFinancialAccountId(value)
            setPage(1)
          }}
        />
        <DatePicker.RangePicker
          allowClear
          value={dateRange}
          format="DD MMM YYYY"
          placeholder={['From date', 'To date']}
          onChange={(values) => {
            const start = values?.[0]
            const end = values?.[1]
            setDateRange(start && end ? [start, end] : null)
            setPage(1)
          }}
        />
      </FilterBar>

      <DataTable<AccountingPayment>
        columns={columns}
        data={result?.items}
        loading={paymentsQuery.isFetching}
        rowKey="id"
        size="small"
        total={total}
        page={page}
        pageSize={pageSize}
        onPageChange={handlePageChange}
        toolbar={
          <Typography.Text type="secondary">
            {total} {total === 1 ? 'entry' : 'entries'} in this filter
          </Typography.Text>
        }
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching entries"
              description="Try another direction, money account or date range."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No receipts or payments yet"
              description="Record a receipt against a customer invoice or a payment against a vendor bill to see every channel movement here."
              action={
                <Space>
                  {newReceiptButton}
                  {newPaymentButton}
                </Space>
              }
            />
          )
        }
      />

      <PaymentDrawer
        open={drawerOpen}
        payment={editingPayment}
        initialDirection={editingPayment ? undefined : newDirection}
        onClose={closeDrawer}
      />
    </Flex>
  )
}
