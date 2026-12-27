import {
  DeleteOutlined,
  EditOutlined,
  FolderOutlined,
  PlusOutlined,
  ShoppingOutlined,
  ToolOutlined,
} from '@ant-design/icons'
import { Alert, App as AntApp, Button, Dropdown, Flex, Segmented, Select, Space, Tag, Typography } from 'antd'
import type { MenuProps, TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { StatusTag } from '@/components/ui/StatusTag'
import { CategoryManagerDrawer } from '@/features/catalog/components/CategoryManagerDrawer'
import { ItemFormDrawer } from '@/features/catalog/components/ItemFormDrawer'
import { ITEM_STATUS_OPTIONS } from '@/features/catalog/constants'
import {
  buildCategoryRows,
  categorySelectOptions,
  formatPriceRange,
  itemTypeLabel,
} from '@/features/catalog/helpers'
import {
  useCatalogCategories,
  useCatalogItems,
  useDeleteCatalogItem,
} from '@/features/catalog/hooks'
import type {
  CatalogItemStatus,
  CatalogItemSummary,
  CatalogItemType,
} from '@/features/catalog/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

type TypeFilter = 'all' | CatalogItemType
type StatusFilter = 'all' | CatalogItemStatus

const TYPE_FILTER_OPTIONS: { value: TypeFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'product', label: 'Products' },
  { value: 'service', label: 'Services' },
]

const STATUS_FILTER_OPTIONS: { value: StatusFilter; label: string }[] = [
  { value: 'all', label: 'All statuses' },
  ...ITEM_STATUS_OPTIONS,
]

const DEFAULT_PAGE_SIZE = 10

/**
 * Products & Services tab in Settings. Lists catalog items with server-side
 * filters and cursor pagination; admins can add products/services, edit the
 * full aggregate and delete items. Every member can browse and view categories.
 */
