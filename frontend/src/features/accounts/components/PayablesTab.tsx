import {
  DeleteOutlined,
  EditOutlined,
  PlusOutlined,
  WalletOutlined,
} from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  Col,
  Flex,
  Row,
  Select,
  Space,
  Tooltip,
  Typography,
} from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { StatCard } from '@/components/ui/StatCard'
import { BillDrawer } from '@/features/accounts/components/BillDrawer'
import { PaymentDrawer } from '@/features/accounts/components/PaymentDrawer'
import { PaymentStatusTag } from '@/features/accounts/components/PaymentStatusTag'
import {
  formatAccountingMoney,
  RECEIVABLE_STATUS_OPTIONS,
} from '@/features/accounts/helpers'
import { useDeleteBill, usePayables } from '@/features/accounts/hooks'
import type { PayableItem, ReceivableStatusFilter } from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate, formatNumber } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const DEFAULT_PAGE_SIZE = 10

/**
 * Vendor payables: every bill with amount paid, balance due and overdue flag.
 * Any member can create bills and record payments; only tenant admins delete.
 */
export function PayablesTab() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canDelete = currentUser?.role === 'admin'

  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [status, setStatus] = useState<ReceivableStatusFilter | undefined>(undefined)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)

  const [billDrawerOpen, setBillDrawerOpen] = useState(false)
  const [editingBillId, setEditingBillId] = useState<string | null>(null)
  const [paymentDrawerOpen, setPaymentDrawerOpen] = useState(false)
  const [paymentBillId, setPaymentBillId] = useState<string | null>(null)

  const payablesQuery = usePayables({
    page,
    pageSize,
    q: debouncedSearch.trim() || undefined,
    status,
  })
  const deleteMutation = useDeleteBill()

  const result = payablesQuery.data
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

  const openCreate = () => {
    setEditingBillId(null)
    setBillDrawerOpen(true)
  }

  const openEdit = (bill: PayableItem) => {
    setEditingBillId(bill.id)
    setBillDrawerOpen(true)
  }

  const closeBillDrawer = () => {
    setBillDrawerOpen(false)
    setEditingBillId(null)
  }

  const openPayment = (billId: string | null) => {
    setPaymentBillId(billId)
    setPaymentDrawerOpen(true)
  }

  const closePaymentDrawer = () => {
    setPaymentDrawerOpen(false)
    setPaymentBillId(null)
  }

  const handleDelete = async (bill: PayableItem) => {
    try {
      await deleteMutation.mutateAsync(bill.id)
      message.success(`Bill ${bill.billNumber} deleted`)
      if (items.length === 1 && page > 1) {
        setPage(page - 1)
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<PayableItem> = [
    {
      title: 'Bill',
      dataIndex: 'billNumber',
      key: 'billNumber',
      width: 200,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text
            strong
            style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
            ellipsis
          >
            {record.billNumber}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
            {record.vendorName}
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
      title: 'Paid',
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
      width: canDelete ? 140 : 100,
      align: 'right',
      render: (_value, record) => (
        <Space size={0}>
          <Tooltip title="Open bill">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              aria-label="Open bill"
              onClick={() => openEdit(record)}
            />
          </Tooltip>
          <Tooltip title="Record payment against this bill">
            <Button
              type="text"
              size="small"
              icon={<WalletOutlined />}
              aria-label="Record payment"
              disabled={record.balanceDue <= 0}
              onClick={() => openPayment(record.id)}
            />
          </Tooltip>
          {canDelete ? (
            <ConfirmDelete
              title={`Delete ${record.billNumber}?`}
              description="This removes the bill and its journal entry. Bills with payments cannot be deleted."
              onConfirm={() => handleDelete(record)}
            >
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                aria-label="Delete bill"
                title="Delete bill"
              />
            </ConfirmDelete>
          ) : null}
        </Space>
      ),
    },
  ]

  const newBillButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
      New bill
    </Button>
  )

  return (
    <Flex vertical gap={16}>
      {payablesQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load payables"
          description={getErrorMessage(payablesQuery.error)}
          action={
            <Button size="small" onClick={() => void payablesQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total billed"
            value={formatAccountingMoney(summary?.totalBilled)}
            hint={`${formatNumber(summary?.totalDocuments ?? 0)} ${(summary?.totalDocuments ?? 0) === 1 ? 'bill' : 'bills'}`}
            loading={payablesQuery.isLoading && !result}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Total paid"
            value={formatAccountingMoney(summary?.totalPaid)}
            hint="Payments applied in this filter"
            loading={payablesQuery.isLoading && !result}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Outstanding"
            value={formatAccountingMoney(summary?.totalOutstanding)}
            hint="Still owed to vendors"
            loading={payablesQuery.isLoading && !result}
          />
        </Col>
        <Col xs={24} sm={12} xl={6}>
          <StatCard
            label="Overdue"
            value={formatNumber(items.filter((item) => item.isOverdue).length)}
            hint="Overdue on this page"
            loading={payablesQuery.isLoading && !result}
          />
        </Col>
      </Row>

      <FilterBar
        searchValue={search}
        onSearchChange={handleSearchChange}
        searchPlaceholder="Search bills by number or vendor…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={
          <Space wrap>
            <Button onClick={() => openPayment(null)}>Record payment</Button>
            {newBillButton}
          </Space>
        }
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

      <DataTable<PayableItem>
        columns={columns}
        data={result?.items}
        loading={payablesQuery.isFetching}
        rowKey="id"
        size="small"
        total={total}
        page={page}
        pageSize={pageSize}
        onPageChange={handlePageChange}
        toolbar={
          <Typography.Text type="secondary">
            {total} {total === 1 ? 'bill' : 'bills'} in this filter
          </Typography.Text>
        }
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching bills"
              description="Try another status or search term."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No vendor bills yet"
              description="Record a bill for inventory purchases or expenses to track what you owe vendors."
              action={newBillButton}
            />
          )
        }
      />

      <BillDrawer open={billDrawerOpen} billId={editingBillId} onClose={closeBillDrawer} />

      <PaymentDrawer
        open={paymentDrawerOpen}
        initialDirection="out"
        initialBillId={paymentBillId}
        onClose={closePaymentDrawer}
      />
    </Flex>
  )
}
