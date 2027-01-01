import { DeleteOutlined, EditOutlined, PlusOutlined, PrinterOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Button, Flex, Space, Tooltip, Typography } from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { useCompanyProfile } from '@/features/company-profile/hooks'
import { InvoiceDrawer } from '@/features/invoices/components/InvoiceDrawer'
import { buildPrintableFromInvoice, formatInvoiceMoney } from '@/features/invoices/helpers'
import { useDeleteInvoice, useInvoices } from '@/features/invoices/hooks'
import { printInvoice } from '@/features/invoices/print'
import type { Invoice } from '@/features/invoices/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const DEFAULT_PAGE_SIZE = 10

/**
 * Tenant invoices table with server-side search and page pagination.
 * Every member can create and edit invoices; only tenant admins can delete.
 */
export function InvoicesPanel() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canDelete = currentUser?.role === 'admin'

  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)

  const invoicesQuery = useInvoices({
    page,
    pageSize,
    q: debouncedSearch.trim() || undefined,
  })
  const profileQuery = useCompanyProfile()
  const deleteMutation = useDeleteInvoice()

  const invoices = invoicesQuery.data?.items ?? []
  const total = invoicesQuery.data?.total ?? 0
  const hasActiveFilters = search.trim() !== ''

  const handleSearchChange = (value: string) => {
    setSearch(value)
    setPage(1)
  }

  const handleReset = () => {
    setSearch('')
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
    setEditingId(null)
    setDrawerOpen(true)
  }

  const openEdit = (invoice: Invoice) => {
    setEditingId(invoice.id)
    setDrawerOpen(true)
  }

  const closeDrawer = () => {
    setDrawerOpen(false)
    setEditingId(null)
  }

  const handlePrint = (invoice: Invoice) => {
    printInvoice(buildPrintableFromInvoice(invoice, profileQuery.data))
  }

  const handleDelete = async (invoice: Invoice) => {
    try {
      await deleteMutation.mutateAsync(invoice.id)
      message.success(`Invoice ${invoice.invoiceNumber} deleted`)
      if (invoices.length === 1 && page > 1) {
        setPage(page - 1)
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<Invoice> = [
    {
      title: 'Invoice',
      dataIndex: 'invoiceNumber',
      key: 'invoiceNumber',
      width: 180,
      ellipsis: true,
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
      width: 110,
      render: (value: string) => (
        <Typography.Text type="secondary">{formatDate(value)}</Typography.Text>
      ),
    },
    {
      title: 'Due',
      dataIndex: 'dueDate',
      key: 'dueDate',
      width: 110,
      render: (value: string | null) => (
        <Typography.Text type={value ? undefined : 'secondary'}>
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
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {formatInvoiceMoney(record.total, record.currency)}
        </Typography.Text>
      ),
    },
  ]

  columns.push({
    title: '',
    key: 'actions',
    width: canDelete ? 116 : 80,
    align: 'right',
    render: (_value, record) => (
      <Space size={0}>
        <Tooltip title="Open invoice">
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            aria-label="Open invoice"
            onClick={() => openEdit(record)}
          />
        </Tooltip>
        <Tooltip title="Print / Save as PDF">
          <Button
            type="text"
            size="small"
            icon={<PrinterOutlined />}
            aria-label="Print invoice"
            onClick={() => handlePrint(record)}
          />
        </Tooltip>
        {canDelete ? (
          <ConfirmDelete
            title={`Delete ${record.invoiceNumber}?`}
            description="This permanently removes the invoice and its line items."
            onConfirm={() => handleDelete(record)}
          >
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              aria-label="Delete invoice"
              title="Delete invoice"
            />
          </ConfirmDelete>
        ) : null}
      </Space>
    ),
  })

  const newButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
      New invoice
    </Button>
  )

  return (
    <Flex vertical gap={16}>
      {invoicesQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(invoicesQuery.error)} />
      ) : null}

      <FilterBar
        searchValue={search}
        onSearchChange={handleSearchChange}
        searchPlaceholder="Search invoices by number or customer…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={newButton}
      />

      <DataTable<Invoice>
        columns={columns}
        data={invoicesQuery.data?.items}
        loading={invoicesQuery.isFetching}
        rowKey="id"
        size="small"
        scrollX={false}
        total={invoicesQuery.data?.total}
        page={page}
        pageSize={pageSize}
        onPageChange={handlePageChange}
        toolbar={
          <Typography.Text type="secondary">
            {total} {total === 1 ? 'invoice' : 'invoices'} for this tenant
          </Typography.Text>
        }
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching invoices"
              description="Try a different invoice number or customer name."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No invoices yet"
              description="Create your first invoice to start billing customers."
              action={newButton}
            />
          )
        }
      />

      <InvoiceDrawer open={drawerOpen} invoiceId={editingId} onClose={closeDrawer} />
    </Flex>
  )
}
