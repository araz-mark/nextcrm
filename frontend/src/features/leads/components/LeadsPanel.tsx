import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Button, Flex, Select, Space, Tag, Tooltip, Typography } from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { StatusTag } from '@/components/ui/StatusTag'
import { LeadFormDrawer } from '@/features/leads/components/LeadFormDrawer'
import { LEAD_ACTIVE_STATUS_META, LEAD_PRIORITY_OPTIONS } from '@/features/leads/constants'
import { useDeleteLead, useLeads } from '@/features/leads/hooks'
import type { Lead, LeadPriority } from '@/features/leads/types'
import { useSources } from '@/features/sources/hooks'
import { useStages } from '@/features/stages/hooks'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const DEFAULT_PAGE_SIZE = 10

/**
 * Tenant leads table with server-side search/filters and page pagination.
 * Every member can create and edit leads; only tenant admins can delete them.
 */
export function LeadsPanel() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canDelete = currentUser?.role === 'admin'

  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [stageFilter, setStageFilter] = useState<string | undefined>(undefined)
  const [sourceFilter, setSourceFilter] = useState<string | undefined>(undefined)
  const [priorityFilter, setPriorityFilter] = useState<LeadPriority | undefined>(undefined)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<Lead | null>(null)

  const leadsQuery = useLeads({
    page,
    pageSize,
    q: debouncedSearch.trim() || undefined,
    stageId: stageFilter,
    sourceId: sourceFilter,
    priority: priorityFilter,
  })
  const stagesQuery = useStages()
  const sourcesQuery = useSources()
  const deleteMutation = useDeleteLead()

  const stages = stagesQuery.data ?? []
  const sources = sourcesQuery.data ?? []

  const leads = leadsQuery.data?.items ?? []
  const total = leadsQuery.data?.total ?? 0

  const stageOptions = stages.map((stage) => ({ value: stage.id, label: stage.name }))
  const sourceOptions = sources.map((source) => ({ value: source.id, label: source.name }))

  const hasActiveFilters =
    search.trim() !== '' ||
    stageFilter !== undefined ||
    sourceFilter !== undefined ||
    priorityFilter !== undefined

  const handleSearchChange = (value: string) => {
    setSearch(value)
    setPage(1)
  }

  const handleStageChange = (value: string | undefined) => {
    setStageFilter(value)
    setPage(1)
  }

  const handleSourceChange = (value: string | undefined) => {
    setSourceFilter(value)
    setPage(1)
  }

  const handlePriorityChange = (value: LeadPriority | undefined) => {
    setPriorityFilter(value)
    setPage(1)
  }

  const handleReset = () => {
    setSearch('')
    setStageFilter(undefined)
    setSourceFilter(undefined)
    setPriorityFilter(undefined)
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
    setEditing(null)
    setFormOpen(true)
  }

  const openEdit = (lead: Lead) => {
    setEditing(lead)
    setFormOpen(true)
  }

  const closeForm = () => {
    setFormOpen(false)
    setEditing(null)
  }

  const handleDelete = async (lead: Lead) => {
    try {
      await deleteMutation.mutateAsync(lead.id)
      message.success('Lead deleted')
      if (leads.length === 1 && page > 1) {
        setPage(page - 1)
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<Lead> = [
    {
      title: 'Lead',
      dataIndex: 'name',
      key: 'name',
      width: 180,
      ellipsis: true,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text strong ellipsis>
            {record.name}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
            {record.phone ?? '—'}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Stage',
      dataIndex: 'stage',
      key: 'stage',
      width: 110,
      ellipsis: true,
      render: (_value, record) =>
        record.stage ? (
          <StatusTag status={record.stage.slug} label={record.stage.name} />
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Source',
      dataIndex: 'source',
      key: 'source',
      width: 110,
      ellipsis: true,
      render: (_value, record) => (
        <Typography.Text type={record.source ? undefined : 'secondary'} ellipsis>
          {record.source?.name ?? '—'}
        </Typography.Text>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'activeStatus',
      key: 'activeStatus',
      width: 85,
      render: (value: Lead['activeStatus']) => {
        const meta = LEAD_ACTIVE_STATUS_META[value]
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: 'Assigned to',
      dataIndex: 'assignee',
      key: 'assignee',
      width: 130,
      ellipsis: true,
      render: (_value, record) => (
        <Typography.Text type={record.assignee ? undefined : 'secondary'} ellipsis>
          {record.assignee ? (record.assignee.name ?? record.assignee.email) : 'Unassigned'}
        </Typography.Text>
      ),
    },
    {
      title: 'Product/Service',
      dataIndex: 'catalogItems',
      key: 'catalogItems',
      width: 150,
      ellipsis: true,
      render: (_value, record) => {
        const labels = record.catalogItems.map((item) => item.label)
        if (labels.length === 0) {
          return <Typography.Text type="secondary">—</Typography.Text>
        }
        const joined = labels.join(', ')
        return (
          <Tooltip title={joined}>
            <Typography.Text ellipsis>{joined}</Typography.Text>
          </Tooltip>
        )
      },
    },
    {
      title: 'Created',
      dataIndex: 'createdAt',
      key: 'createdAt',
      width: 110,
      render: (value: string) => (
        <Typography.Text type="secondary">{formatDate(value)}</Typography.Text>
      ),
    },
  ]

  columns.push({
    title: '',
    key: 'actions',
    width: canDelete ? 80 : 44,
    align: 'right',
    render: (_value, record) => (
      <Space size={0}>
        <Tooltip title="Edit lead">
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            aria-label="Edit lead"
            onClick={() => openEdit(record)}
          />
        </Tooltip>
        {canDelete ? (
          <ConfirmDelete
            title={`Delete "${record.name}"?`}
            description="This permanently removes the lead and its tag assignments."
            onConfirm={() => handleDelete(record)}
          >
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              aria-label="Delete lead"
              title="Delete lead"
            />
          </ConfirmDelete>
        ) : null}
      </Space>
    ),
  })

  const addButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
      Add lead
    </Button>
  )

  return (
    <Flex vertical gap={16}>
      {leadsQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(leadsQuery.error)} />
      ) : null}

      <FilterBar
        searchValue={search}
        onSearchChange={handleSearchChange}
        searchPlaceholder="Search leads by name, email, phone or company…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={addButton}
      >
        <Select
          value={stageFilter}
          allowClear
          placeholder="All stages"
          style={{ width: 160 }}
          options={stageOptions}
          onChange={handleStageChange}
        />
        <Select
          value={sourceFilter}
          allowClear
          placeholder="All sources"
          style={{ width: 160 }}
          options={sourceOptions}
          onChange={handleSourceChange}
        />
        <Select
          value={priorityFilter}
          allowClear
          placeholder="All priorities"
          style={{ width: 150 }}
          options={LEAD_PRIORITY_OPTIONS}
          onChange={handlePriorityChange}
        />
      </FilterBar>

      <DataTable<Lead>
        columns={columns}
        data={leadsQuery.data?.items}
        loading={leadsQuery.isFetching}
        rowKey="id"
        size="small"
        scrollX={false}
        total={leadsQuery.data?.total}
        page={page}
        pageSize={pageSize}
        onPageChange={handlePageChange}
        toolbar={
          <Typography.Text type="secondary">
            {total} {total === 1 ? 'lead' : 'leads'} for this tenant
          </Typography.Text>
        }
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching leads"
              description="Try a different search term or clear the filters."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No leads yet"
              description="Add your first lead to start working your pipeline."
              action={addButton}
            />
          )
        }
      />

      <LeadFormDrawer
        open={formOpen}
        mode={editing ? 'edit' : 'create'}
        leadId={editing?.id ?? null}
        onClose={closeForm}
      />
    </Flex>
  )
}
