/**
 * Domain types for the Inbox workspace.
 *
 * Channels feed into one shared conversation model so the UI stays identical
 * whether a chat arrives from WhatsApp, Facebook Messenger or the website
 * chat widget. The real data comes from the inbox read APIs backed by
 * ElevenLabs webhook ingestion.
 */

export type InboxChannel = 'whatsapp' | 'messenger' | 'website'

/** Filter value for the channel tabs; `all` includes every connected channel. */
export type InboxChannelFilter = 'all' | InboxChannel

export type InboxConversationStatus = 'open' | 'closed'

export type InboxMessageDirection = 'inbound' | 'outbound'

export type InboxMessageKind = 'text' | 'voice' | 'file'

export type InboxMessageStatus = 'sent' | 'delivered' | 'read'

/** Recording lifecycle on a conversation row. */
export type InboxAudioStatus = 'none' | 'pending' | 'ready' | 'failed'

export interface InboxFileAttachment {
  fileName: string
  mimeType: string
  sizeBytes: number | null
  url?: string | null
}

/** One message inside a conversation thread. */
export interface InboxMessage {
  id: string
  direction: InboxMessageDirection
  kind: InboxMessageKind
  /** Text content or caption; null for voice notes without a transcript. */
  body: string | null
  attachment: InboxFileAttachment | null
  /** Duration in seconds for `voice` messages. */
  durationSeconds: number | null
  /** ISO timestamp. */
  sentAt: string
  status: InboxMessageStatus
  /** Turn position inside the call recording, when known. */
  audioStartSeconds?: number | null
  /** Zero-based transcript order within the conversation. */
  sequence?: number
}

/** A chat thread in the inbox list, with its messages embedded once loaded. */
export interface InboxConversation {
  id: string
  contactName: string
  /** Phone number, Messenger handle, or website visitor reference. */
  contactHandle: string
  channel: InboxChannel
  status: InboxConversationStatus
  assigneeName: string | null
  messages: InboxMessage[]
  // Fields populated from the backend inbox APIs.
  leadId?: string | null
  leadName?: string | null
  contactPhone?: string | null
  contactEmail?: string | null
  externalConversationId?: string
  externalUserId?: string | null
  agentId?: string | null
  summary?: string | null
  durationSeconds?: number | null
  startedAt?: string | null
  endedAt?: string | null
  messageCount?: number
  audioStatus?: InboxAudioStatus
  audioMimeType?: string | null
  audioSizeBytes?: number | null
  audioSyncedAt?: string | null
  audioError?: string | null
  recordingUrl?: string | null
  /** Compact last-message preview returned by the list endpoint. */
  lastMessagePreview?: InboxMessage | null
  lastMessageAt?: string | null
  createdAt?: string | null
}

export interface InboxConversationListParams {
  page?: number
  pageSize?: number
  channel?: 'whatsapp' | 'website'
  status?: InboxConversationStatus
  leadId?: string
  q?: string
}

export interface InboxConversationListResult {
  items: InboxConversation[]
  total: number
  page: number
  pageSize: number
}

/** Signed playback URL returned by `GET /inbox/conversations/{id}/recording`. */
export interface InboxRecording {
  conversationId: string
  url: string
  expiresIn: number
  audioStatus: InboxAudioStatus
  audioMimeType: string | null
  audioSizeBytes: number | null
  audioSyncedAt: string | null
}

/** Result of a forced recording sync from ElevenLabs. */
export interface InboxRecordingSync {
  conversationId: string
  audioStatus: InboxAudioStatus
  audioStoragePath: string | null
  audioMimeType: string | null
  audioSizeBytes: number | null
  audioSyncedAt: string | null
  audioError: string | null
}

/** Outgoing payload produced by the composer. */
export interface OutgoingMessageInput {
  body: string
  file?: File | null
}
