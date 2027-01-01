import { PlusOutlined, WalletOutlined } from '@ant-design/icons'
import { Alert, Button, Col, Flex, Row, Select, Tooltip, Typography } from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { StatCard } from '@/components/ui/StatCard'
import { PaymentDrawer } from '@/features/accounts/components/PaymentDrawer'
import { PaymentStatusTag } from '@/features/accounts/components/PaymentStatusTag'
import {
  formatAccountingMoney,
  RECEIVABLE_STATUS_OPTIONS,
} from '@/features/accounts/helpers'
import { useReceivables } from '@/features/accounts/hooks'
import type { ReceivableItem, ReceivableStatusFilter } from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate, formatNumber } from '@/lib/utils/format'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const DEFAULT_PAGE_SIZE = 10

/**
 * Customer receivables: every invoice with amount received, balance due and
 * overdue flag. Receipts are recorded against an invoice so the ledger knows
 * which sale the money settled.
 */
export function ReceivablesTab() {
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [status, setStatus] = useState<ReceivableStatusFilter | undefined>(undefined)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [paymentDrawerOpen, setPaymentDrawerOpen] = useState(false)
  const [paymentInvoiceId, setPaymentInvoiceId] = useState<string | null>(null)

  const receivablesQuery = useReceivables({
    page,
    pageSize,
    q: debouncedSearch.trim() || undefined,
    status,
  })

  const result = receivablesQuery.data
  const summary = result?.summary
  const items = result?.items ?? []
  const total = result?.meta.totalItems ?? 0
  const hasActiveFilters = search.trim() !== '' || status !== undefined

  const handleSearchChange = (value: string) => {
    setSearch(value)
    setPage(1)
  }

  const handleReset = () => {
    setSearch('')
    setStatus(undefined)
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

  const openReceipt = (invoiceId: string | null) => {
    setPaymentInvoiceId(invoiceId)
    setPaymentDrawerOpen(true)
  }

  const closeReceipt = () => {
    setPaymentDrawerOpen(false)
    setPaymentInvoiceId(null)
  }

  const columns: Columns<ReceivableItem> = [
    {
      title: 'Invoice',
      dataIndex: 'invoiceNumber',
      key: 'invoiceNumber',
      width: 200,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text
            strong
            style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
            ellipsis
          >
            {record.invoiceNumber}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
            {record.customerName}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Issued',
      dataIndex: 'issueDate',
      key: 'issueDate',
      width: 108,
      render: (value: string) => (
        <Typography.Text type="secondary" style={{ whiteSpace: 'nowrap' }}>
          {formatDate(value)}
        </Typography.Text>
      ),
    },
    {
      title: 'Due',
      dataIndex: 'dueDate',
      key: 'dueDate',
      width: 108,
      render: (value: string | null) => (
        <Typography.Text type={value ? undefined : 'secondary'} style={{ whiteSpace: 'nowrap' }}>
          {formatDate(value)}
        </Typography.Text>
      ),
    },
    {
      title: 'Total',
      dataIndex: 'total',
      key: 'total',
      width: 130,
      align: 'right',
      render: (_value, record) => (
        <Typography.Text style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          {formatAccountingMoney(record.total, record.currency)}
        </Typography.Text>
      ),
    },
    {
      title: 'Received',
      dataIndex: 'paidAmount',
      key: 'paidAmount',
      width: 130,
      align: 'right',
      render: (_value, record) => (
        <Typography.Text style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          {formatAccountingMoney(record.paidAmount, record.currency)}
        </Typography.Text>
      ),
    },
    {
      title: 'Balance',
      dataIndex: 'balanceDue',
      key: 'balanceDue',
      width: 130,
      align: 'right',
      render: (_value, record) => (
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {formatAccountingMoney(record.balanceDue, record.currency)}
        </Typography.Text>
      ),
    },
    {
      title: 'Status',
      key: 'status',
      width: 150,
      render: (_value, record) => (
        <PaymentStatusTag status={record.paymentStatus} isOverdue={record.isOverdue} />
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 64,
      align: 'right',
      render: (_value, record) => (
        <Tooltip title="Record receipt against this invoice">
          <Button
            type="text"
            size="small"
            icon={<WalletOutlined />}
            aria-label="Record receipt"
            disabled={record.balanceDue <= 0}
            onClick={() => openReceipt(record.id)}
          />
        </Tooltip>
      ),
    },
  ]

  const newReceiptButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={() => openReceipt(null)}>
      Record receipt
    </Button>
  )

  return (
    <Flex vertical gap={16}>
      {receivablesQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load receivables"
          description={getErrorMessage(receivablesQuery.error)}
          action={
            <Button size="small" onClick={() => void receivablesQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total invoiced"
            value={formatAccountingMoney(summary?.totalInvoiced)}
            hint={`${formatNumber(summary?.totalDocuments ?? 0)} ${(summary?.totalDocuments ?? 0) === 1 ? 'invoice' : 'invoices'}`}
            loading={receivablesQuery.isLoading && !result}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total received"
            value={formatAccountingMoney(summary?.totalPaid)}
            hint="Applied receipts in this filter"
            loading={receivablesQuery.isLoading && !result}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Outstanding"
            value={formatAccountingMoney(summary?.totalOutstanding)}
            hint="Still to be collected"
            loading={receivablesQuery.isLoading && !result}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Overdue"
            value={formatNumber(items.filter((item) => item.isOverdue).length)}
            hint="Overdue on this page"
            loading={receivablesQuery.isLoading && !result}
          />
        </Col>
      </Row>

      <FilterBar
        searchValue={search}
        onSearchChange={handleSearchChange}
        searchPlaceholder="Search invoices by number, customer or email…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={newReceiptButton}
      >
        <Select
          allowClear
          placeholder="Status"
          value={status}
          style={{ width: 150 }}
          options={RECEIVABLE_STATUS_OPTIONS}
          onChange={(value: ReceivableStatusFilter | undefined) => {
            setStatus(value)
            setPage(1)
          }}
        />
      </FilterBar>

      <DataTable<ReceivableItem>
        columns={columns}
        data={result?.items}
        loading={receivablesQuery.isFetching}
        rowKey="id"
        size="small"
        total={total}
        page={page}
        pageSize={pageSize}
        onPageChange={handlePageChange}
        toolbar={
          <Typography.Text type="secondary">
            {total} {total === 1 ? 'invoice' : 'invoices'} in this filter
          </Typography.Text>
        }
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching receivables"
              description="Try another status or search term."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No invoices yet"
              description="Invoices you create in the Invoices section appear here automatically for collection tracking."
              action={newReceiptButton}
            />
          )
        }
      />

      <PaymentDrawer
        open={paymentDrawerOpen}
        initialDirection="in"
        initialInvoiceId={paymentInvoiceId}
        onClose={closeReceipt}
      />
    </Flex>
  )
}
