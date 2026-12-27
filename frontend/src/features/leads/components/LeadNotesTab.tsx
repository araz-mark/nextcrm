import { CheckOutlined, DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons'
import { Avatar, Button, Flex, Input, Tooltip, Typography, theme } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { EmptyState } from '@/components/ui/EmptyState'
import { getInitials } from '@/features/leads/helpers'
import type { LeadNote } from '@/features/leads/types'
import { formatDateTime, formatRelative } from '@/lib/utils/format'

interface LeadNotesTabProps {
  notes: LeadNote[]
  onAdd: (body: string) => void
  onUpdate: (id: string, body: string) => void
  onDelete: (id: string) => void
}

/** Internal notes timeline with a composer and inline editing. */
export function LeadNotesTab({ notes, onAdd, onUpdate, onDelete }: LeadNotesTabProps) {
  const { token } = theme.useToken()
  const [composer, setComposer] = useState('')
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editBody, setEditBody] = useState('')

  const handleAdd = () => {
    const body = composer.trim()
    if (body === '') {
      return
    }
    onAdd(body)
    setComposer('')
  }

  const startEdit = (note: LeadNote) => {
    setEditingId(note.id)
    setEditBody(note.body)
  }

  const cancelEdit = () => {
    setEditingId(null)
    setEditBody('')
  }

  const saveEdit = () => {
    if (!editingId) {
      return
    }
    const body = editBody.trim()
    if (body === '') {
      return
    }
    onUpdate(editingId, body)
    cancelEdit()
  }

  return (
    <Flex vertical gap={14}>
      <Flex vertical gap={8}>
        <Input.TextArea
          rows={3}
          value={composer}
          onChange={(event) => setComposer(event.target.value)}
          placeholder="Write an internal note about this lead…"
        />
        <Flex justify="flex-end">
          <Button
            type="primary"
            icon={<PlusOutlined />}
            disabled={composer.trim() === ''}
            onClick={handleAdd}
          >
            Add note
          </Button>
        </Flex>
      </Flex>

      {notes.length === 0 ? (
        <EmptyState
          title="No notes yet"
          description="Internal notes help the team remember context between conversations."
        />
      ) : (
        <Flex vertical gap={10}>
          {notes.map((note) => {
            const isEditing = editingId === note.id
            const wasEdited = note.updatedAt !== note.createdAt

            return (
              <div
                key={note.id}
                style={{
                  padding: 12,
                  border: `1px solid ${token.colorBorderSecondary}`,
                  borderRadius: token.borderRadiusLG,
                }}
              >
                <Flex justify="space-between" align="flex-start" gap={8}>
                  <Flex align="center" gap={8}>
                    <Avatar
                      size={28}
                      style={{
                        backgroundColor: token.colorFillSecondary,
                        color: token.colorText,
                        fontSize: 11,
                        fontWeight: 600,
                      }}
                    >
                      {getInitials(note.authorName)}
                    </Avatar>
                    <Flex vertical gap={0}>
                      <Typography.Text strong style={{ fontSize: 13 }}>
                        {note.authorName ?? 'Unknown user'}
                      </Typography.Text>
                      <Tooltip title={formatDateTime(note.createdAt)}>
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                          {formatRelative(note.createdAt)}
                          {wasEdited ? ' · edited' : ''}
                        </Typography.Text>
                      </Tooltip>
                    </Flex>
                  </Flex>

                  {isEditing ? null : (
                    <Flex gap={2}>
                      <Tooltip title="Edit note">
                        <Button
                          type="text"
                          size="small"
                          icon={<EditOutlined />}
                          onClick={() => startEdit(note)}
                          aria-label="Edit note"
                        />
                      </Tooltip>
                      <ConfirmDelete
                        title="Delete this note?"
                        description="The note will be removed from this lead."
                        onConfirm={() => onDelete(note.id)}
                      >
                        <Button
                          type="text"
                          size="small"
                          danger
                          icon={<DeleteOutlined />}
                          aria-label="Delete note"
                        />
                      </ConfirmDelete>
                    </Flex>
                  )}
                </Flex>

                {isEditing ? (
                  <Flex vertical gap={8} style={{ marginTop: 10 }}>
                    <Input.TextArea
                      rows={3}
                      value={editBody}
                      onChange={(event) => setEditBody(event.target.value)}
                      autoFocus
                    />
                    <Flex justify="flex-end" gap={8}>
                      <Button size="small" onClick={cancelEdit}>
                        Cancel
                      </Button>
                      <Button
                        size="small"
                        type="primary"
                        icon={<CheckOutlined />}
                        disabled={editBody.trim() === ''}
                        onClick={saveEdit}
                      >
                        Save note
                      </Button>
                    </Flex>
                  </Flex>
                ) : (
                  <Typography.Paragraph
                    style={{ margin: '8px 0 0', whiteSpace: 'pre-wrap', fontSize: 13 }}
                  >
                    {note.body}
                  </Typography.Paragraph>
                )}
              </div>
            )
          })}
        </Flex>
      )}
    </Flex>
  )
}
