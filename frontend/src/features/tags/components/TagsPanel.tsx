import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Button, Flex, Space, Typography } from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { TagFormDrawer } from '@/features/tags/components/TagFormDrawer'
import type { TagFormValues } from '@/features/tags/components/TagFormDrawer'
import { useCreateTag, useDeleteTag, useTags, useUpdateTag } from '@/features/tags/hooks'
import type { LeadTag } from '@/features/tags/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDate } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

/**
 * Tenant lead-tag manager rendered inside the Settings tabs. Reads are open to
 * every member; only tenant admins see the write controls.
 */
export function TagsPanel() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canManage = currentUser?.role === 'admin'

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<LeadTag | null>(null)

  const tagsQuery = useTags()
  const createMutation = useCreateTag()
  const updateMutation = useUpdateTag()
  const deleteMutation = useDeleteTag()

  const tags = tagsQuery.data ?? []
  const tagCount = tags.length

  const openCreate = () => {
    setEditing(null)
    setFormOpen(true)
  }

  const openEdit = (tag: LeadTag) => {
    setEditing(tag)
    setFormOpen(true)
  }

  const closeForm = () => {
    setFormOpen(false)
    setEditing(null)
  }

  const handleSubmit = async (values: TagFormValues) => {
    try {
      if (editing) {
        await updateMutation.mutateAsync({
          id: editing.id,
          input: { name: values.name.trim() },
        })
        message.success('Tag updated')
      } else {
        await createMutation.mutateAsync({ name: values.name.trim() })
        message.success('Tag added')
      }
      closeForm()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleDelete = async (tag: LeadTag) => {
    try {
      await deleteMutation.mutateAsync(tag.id)
      message.success('Tag deleted')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<LeadTag> = [
    {
      title: 'Tag',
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
            description="This removes the tag from the tenant's tag list."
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
        message="Tags let you label and filter leads"
        description="Add labels such as VIP, hot lead or follow-up. Each tenant keeps its own list; add, rename or remove tags at any time."
      />

      {tagsQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(tagsQuery.error)} />
      ) : null}

      <DataTable<LeadTag>
        columns={columns}
        data={tagsQuery.data}
        loading={tagsQuery.isFetching}
        rowKey="id"
        toolbar={
          <Flex justify="space-between" align="center" gap={12} wrap="wrap">
            <Typography.Text type="secondary">
              {tagCount} {tagCount === 1 ? 'tag' : 'tags'} for this tenant
            </Typography.Text>
            {canManage ? (
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                New tag
              </Button>
            ) : null}
          </Flex>
        }
        empty={
          <EmptyState
            title="No tags yet"
            description="Add the first tag to label your leads."
            action={
              canManage ? (
                <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                  New tag
                </Button>
              ) : undefined
            }
          />
        }
      />

      {canManage ? (
        <TagFormDrawer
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