export function CatalogPanel() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canManage = currentUser?.role === 'admin'

  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [typeFilter, setTypeFilter] = useState<TypeFilter>('all')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [cursorStack, setCursorStack] = useState<Array<string | undefined>>([])

  const [categoryManagerOpen, setCategoryManagerOpen] = useState(false)
  const [formOpen, setFormOpen] = useState(false)
  const [formMode, setFormMode] = useState<'create' | 'edit'>('create')
  const [formType, setFormType] = useState<CatalogItemType>('product')
  const [editingId, setEditingId] = useState<string | null>(null)

  const resetPaging = () => {
    setPage(1)
    setCursorStack([])
  }

  const handleSearchChange = (value: string) => {
    setSearch(value)
    resetPaging()
  }

  const handleTypeChange = (value: TypeFilter) => {
    setTypeFilter(value)
    resetPaging()
  }

  const handleStatusChange = (value: StatusFilter) => {
    setStatusFilter(value)
    resetPaging()
  }

  const handleCategoryChange = (value: string) => {
    setCategoryFilter(value)
    resetPaging()
  }

  const hasActiveFilters =
    search.trim() !== '' ||
    typeFilter !== 'all' ||
    statusFilter !== 'all' ||
    categoryFilter !== ''

  const handleReset = () => {
    setSearch('')
    setTypeFilter('all')
    setStatusFilter('all')
    setCategoryFilter('')
    resetPaging()
  }

  const cursor = cursorStack[page - 1]
  const itemsQuery = useCatalogItems({
    itemType: typeFilter === 'all' ? undefined : typeFilter,
    status: statusFilter === 'all' ? undefined : statusFilter,
    categoryId: categoryFilter || undefined,
    q: debouncedSearch.trim() || undefined,
    // The list endpoint hides archived rows unless include_archived is set, so
    // the "Archived" filter opts in explicitly.
    includeArchived: statusFilter === 'archived' ? true : undefined,
    cursor,
    limit: pageSize,
  })
  const categoriesQuery = useCatalogCategories()
  const deleteMutation = useDeleteCatalogItem()

  const items = itemsQuery.data?.items ?? []
  const nextCursor = itemsQuery.data?.nextCursor ?? null
  const hasMore = Boolean(nextCursor)
  const offset = (page - 1) * pageSize
  const total = offset + items.length + (hasMore ? 1 : 0)

  const categories = categoriesQuery.data ?? []
  const categoryRows = buildCategoryRows(categories)
  const categoryPathById = new Map(categoryRows.map((row) => [row.category.id, row.pathLabel]))
  const categoryOptions = categorySelectOptions(categories, { includeUnassigned: true })

  const handlePageChange = (nextPage: number, nextPageSize: number) => {
    if (nextPageSize !== pageSize) {
      setPageSize(nextPageSize)
      resetPaging()
      return
    }
    if (nextPage > page) {
      if (!nextCursor) {
        return
      }
      setCursorStack((previous) => {
        const next = previous.slice(0, page)
        next[page] = nextCursor
        return next
      })
      setPage(nextPage)
      return
    }
    setPage(nextPage)
  }

  const openCreate = (type: CatalogItemType) => {
    setFormMode('create')
    setFormType(type)
    setEditingId(null)
    setFormOpen(true)
  }

  const openEdit = (item: CatalogItemSummary) => {
    setFormMode('edit')
    setFormType(item.itemType)
    setEditingId(item.id)
    setFormOpen(true)
  }

  const closeForm = () => {
    setFormOpen(false)
    setEditingId(null)
  }

  const handleDelete = async (item: CatalogItemSummary) => {
    try {
      await deleteMutation.mutateAsync(item.id)
      message.success(`${itemTypeLabel(item.itemType)} deleted`)
      if (items.length === 1 && page > 1) {
        setCursorStack((previous) => previous.slice(0, page - 1))
        setPage(page - 1)
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const createMenu: MenuProps = {
    items: [
      { key: 'product', icon: <ShoppingOutlined />, label: 'Add product' },
      { key: 'service', icon: <ToolOutlined />, label: 'Add service' },
    ],
    onClick: ({ key }) => openCreate(key === 'service' ? 'service' : 'product'),
  }

  const addButton = canManage ? (
    <Dropdown menu={createMenu} trigger={['click']}>
      <Button type="primary" icon={<PlusOutlined />}>
        Add Product / Service
      </Button>
    </Dropdown>
  ) : null

  const columns: Columns<CatalogItemSummary> = [
    {
      title: 'Item',
      dataIndex: 'name',
      key: 'name',
      render: (_value, record) => (
        <Flex vertical gap={2} style={{ minWidth: 220 }}>
          <Flex gap={6} align="center" wrap="wrap">
            <Typography.Text strong>{record.name}</Typography.Text>
            {record.isFeatured ? <Tag color="gold">Featured</Tag> : null}
          </Flex>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {record.brand ? `${record.brand} · ` : ''}
            {record.slug}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Type',
      dataIndex: 'itemType',
      key: 'itemType',
      width: 110,
      render: (value: CatalogItemType) => (
        <Tag color={value === 'service' ? 'purple' : 'blue'}>{itemTypeLabel(value)}</Tag>
      ),
    },
    {
      title: 'Category',
      dataIndex: 'categoryId',
      key: 'categoryId',
      width: 190,
      render: (value: string | null) => (
        <Typography.Text type={value ? undefined : 'secondary'}>
          {value ? (categoryPathById.get(value) ?? '—') : 'Uncategorised'}
        </Typography.Text>
      ),
    },
    {
      title: 'Price',
      dataIndex: 'priceMin',
      key: 'price',
      width: 200,
      render: (_value, record) => (
        <Flex vertical gap={2}>
          <Typography.Text strong>
            {formatPriceRange(record.priceMin, record.priceMax, record.currency)}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {record.variantCount} {record.variantCount === 1 ? 'variant' : 'variants'}
            {record.hasDiscount ? ' · Discount' : ''}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (value: CatalogItemStatus) => <StatusTag status={value} />,
    },
    {
      title: 'Updated',
      dataIndex: 'updatedAt',
      key: 'updatedAt',
      width: 140,
      render: (value: string) => (
        <Typography.Text type="secondary">{formatDate(value)}</Typography.Text>
      ),
    },
  ]

  if (canManage) {
    columns.push({
      title: '',
      key: 'actions',
      width: 190,
      align: 'right',
      fixed: 'right',
      render: (_value, record) => (
        <Space size={0}>
          <Button type="text" icon={<EditOutlined />} onClick={() => openEdit(record)}>
            Edit
          </Button>
          <ConfirmDelete
            title={`Delete "${record.name}"?`}
            description="This permanently removes the item with its variants, images and modifier groups."
            onConfirm={() => handleDelete(record)}
          >
            <Button type="text" danger icon={<DeleteOutlined />}>
              Delete
            </Button>
          </ConfirmDelete>
        </Space>
      ),
    })
  }

  return (
    <Flex vertical gap={16}>
      <Alert
        type="info"
        showIcon
        message="Products & Services catalog"
        description="Create products and services with variants, pricing, images, modifier groups, booking details and industry attributes. Drafts stay hidden; archive old items instead of deleting them when you may need them again."
      />

      {itemsQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(itemsQuery.error)} />
      ) : null}

      <FilterBar
        searchValue={search}
        onSearchChange={handleSearchChange}
        searchPlaceholder="Search products and services…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={
          <Flex gap={8} wrap="wrap" align="center">
            <Button icon={<FolderOutlined />} onClick={() => setCategoryManagerOpen(true)}>
              Categories
            </Button>
            {addButton}
          </Flex>
        }
      >
        <Segmented
          value={typeFilter}
          options={TYPE_FILTER_OPTIONS}
          onChange={(value) => handleTypeChange(value as TypeFilter)}
        />
        <Select
          value={statusFilter}
          options={STATUS_FILTER_OPTIONS}
          style={{ width: 150 }}
          onChange={(value: string) => handleStatusChange(value as StatusFilter)}
        />
        <Select
          value={categoryFilter}
          options={categoryOptions}
          style={{ width: 210 }}
          onChange={(value: string) => handleCategoryChange(value)}
        />
      </FilterBar>

      <DataTable<CatalogItemSummary>
        columns={columns}
        data={itemsQuery.data ? items : undefined}
        loading={itemsQuery.isFetching}
        rowKey="id"
        total={total}
        page={page}
        pageSize={pageSize}
        onPageChange={handlePageChange}
        toolbar={
          <Typography.Text type="secondary">
            {items.length === 0
              ? 'No items to show'
              : `Showing ${offset + 1}–${offset + items.length}${hasMore ? '+' : ''}`}
          </Typography.Text>
        }
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching items"
              description="Try a different search term or clear the filters."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No products or services yet"
              description="Add your first product or service to start building the catalog."
              action={addButton}
            />
          )
        }
      />

      <CategoryManagerDrawer
        open={categoryManagerOpen}
        onClose={() => setCategoryManagerOpen(false)}
      />

      {canManage ? (
        <ItemFormDrawer
          open={formOpen}
          mode={formMode}
          itemType={formType}
          itemId={editingId}
          onClose={closeForm}
        />
      ) : null}
    </Flex>
  )
}
