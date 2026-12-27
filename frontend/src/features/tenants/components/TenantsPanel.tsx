import { EditOutlined, PlusOutlined } from '@ant-design/icons'
import { App as AntApp, Button, Flex, Tag, Typography } from 'antd'
import type { TableProps } from 'antd'
import dayjs from 'dayjs'
import { useState } from 'react'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { StatusTag } from '@/components/ui/StatusTag'
import { PlanTag } from '@/features/tenants/components/PlanTag'
import { TenantFilters } from '@/features/tenants/components/TenantFilters'
import { TenantFormDrawer } from '@/features/tenants/components/TenantFormDrawer'
import type { TenantFormValues } from '@/features/tenants/components/TenantFormDrawer'
import { useCreateTenant, useTenants, useUpdateTenant } from '@/features/tenants/hooks'
import { subscriptionTypeLabels } from '@/features/tenants/planCatalog'
import type {
  SubscriptionPlan,
  Tenant,
  TenantListParams,
  TenantStatus,
} from '@/features/tenants/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate } from '@/lib/utils/format'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const PAGE_SIZE_DEFAULT = 10

const createDefaults: Partial<TenantFormValues> = {
  subscriptionType: 'monthly',
  subscriptionPlan: 'basic',
}

/**
 * Superadmin tenant directory. Self-contained: it owns its filters, paging and
 * create/edit drawers. Creating a tenant also provisions its first admin.
 */
export function TenantsPanel() {
  const { message } = AntApp.useApp()

  const [search, setSearch] = useState('')
  const [plan, setPlan] = useState<SubscriptionPlan | 'all'>('all')
  const [status, setStatus] = useState<TenantStatus | 'all'>('all')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(PAGE_SIZE_DEFAULT)

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<Tenant | null>(null)

  const debouncedSearch = useDebouncedValue(search)

  const params: TenantListParams = {
    page,
    pageSize,
    search: debouncedSearch || undefined,
    subscriptionPlan: plan,
    status,
  }

  const tenantsQuery = useTenants(params)
  const createMutation = useCreateTenant()
  const updateMutation = useUpdateTenant()

  const openCreate = () => {
    setEditing(null)
    setFormOpen(true)
  }

  const openEdit = (tenant: Tenant) => {
    setEditing(tenant)
    setFormOpen(true)
  }

  const closeForm = () => {
    setFormOpen(false)
    setEditing(null)
  }

  const handleSubmit = async (values: TenantFormValues) => {
    const expiresAt = values.subscriptionExpiresAt
      ? values.subscriptionExpiresAt.endOf('day').toISOString()
      : undefined

    try {
      if (editing) {
        await updateMutation.mutateAsync({
          id: editing.id,
          input: {
            name: values.name.trim(),
            email: values.email.trim(),
            phone: values.phone?.trim() || undefined,
            industry: values.industry?.trim() || undefined,
            subscriptionType: values.subscriptionType,
            subscriptionPlan: values.subscriptionPlan,
            status: values.status,
            subscriptionExpiresAt: expiresAt,
          },
        })
        message.success('Tenant updated')
      } else {
        await createMutation.mutateAsync({
          name: values.name.trim(),
          email: values.email.trim(),
          phone: values.phone?.trim() || undefined,
          industry: values.industry?.trim() || undefined,
          subscriptionType: values.subscriptionType,
          subscriptionPlan: values.subscriptionPlan,
          subscriptionExpiresAt: expiresAt,
          adminName: values.adminName?.trim() || undefined,
          adminEmail: values.adminEmail?.trim() || undefined,
          adminPassword: values.adminPassword ?? '',
        })
        message.success('Tenant created and admin account provisioned')
      }
      closeForm()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleReset = () => {
    setSearch('')
    setPlan('all')
    setStatus('all')
    setPage(1)
  }

  const columns: Columns<Tenant> = [
    {
      title: 'Tenant',
      dataIndex: 'name',
      key: 'name',
      render: (_value, record) => (
        <Flex vertical gap={2} style={{ minWidth: 240 }}>
          <Typography.Text strong>{record.name}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {record.email}
          </Typography.Text>
          {record.industry ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {record.industry}
            </Typography.Text>
          ) : null}
        </Flex>
      ),
    },
    {
      title: 'Plan',
      dataIndex: 'subscriptionPlan',
      key: 'subscriptionPlan',
      width: 120,
      render: (value: SubscriptionPlan) => <PlanTag plan={value} />,
    },
    {
      title: 'Billing',
      dataIndex: 'subscriptionType',
      key: 'subscriptionType',
      width: 110,
      render: (value: Tenant['subscriptionType']) => (
        <Tag>{subscriptionTypeLabels[value] ?? value}</Tag>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (value: string) => <StatusTag status={value} />,
    },
    {
      title: 'Expires',
      dataIndex: 'subscriptionExpiresAt',
      key: 'subscriptionExpiresAt',
      width: 150,
      render: (value: string | undefined) => (
        <Typography.Text type={value ? undefined : 'secondary'}>
          {value ? formatDate(value) : 'No expiry'}
        </Typography.Text>
      ),
    },
    {
      title: 'Created',
      dataIndex: 'createdAt',
      key: 'createdAt',
      width: 150,
      render: (value: string) => (
        <Typography.Text type="secondary">{formatDate(value)}</Typography.Text>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 110,
      align: 'right',
      render: (_value, record) => (
        <Button type="text" icon={<EditOutlined />} onClick={() => openEdit(record)}>
          Edit
        </Button>
      ),
    },
  ]

  return (
    <Flex vertical gap={16}>
      <Typography.Text type="secondary">
        Create customer organisations, assign their subscription plan, and provision the first
        tenant admin account. The admin signs in with the temporary password and can change it
        from their profile.
      </Typography.Text>

      <DataTable<Tenant>
        columns={columns}
        data={tenantsQuery.data?.items}
        loading={tenantsQuery.isFetching}
        total={tenantsQuery.data?.total}
        page={page}
        pageSize={pageSize}
        onPageChange={(nextPage, nextPageSize) => {
          setPage(nextPage)
          setPageSize(nextPageSize)
        }}
        rowKey="id"
        toolbar={
          <TenantFilters
            search={search}
            onSearchChange={(value) => {
              setSearch(value)
              setPage(1)
            }}
            plan={plan}
            onPlanChange={(value) => {
              setPlan(value)
              setPage(1)
            }}
            status={status}
            onStatusChange={(value) => {
              setStatus(value)
              setPage(1)
            }}
            onReset={handleReset}
            resetDisabled={search.length === 0 && plan === 'all' && status === 'all'}
            extra={
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                New tenant
              </Button>
            }
          />
        }
        empty={
          <EmptyState
            title="No tenants match"
            description="Adjust the filters, or create the first tenant."
            action={
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                New tenant
              </Button>
            }
          />
        }
      />

      <TenantFormDrawer
        open={formOpen}
        mode={editing ? 'edit' : 'create'}
        initialValues={
          editing
            ? {
                name: editing.name,
                email: editing.email,
                phone: editing.phone,
                industry: editing.industry,
                subscriptionType: editing.subscriptionType,
                subscriptionPlan: editing.subscriptionPlan,
                status: editing.status,
                subscriptionExpiresAt: editing.subscriptionExpiresAt
                  ? dayjs(editing.subscriptionExpiresAt)
                  : undefined,
              }
            : createDefaults
        }
        submitting={createMutation.isPending || updateMutation.isPending}
        onClose={closeForm}
        onSubmit={handleSubmit}
      />
    </Flex>
  )
}
