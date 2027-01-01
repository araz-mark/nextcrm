import { CloseOutlined, FileTextOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Button, Drawer, Flex, Form, Spin, Tabs, Tag, Typography } from 'antd'
import dayjs from 'dayjs'
import { useEffect, useMemo, useState } from 'react'
import { InvoiceDrawer } from '@/features/invoices/components/InvoiceDrawer'
import { LeadConversationsTab } from '@/features/leads/components/LeadConversationsTab'
import { LeadDocumentsTab } from '@/features/leads/components/LeadDocumentsTab'
import { LeadGeneralTab } from '@/features/leads/components/LeadGeneralTab'
import { LeadHistoryTab } from '@/features/leads/components/LeadHistoryTab'
import { LeadNotesTab } from '@/features/leads/components/LeadNotesTab'
import {
  cleanOptionalText,
  leadDetailToFormSeed,
  parseCatalogSelection,
  sortEventsNewestFirst,
  stageTagColor,
} from '@/features/leads/helpers'
import {
  useCreateLead,
  useDeleteLeadDocument,
  useLeadDetail,
  useLeadDocuments,
  useLeadEvents,
  useLeadFormOptions,
  useUpdateLead,
  useUploadLeadDocument,
} from '@/features/leads/hooks'
import { createLeadEvent } from '@/features/leads/mock'
import type {
  CreateLeadInput,
  LeadDocumentType,
  LeadEvent,
  LeadFormOptions,
  LeadFormSeed,
  LeadGeneralValues,
  LeadNote,
} from '@/features/leads/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useAuthStore } from '@/store/authStore'

let localIdCounter = 0

function nextLocalId(prefix: string): string {
  localIdCounter += 1
  return `${prefix}_local_${Date.now().toString(36)}_${localIdCounter}`
}

function createEmptySeed(): LeadFormSeed {
  return {
    id: '',
    name: '',
    email: null,
    phone: null,
    city: null,
    address: null,
    sourceId: null,
    stageId: null,
    priority: 'medium',
    activeStatus: 'open',
    followupAt: null,
    initialNotes: null,
    tagIds: [],
    ownerId: null,
    followerIds: [],
    catalogSelections: [],
    wonAt: null,
    closedAt: null,
    createdAt: '',
    updatedAt: '',
  }
}

function toFormValues(seed: LeadFormSeed): LeadGeneralValues {
  return {
    name: seed.name,
    email: seed.email ?? undefined,
    phone: seed.phone ?? undefined,
    city: seed.city ?? undefined,
    address: seed.address ?? undefined,
    sourceId: seed.sourceId ?? undefined,
    stageId: seed.stageId ?? undefined,
    priority: seed.priority,
    activeStatus: seed.activeStatus,
    followupAt: seed.followupAt ? dayjs(seed.followupAt) : null,
    tagIds: [...seed.tagIds],
    initialNotes: seed.initialNotes ?? undefined,
    ownerId: seed.ownerId ?? undefined,
    followerIds: [...seed.followerIds],
    catalogSelections: [...seed.catalogSelections],
  }
}

/** Default stage for a new lead once tenant options arrive: `new`, else first in pipeline. */
function preferredDefaultStageId(options: LeadFormOptions | undefined): string | null {
  if (!options || options.stages.length === 0) {
    return null
  }
  const preferred =
    options.stages.find((stage) => stage.slug.toLowerCase() === 'new') ?? options.stages[0]
  return preferred?.id ?? null
}

interface LeadFormDrawerProps {
  open: boolean
  mode: 'create' | 'edit'
  /** Lead id when editing; `null` starts a blank draft. */
  leadId?: string | null
  onClose: () => void
}

/**
 * Create/edit drawer for a lead.
 *
 * The General tab is backed by the leads service: tenant dropdown options come
 * from `GET /leads/form-options` and edit mode loads `GET /leads/{id}`. Save
 * issues `POST /leads` or `PATCH /leads/{id}`. History reads
 * `GET /leads/{id}/events`; the Documents tab lists, uploads and removes files
 * through `GET/POST/DELETE /leads/{id}/documents`. Notes remain a session-only
 * placeholder until their endpoints exist.
 */
export function LeadFormDrawer({ open, mode, leadId = null, onClose }: LeadFormDrawerProps) {
  if (!open) {
    return null
  }
  return (
    <LeadEditor key={`${mode}-${leadId ?? 'new'}`} mode={mode} leadId={leadId} onClose={onClose} />
  )
}

