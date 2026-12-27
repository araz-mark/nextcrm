import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Button, Flex, Space, Typography } from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { SourceFormDrawer } from '@/features/sources/components/SourceFormDrawer'
import type { SourceFormValues } from '@/features/sources/components/SourceFormDrawer'
import { useCreateSource, useDeleteSource, useSources, useUpdateSource } from '@/features/sources/hooks'
import type { LeadSource } from '@/features/sources/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDate } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

/**
 * Tenant lead-source manager rendered inside the Settings tabs. Reads are
 * open to every member; only tenant admins see the write controls.
 */
export function SourcesPanel() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canManage = currentUser?.role === 'admin'

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<LeadSource | null>(null)

  const sourcesQuery = useSources()
  const createMutation = useCreateSource()
  const updateMutation = useUpdateSource()
  const deleteMutation = useDeleteSource()

  const sources = sourcesQuery.data ?? []
  const sourceCount = sources.length

  const openCreate = () => {
    setEditing(null)
    setFormOpen(true)
  }

  const openEdit = (source: LeadSource) => {
    setEditing(source)
    setFormOpen(true)
  }

  const closeForm = () => {
    setFormOpen(false)
    setEditing(null)
  }

  const handleSubmit = async (values: SourceFormValues) => {
    try {
      if (editing) {
        await updateMutation.mutateAsync({
          id: editing.id,
          input: { name: values.name.trim() },
        })
        message.success('Source updated')
      } else {
        await createMutation.mutateAsync({ name: values.name.trim() })
        message.success('Source added')
      }
      closeForm()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleDelete = async (source: LeadSource) => {
    try {
      await deleteMutation.mutateAsync(source.id)
      message.success('Source deleted')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<LeadSource> = [
    {
      title: 'Source',
      dataIndex: 'name',
      key: 'name',
      render: (_value, record) => (
        <Flex vertical gap={2} style={{ minWidth: 240 }}>
          <Typography.Text strong>{record.name}</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {record.slug}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Updated',
      dataIndex: 'updatedAt',
      key: 'updatedAt',
      width: 150,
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
      render: (_value, record) => (
        <Space size={0}>
          <Button type="text" icon={<EditOutlined />} onClick={() => openEdit(record)}>
            Edit
          </Button>
          <ConfirmDelete
            title={`Delete "${record.name}"?`}
            description="This removes the source from the tenant's source list."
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
        message="Lead sources show where each lead came from"
        description="Add the channels that bring leads in — for example Google, Facebook or a referral. Each tenant keeps its own list; add, rename or remove sources at any time."
      />

      {sourcesQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(sourcesQuery.error)} />
      ) : null}

      <DataTable<LeadSource>
        columns={columns}
        data={sourcesQuery.data}
        loading={sourcesQuery.isFetching}
        rowKey="id"
        toolbar={
          <Flex justify="space-between" align="center" gap={12} wrap="wrap">
            <Typography.Text type="secondary">
              {sourceCount} {sourceCount === 1 ? 'source' : 'sources'} for this tenant
            </Typography.Text>
            {canManage ? (
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                New source
              </Button>
            ) : null}
          </Flex>
        }
        empty={
          <EmptyState
            title="No sources yet"
            description="Add the first source leads can come from."
            action={
              canManage ? (
                <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                  New source
                </Button>
              ) : undefined
            }
          />
        }
      />

      {canManage ? (
        <SourceFormDrawer
          open={formOpen}
          mode={editing ? 'edit' : 'create'}
          initialValues={editing ? { name: editing.name } : undefined}
          submitting={createMutation.isPending || updateMutation.isPending}
          onClose={closeForm}
          onSubmit={handleSubmit}
        />
      ) : null}
    </Flex>
  )
}
