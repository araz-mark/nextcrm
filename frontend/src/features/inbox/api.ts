import type {
  InboxAudioStatus,
  InboxChannel,
  InboxConversation,
  InboxConversationListParams,
  InboxConversationListResult,
  InboxFileAttachment,
  InboxMessage,
  InboxMessageKind,
  InboxRecording,
  InboxRecordingSync,
} from '@/features/inbox/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/inbox` (mounted at `/api/v1/inbox`).
 *
 * Reads are open to every authenticated tenant member. Conversations come
 * from ElevenLabs webhook ingestion; the inbox is read-only (no compose API).
 */

type UnknownRecord = Record<string, unknown>

interface WireMessagePreview {
  body?: string | null
  sender?: string | null
  kind?: string | null
  sentAt?: string | null
}

interface WireMessage {
  id: string
  tenantId?: string | null
  conversationId?: string
  direction: string
  sender: string
  kind: string
  body?: string | null
  sequence?: number
  sentAt?: string | null
  durationSeconds?: number | null
  sourceMedium?: string | null
  attachmentMetadata?: UnknownRecord | null
  metadata?: UnknownRecord | null
}

interface WireConversation {
  id: string
  tenantId?: string | null
  leadId?: string | null
  leadName?: string | null
  leadPhone?: string | null
  channel: string
  externalConversationId?: string
  agentId?: string | null
  phoneNumberId?: string | null
  externalUserId?: string | null
  contactName?: string | null
  contactPhone?: string | null
  contactEmail?: string | null
  status: string
  summary?: string | null
  durationSeconds?: number | null
  startedAt?: string | null
  endedAt?: string | null
  messageCount?: number
  audioStatus?: string
  audioMimeType?: string | null
  audioSizeBytes?: number | null
  audioSyncedAt?: string | null
  metadata?: UnknownRecord | null
  lastMessage?: WireMessagePreview | null
  lastMessageAt?: string | null
  recordingUrl?: string | null
  createdAt?: string | null
  messages?: WireMessage[]
}

interface WireConversationPage {
  items?: WireConversation[]
  meta?: {
    page?: unknown
    pageSize?: unknown
    totalItems?: unknown
  }
}

interface WireRecording {
  conversationId: string
  url: string
  expiresIn?: unknown
  audioStatus?: string | null
  audioMimeType?: string | null
  audioSizeBytes?: unknown
  audioSyncedAt?: string | null
}

interface WireRecordingSync {
  conversationId: string
  audioStatus?: string | null
  audioStoragePath?: string | null
  audioMimeType?: string | null
  audioSizeBytes?: unknown
  audioSyncedAt?: string | null
  audioError?: string | null
}

function asRecord(value: unknown): UnknownRecord {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as UnknownRecord)
    : {}
}

function firstString(...values: unknown[]): string | null {
  for (const value of values) {
    if (typeof value === 'string' && value.trim() !== '') {
      return value.trim()
    }
  }
  return null
}

function firstNumber(...values: unknown[]): number | null {
  for (const value of values) {
    if (typeof value === 'number' && Number.isFinite(value)) {
      return value
    }
    if (typeof value === 'string' && value.trim() !== '') {
      const parsed = Number(value)
      if (Number.isFinite(parsed)) {
        return parsed
      }
    }
  }
  return null
}

function toChannel(value: unknown): InboxChannel {
  if (value === 'whatsapp' || value === 'messenger') {
    return value
  }
  return 'website'
}

function toKind(value: unknown): InboxMessageKind {
  return value === 'voice' || value === 'file' ? value : 'text'
}

function toAudioStatus(value: unknown): InboxAudioStatus {
  return value === 'pending' || value === 'ready' || value === 'failed' ? value : 'none'
}

function toAttachment(wire: WireMessage): InboxFileAttachment | null {
  const metadata = asRecord(wire.attachmentMetadata)
  const files = Array.isArray(metadata.files) ? metadata.files : []
  const firstFile = files[0]

  if (firstFile === undefined && wire.kind !== 'file') {
    return null
  }
  if (typeof firstFile === 'string') {
    return {
      fileName: firstFile,
      mimeType: 'application/octet-stream',
      sizeBytes: null,
      url: null,
    }
  }

  const record = asRecord(firstFile)
  const fileName =
    firstString(
      record.fileName,
      record.name,
      record.file_name,
      record.fileId,
      record.id,
    ) ?? 'Attachment'
  const mimeType =
    firstString(
      record.mimeType,
      record.mime_type,
      record.contentType,
      record.content_type,
    ) ?? 'application/octet-stream'
  const sizeBytes = firstNumber(record.sizeBytes, record.size_bytes, record.size)
  const url = firstString(record.url)
  return { fileName, mimeType, sizeBytes, url }
}

function toMessage(wire: WireMessage): InboxMessage {
  const metadata = asRecord(wire.metadata)
  const direction = wire.direction === 'outbound' ? 'outbound' : 'inbound'
  const kind = toKind(wire.kind)
  const body =
    typeof wire.body === 'string' && wire.body.trim() !== '' ? wire.body : null
  return {
    id: wire.id,
    direction,
    kind,
    body,
    attachment: toAttachment(wire),
    durationSeconds: firstNumber(wire.durationSeconds),
    sentAt: wire.sentAt ?? '',
    status: direction === 'outbound' ? 'sent' : 'read',
    audioStartSeconds: firstNumber(metadata.timeInCallSecs, metadata.time_in_call_secs),
    sequence: typeof wire.sequence === 'number' ? wire.sequence : undefined,
  }
}