interface LeadEditorProps {
  mode: 'create' | 'edit'
  leadId: string | null
  onClose: () => void
}

function LeadEditor({ mode, leadId, onClose }: LeadEditorProps) {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const isEdit = mode === 'edit'
  const activeLeadId = isEdit ? leadId : null

  const [form] = Form.useForm<LeadGeneralValues>()
  const formOptionsQuery = useLeadFormOptions()
  const detailQuery = useLeadDetail(activeLeadId)
  const eventsQuery = useLeadEvents(activeLeadId)
  const documentsQuery = useLeadDocuments(activeLeadId)
  const createMutation = useCreateLead()
  const updateMutation = useUpdateLead()
  const uploadDocumentMutation = useUploadLeadDocument()
  const deleteDocumentMutation = useDeleteLeadDocument()

  const options = formOptionsQuery.data
  const detail = detailQuery.data
  const documents = documentsQuery.data ?? []

  const seed = useMemo<LeadFormSeed | null>(() => {
    if (!activeLeadId) {
      return createEmptySeed()
    }
    return detail ? leadDetailToFormSeed(detail) : null
  }, [activeLeadId, detail])
  const initialValues = useMemo(() => (seed ? toFormValues(seed) : null), [seed])

  const [activeTab, setActiveTab] = useState('general')
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [notes, setNotes] = useState<LeadNote[]>([])
  const [localEvents, setLocalEvents] = useState<LeadEvent[]>([])
  const [invoiceOpen, setInvoiceOpen] = useState(false)

  const draftLeadId = activeLeadId ?? 'draft'
  const currentUserId = currentUser?.id || 'local'
  const currentUserName = currentUser?.name || 'You'

  // New leads start on the tenant's New stage once the options arrive.
  useEffect(() => {
    if (isEdit || !options || options.stages.length === 0) {
      return
    }
    if (form.getFieldValue('stageId')) {
      return
    }
    const defaultStageId = preferredDefaultStageId(options)
    if (defaultStageId) {
      form.setFieldsValue({ stageId: defaultStageId })
    }
  }, [form, isEdit, options])

  // Keep the form in sync with webhook-driven lead updates while untouched.
  useEffect(() => {
    if (!isEdit || !initialValues || dirty) {
      return
    }
    form.setFieldsValue(initialValues)
  }, [dirty, form, initialValues, isEdit])

  const watchedName = Form.useWatch('name', form)
  const watchedStageId = Form.useWatch('stageId', form)
  const activeStageId = watchedStageId ?? initialValues?.stageId ?? null
  const stage = useMemo(() => {
    const fromOptions = options?.stages.find((entry) => entry.id === activeStageId)
    if (fromOptions) {
      return fromOptions
    }
    const fromDetail = detail?.stage
    return fromDetail && fromDetail.id === activeStageId ? fromDetail : undefined
  }, [activeStageId, detail?.stage, options?.stages])
  const displayName =
    (watchedName ?? initialValues?.name ?? '').trim() || (isEdit ? 'Untitled lead' : 'New lead')

  const events = useMemo(
    () => sortEventsNewestFirst([...localEvents, ...(eventsQuery.data?.items ?? [])]),
    [eventsQuery.data?.items, localEvents],
  )

  const appendLocalEvent = (event: LeadEvent) => {
    setLocalEvents((previous) => sortEventsNewestFirst([event, ...previous]))
  }

  const handleValuesChange = (changed: Partial<LeadGeneralValues>, all: LeadGeneralValues) => {
    setDirty(true)
    if (changed.ownerId !== undefined) {
      const ownerId = all.ownerId
      const followers = all.followerIds ?? []
      if (ownerId && followers.includes(ownerId)) {
        form.setFieldsValue({ followerIds: followers.filter((id) => id !== ownerId) })
      }
    }
  }

  const handleReset = () => {
    form.resetFields()
    if (!isEdit) {
      const defaultStageId = preferredDefaultStageId(options)
      if (defaultStageId) {
        form.setFieldsValue({ stageId: defaultStageId })
      }
    }
    setNotes([])
    setLocalEvents([])
    setDirty(false)
  }

  const handleAddNote = (body: string) => {
    const trimmed = body.trim()
    if (trimmed === '') {
      return
    }
    const now = new Date().toISOString()
    const note: LeadNote = {
      id: nextLocalId('note'),
      leadId: draftLeadId,
      body: trimmed,
      authorId: currentUserId,
      authorName: currentUserName,
      createdAt: now,
      updatedAt: now,
    }
    setNotes((previous) => [note, ...previous])
    appendLocalEvent(
      createLeadEvent({
        leadId: draftLeadId,
        eventType: 'note.added',
        eventSource: 'crm',
        actorId: currentUserId,
        actorName: currentUserName,
        description: 'Internal note added',
        payload: { note_id: note.id },
        occurredAt: now,
      }),
    )
    setDirty(true)
  }

  const handleUpdateNote = (id: string, body: string) => {
    const trimmed = body.trim()
    if (trimmed === '') {
      return
    }
    const now = new Date().toISOString()
    setNotes((previous) =>
      previous.map((note) => (note.id === id ? { ...note, body: trimmed, updatedAt: now } : note)),
    )
    appendLocalEvent(
      createLeadEvent({
        leadId: draftLeadId,
        eventType: 'note.updated',
        eventSource: 'crm',
        actorId: currentUserId,
        actorName: currentUserName,
        description: 'Internal note updated',
        payload: { note_id: id },
        occurredAt: now,
      }),
    )
    setDirty(true)
  }

  const handleDeleteNote = (id: string) => {
    const now = new Date().toISOString()
    setNotes((previous) => previous.filter((note) => note.id !== id))
    appendLocalEvent(
      createLeadEvent({
        leadId: draftLeadId,
        eventType: 'note.deleted',
        eventSource: 'crm',
        actorId: currentUserId,
        actorName: currentUserName,
        description: 'Internal note deleted',
        payload: { note_id: id },
        occurredAt: now,
      }),
    )
    setDirty(true)
  }

  const handleUploadDocument = async (file: File, documentType: LeadDocumentType) => {
    if (!activeLeadId) {
      message.warning('Save this lead before uploading documents')
      return
    }
    try {
      await uploadDocumentMutation.mutateAsync({
        leadId: activeLeadId,
        file,
        documentType,
        title: file.name.replace(/\.[^.]+$/, '') || file.name,
      })
      message.success(`${file.name} uploaded`)
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleDeleteDocument = async (id: string) => {
    if (!activeLeadId) {
      return
    }
    try {
      await deleteDocumentMutation.mutateAsync({ leadId: activeLeadId, documentId: id })
      message.success('Document removed')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleFinish = async (values: LeadGeneralValues) => {
    setSaving(true)
    try {
      const catalogItems = (values.catalogSelections ?? [])
        .map(parseCatalogSelection)
        .filter((selection): selection is NonNullable<typeof selection> => selection !== null)
        .map((selection) => ({
          itemId: selection.itemId,
          variantId: selection.variantId,
        }))

      const payload: CreateLeadInput = {
        name: values.name.trim(),
        email: cleanOptionalText(values.email),
        phone: cleanOptionalText(values.phone),
        city: cleanOptionalText(values.city),
        address: cleanOptionalText(values.address),
        sourceId: values.sourceId ?? null,
        stageId: values.stageId ?? null,
        priority: values.priority,
        activeStatus: values.activeStatus,
        followupAt: values.followupAt ? values.followupAt.toISOString() : null,
        initialNotes: cleanOptionalText(values.initialNotes),
        tagIds: values.tagIds ?? [],
        ownerId: values.ownerId ?? null,
        followerIds: values.followerIds ?? [],
        catalogItems,
      }

      if (activeLeadId) {
        await updateMutation.mutateAsync({ id: activeLeadId, input: payload })
        message.success('Lead saved')
      } else {
        await createMutation.mutateAsync(payload)
        message.success('Lead created')
      }
      setDirty(false)
      onClose()
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setSaving(false)
    }
  }

  const detailLoading = Boolean(activeLeadId) && !detail && detailQuery.isLoading
  const detailError =
    activeLeadId && detailQuery.isError ? getErrorMessage(detailQuery.error) : null
  const ready = Boolean(initialValues && seed) && !detailError

  const tabItems =
    initialValues && seed
      ? [
          {
            key: 'general',
            label: 'General',
            children: (
              <LeadGeneralTab
                form={form}
                initialValues={initialValues}
                seed={seed}
                isEdit={isEdit}
                attribution={detail?.attribution ?? null}
                options={options}
                optionsLoading={formOptionsQuery.isLoading}
                optionsError={
                  formOptionsQuery.isError ? getErrorMessage(formOptionsQuery.error) : null
                }
              />
            ),
          },
          ...(activeLeadId
            ? [
                {
                  key: 'conversations',
                  label: 'Conversations',
                  children: (
                    <LeadConversationsTab
                      leadId={activeLeadId}
                      leadName={detail?.name ?? displayName}
                    />
                  ),
                },
              ]
            : []),
          {
            key: 'notes',
            label: notes.length > 0 ? `Notes (${notes.length})` : 'Notes',
            children: (
              <LeadNotesTab
                notes={notes}
                onAdd={handleAddNote}
                onUpdate={handleUpdateNote}
                onDelete={handleDeleteNote}
              />
            ),
          },
          {
            key: 'documents',
            label: documents.length > 0 ? `Documents (${documents.length})` : 'Documents',
            children: (
              <LeadDocumentsTab
                leadId={activeLeadId}
                leadName={detail?.name ?? displayName}
                leadPhone={detail?.phone ?? null}
                documents={documents}
                loading={Boolean(activeLeadId) && documentsQuery.isLoading}
                uploading={uploadDocumentMutation.isPending}
                deletingId={
                  deleteDocumentMutation.isPending
                    ? (deleteDocumentMutation.variables?.documentId ?? null)
                    : null
                }
                onUpload={(file, documentType) => void handleUploadDocument(file, documentType)}
                onDelete={(id) => void handleDeleteDocument(id)}
              />
            ),
          },
          {
            key: 'history',
            label: events.length > 0 ? `History (${events.length})` : 'History',
            children: <LeadHistoryTab events={events} />,
          },
        ]
      : []

  const footerStatus = dirty
    ? 'Unsaved changes'
    : isEdit
      ? 'Everything is saved'
      : 'New lead — not saved yet'

  return (
    <>
      <Drawer
        open
        width={780}
        destroyOnHidden
        closable={false}
        maskClosable={!dirty}
        onClose={onClose}
        title={
          <Flex align="center" gap={10}>
            <Button
              type="text"
              size="small"
              icon={<CloseOutlined />}
              onClick={onClose}
              aria-label="Close lead form"
            />
            <Typography.Text strong style={{ fontSize: 18 }}>
              {displayName}
            </Typography.Text>
            {stage ? (
              <Tag color={stageTagColor(stage.slug)} style={{ marginInlineEnd: 0 }}>
                {stage.name}
              </Tag>
            ) : null}
          </Flex>
        }
        footer={
          <Flex justify="space-between" align="center" gap={12}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {footerStatus}
            </Typography.Text>
            <Flex gap={8}>
              <Button
                icon={<FileTextOutlined />}
                onClick={() => setInvoiceOpen(true)}
                disabled={!activeLeadId || !detail || !ready}
              >
                Create invoice
              </Button>
              <Button onClick={handleReset} disabled={!dirty || saving || !ready}>
                Reset
              </Button>
              <Button
                type="primary"
                loading={saving}
                disabled={!ready}
                onClick={() => form.submit()}
              >
                {isEdit ? 'Save changes' : 'Create lead'}
              </Button>
            </Flex>
          </Flex>
        }
      >
        {detailError ? (
          <Alert
            type="error"
            showIcon
            message="Could not load this lead"
            description={detailError}
            action={
              <Button size="small" onClick={() => void detailQuery.refetch()}>
                Retry
              </Button>
            }
          />
        ) : ready ? (
          <Form<LeadGeneralValues>
            form={form}
            layout="vertical"
            initialValues={initialValues ?? undefined}
            onFinish={(values) => void handleFinish(values)}
            onFinishFailed={() => setActiveTab('general')}
            onValuesChange={handleValuesChange}
          >
            <Tabs
              activeKey={activeTab}
              onChange={setActiveTab}
              items={tabItems}
              tabBarStyle={{ marginBottom: 16 }}
            />
          </Form>
        ) : detailLoading || !seed ? (
          <Flex align="center" justify="center" style={{ minHeight: 240 }}>
            <Spin tip="Loading lead…" />
          </Flex>
        ) : (
          <Flex align="center" justify="center" style={{ minHeight: 240 }}>
            <Spin />
          </Flex>
        )}
      </Drawer>
      <InvoiceDrawer
        open={invoiceOpen}
        lead={detail ?? null}
        onClose={() => setInvoiceOpen(false)}
      />
    </>
  )
}
