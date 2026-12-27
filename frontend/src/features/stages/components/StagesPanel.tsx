import {
  DeleteOutlined,
  EditOutlined,
  LockOutlined,
  PlusOutlined,
  ArrowDownOutlined,
  ArrowUpOutlined,
} from '@ant-design/icons'
import { Alert, App as AntApp, Button, Flex, Space, Tag, Tooltip, Typography } from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { StageFormDrawer } from '@/features/stages/components/StageFormDrawer'
import type { StageFormValues } from '@/features/stages/components/StageFormDrawer'
import { useCreateStage, useDeleteStage, useStages, useUpdateStage } from '@/features/stages/hooks'
import type { LeadStage } from '@/features/stages/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDate } from '@/lib/utils/format'
import { useAuthStore } from '@/store/authStore'

type Columns<T> = NonNullable<TableProps<T>['columns']>

/** New additions slot in just before Won while it is last, otherwise at the end. */
function defaultCreatePosition(stages: LeadStage[]): number {
  const last = stages[stages.length - 1]
  if (last && last.slug === 'won') {
    return last.position
  }
  return stages.length + 1
}

/**
 * Tenant lead-pipeline manager rendered inside the Settings tabs. Reads are
 * open to every member; only tenant admins see the write controls.
 */
export function StagesPanel() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canManage = currentUser?.role === 'admin'

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<LeadStage | null>(null)
  const [moving, setMoving] = useState<{ id: string; direction: -1 | 1 } | null>(null)

  const stagesQuery = useStages()
  const createMutation = useCreateStage()
  const updateMutation = useUpdateStage()
  const deleteMutation = useDeleteStage()

  const stages = stagesQuery.data ?? []
  const stageCount = stages.length

  const openCreate = () => {
    setEditing(null)
    setFormOpen(true)
  }

  const openEdit = (stage: LeadStage) => {
    setEditing(stage)
    setFormOpen(true)
  }

  const closeForm = () => {
    setFormOpen(false)
    setEditing(null)
  }

  const handleSubmit = async (values: StageFormValues) => {
    try {
      if (editing) {
        await updateMutation.mutateAsync({
          id: editing.id,
          input: { name: values.name.trim(), position: values.position },
        })
        message.success('Stage updated')
      } else {
        await createMutation.mutateAsync({
          name: values.name.trim(),
          position: values.position,
        })
        message.success('Stage added')
      }
      closeForm()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleMove = async (stage: LeadStage, direction: -1 | 1) => {
    const nextPosition = stage.position + direction
    if (nextPosition < 1 || nextPosition > stageCount) {
      return
    }

    setMoving({ id: stage.id, direction })
    try {
      await updateMutation.mutateAsync({ id: stage.id, input: { position: nextPosition } })
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setMoving(null)
    }
  }

  const handleDelete = async (stage: LeadStage) => {
    try {
      await deleteMutation.mutateAsync(stage.id)
      message.success('Stage deleted')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<LeadStage> = [
    {
      title: 'Order',
      dataIndex: 'position',
      key: 'position',
      width: 130,
      render: (_value, record) => (
        <Flex align="center" gap={6}>
          <Typography.Text strong style={{ minWidth: 20, textAlign: 'center' }}>
            {record.position}
          </Typography.Text>
          {canManage ? (
            <Space size={0}>
              <Button
                type="text"
                size="small"
                aria-label={`Move ${record.name} up`}
                icon={<ArrowUpOutlined />}
                disabled={moving !== null || record.position <= 1}
                loading={moving?.id === record.id && moving.direction === -1}
                onClick={() => void handleMove(record, -1)}
              />
              <Button
                type="text"
                size="small"
                aria-label={`Move ${record.name} down`}
                icon={<ArrowDownOutlined />}
                disabled={moving !== null || record.position >= stageCount}
                loading={moving?.id === record.id && moving.direction === 1}
                onClick={() => void handleMove(record, 1)}
              />
            </Space>
          ) : null}
        </Flex>
      ),
    },
    {
      title: 'Stage',
      dataIndex: 'name',
      key: 'name',
      render: (_value, record) => (
        <Flex vertical gap={2} style={{ minWidth: 240 }}>
          <Space size={8}>
            <Typography.Text strong>{record.name}</Typography.Text>
            {record.isBuiltin ? <Tag color="processing">Built-in</Tag> : null}
          </Space>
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
      render: (_value, record) =>
        record.isBuiltin ? (
          <Tooltip title="Built-in stages cannot be renamed or deleted. Use the arrows to change their order.">
            <Button type="text" icon={<LockOutlined />} disabled>
              Locked
            </Button>
          </Tooltip>
        ) : (
          <Space size={0}>
            <Button type="text" icon={<EditOutlined />} onClick={() => openEdit(record)}>
              Edit
            </Button>
            <ConfirmDelete
              title={`Delete "${record.name}"?`}
              description="This removes the stage from the pipeline and closes the gap in the order."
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
        message="Leads move through these stages in order"
        description="Each tenant has its own pipeline. New and Won are built in — their order can change, but they cannot be renamed or deleted. Add, rename, reorder or remove your own stages at any time."
      />

      {stagesQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(stagesQuery.error)} />
      ) : null}

      <DataTable<LeadStage>
        columns={columns}
        data={stagesQuery.data}
        loading={stagesQuery.isFetching}
        rowKey="id"
        toolbar={
          <Flex justify="space-between" align="center" gap={12} wrap="wrap">
            <Typography.Text type="secondary">
              {stageCount} {stageCount === 1 ? 'stage' : 'stages'} in this pipeline
            </Typography.Text>
            {canManage ? (
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                New stage
              </Button>
            ) : null}
          </Flex>
        }
        empty={
          <EmptyState
            title="No stages yet"
            description="Add the first stage in your lead pipeline."
            action={
              canManage ? (
                <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
                  New stage
                </Button>
              ) : undefined
            }
          />
        }
      />

      {canManage ? (
        <StageFormDrawer
          open={formOpen}
          mode={editing ? 'edit' : 'create'}
          initialValues={
            editing
              ? { name: editing.name, position: editing.position }
              : { position: defaultCreatePosition(stages) }
          }
          maxPosition={editing ? stageCount : stageCount + 1}
          submitting={createMutation.isPending || updateMutation.isPending}
          onClose={closeForm}
          onSubmit={handleSubmit}
        />
      ) : null}
    </Flex>
  )
}