function toPreview(wire: WireConversation): InboxMessage | null {
  const preview = wire.lastMessage
  if (!preview) {
    return null
  }
  const kind = toKind(preview.kind)
  const isAgent = preview.sender === 'agent'
  const rawBody = typeof preview.body === 'string' ? preview.body : null
  const isPlaceholder =
    rawBody !== null &&
    (rawBody === `[${kind}]` ||
      rawBody === `[${preview.kind ?? 'message'}]` ||
      rawBody === '[message]')
  return {
    id: `${wire.id}-preview`,
    direction: isAgent ? 'outbound' : 'inbound',
    kind,
    body: isPlaceholder ? null : rawBody,
    attachment: null,
    durationSeconds: null,
    sentAt:
      preview.sentAt ??
      wire.lastMessageAt ??
      wire.endedAt ??
      wire.startedAt ??
      wire.createdAt ??
      '',
    status: isAgent ? 'sent' : 'read',
  }
}

function toConversation(wire: WireConversation): InboxConversation {
  const metadata = asRecord(wire.metadata)
  const contactPhone = firstString(wire.contactPhone, wire.leadPhone)
  const contactEmail = firstString(wire.contactEmail)
  const externalUserId = firstString(wire.externalUserId)
  const externalConversationId = wire.externalConversationId ?? undefined

  const contactName =
    firstString(
      wire.contactName,
      wire.leadName,
      contactPhone,
      contactEmail,
      externalUserId,
    ) ?? 'Unknown contact'

  const contactHandle =
    firstString(
      wire.channel === 'whatsapp' ? contactPhone : null,
      contactPhone,
      contactEmail,
      externalUserId,
      externalConversationId,
    ) ?? '—'

  return {
    id: wire.id,
    contactName,
    contactHandle,
    channel: toChannel(wire.channel),
    status: wire.status === 'open' ? 'open' : 'closed',
    assigneeName: null,
    messages: (wire.messages ?? []).map(toMessage),
    leadId: wire.leadId ?? null,
    leadName: firstString(wire.leadName),
    contactPhone,
    contactEmail,
    externalConversationId,
    externalUserId,
    agentId: firstString(wire.agentId),
    summary: firstString(wire.summary),
    durationSeconds: firstNumber(wire.durationSeconds),
    startedAt: wire.startedAt ?? null,
    endedAt: wire.endedAt ?? null,
    messageCount: typeof wire.messageCount === 'number' ? wire.messageCount : undefined,
    audioStatus: toAudioStatus(wire.audioStatus),
    audioMimeType: firstString(wire.audioMimeType),
    audioSizeBytes: firstNumber(wire.audioSizeBytes),
    audioSyncedAt: wire.audioSyncedAt ?? null,
    audioError: firstString(metadata.audioError, metadata.audio_error),
    recordingUrl: firstString(wire.recordingUrl),
    lastMessagePreview: toPreview(wire),
    lastMessageAt: wire.lastMessageAt ?? null,
    createdAt: wire.createdAt ?? null,
  }
}

export async function listInboxConversations(
  params: InboxConversationListParams = {},
): Promise<InboxConversationListResult> {
  const page = await http.get<WireConversationPage>(endpoints.inbox.conversations, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 50,
      channel: params.channel,
      status: params.status,
      leadId: params.leadId,
      q: params.q,
    },
  })
  return {
    items: (page.items ?? []).map(toConversation),
    total: firstNumber(page.meta?.totalItems) ?? 0,
    page: firstNumber(page.meta?.page) ?? params.page ?? 1,
    pageSize: firstNumber(page.meta?.pageSize) ?? params.pageSize ?? 50,
  }
}

export async function getInboxConversation(id: string): Promise<InboxConversation> {
  const wire = await http.get<WireConversation>(endpoints.inbox.conversation(id))
  return toConversation(wire)
}

export async function getInboxRecording(id: string): Promise<InboxRecording> {
  const wire = await http.get<WireRecording>(endpoints.inbox.recording(id))
  return {
    conversationId: wire.conversationId,
    url: wire.url,
    expiresIn: firstNumber(wire.expiresIn) ?? 0,
    audioStatus: toAudioStatus(wire.audioStatus),
    audioMimeType: firstString(wire.audioMimeType),
    audioSizeBytes: firstNumber(wire.audioSizeBytes),
    audioSyncedAt: wire.audioSyncedAt ?? null,
  }
}

export async function syncInboxRecording(id: string): Promise<InboxRecordingSync> {
  const wire = await http.post<WireRecordingSync>(endpoints.inbox.syncRecording(id))
  return {
    conversationId: wire.conversationId,
    audioStatus: toAudioStatus(wire.audioStatus),
    audioStoragePath: firstString(wire.audioStoragePath),
    audioMimeType: firstString(wire.audioMimeType),
    audioSizeBytes: firstNumber(wire.audioSizeBytes),
    audioSyncedAt: wire.audioSyncedAt ?? null,
    audioError: firstString(wire.audioError),
  }
}
