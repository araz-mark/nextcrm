import type { InboxConversation, InboxMessage } from '@/features/inbox/types'
import { formatDate, formatRelative } from '@/lib/utils/format'

/**
 * ElevenLabs returns a tiny silent MP3 (e.g. 44 bytes) for text-only chat
 * conversations; anything under 1 KB cannot be a real recording.
 */
export const MIN_RECORDING_BYTES = 1024

/** True when the stored recording is a silent/empty stub rather than real audio. */
export function isEmptyRecordingSize(sizeBytes: number | null | undefined): boolean {
  return (
    typeof sizeBytes === 'number' &&
    Number.isFinite(sizeBytes) &&
    sizeBytes < MIN_RECORDING_BYTES
  )
}

/** Two-word names become their initials ("main sab" → "MS"); single words use one letter. */
export function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  const [first, ...rest] = parts
  if (!first) {
    return '?'
  }
  if (rest.length === 0) {
    return first.charAt(0).toUpperCase()
  }
  const last = rest[rest.length - 1] ?? first
  return `${first.charAt(0)}${last.charAt(0)}`.toUpperCase()
}

export function getLastMessage(conversation: InboxConversation): InboxMessage | null {
  return (
    conversation.messages[conversation.messages.length - 1] ??
    conversation.lastMessagePreview ??
    null
  )
}

/** One-line preview for the conversation list. */
export function describeMessage(message: InboxMessage): string {
  if (message.kind === 'voice') {
    return '[Voice note]'
  }
  if (message.kind === 'file') {
    const caption = message.body?.trim()
    if (caption) {
      return caption
    }
    return message.attachment?.fileName ?? '[File]'
  }
  return message.body ?? ''
}

export function getConversationActivityMs(conversation: InboxConversation): number {
  const lastMessage = getLastMessage(conversation)
  const candidate =
    lastMessage?.sentAt ??
    conversation.lastMessageAt ??
    conversation.endedAt ??
    conversation.startedAt ??
    conversation.createdAt
  if (!candidate) {
    return 0
  }
  const parsed = Date.parse(candidate)
  return Number.isNaN(parsed) ? 0 : parsed
}

export function matchesConversationSearch(conversation: InboxConversation, query: string): boolean {
  const normalized = query.trim().toLowerCase()
  if (!normalized) {
    return true
  }
  const haystack = [
    conversation.contactName,
    conversation.contactHandle,
    conversation.leadName ?? '',
    conversation.summary ?? '',
    conversation.lastMessagePreview?.body ?? '',
    ...conversation.messages.map((message) => message.body ?? ''),
    ...conversation.messages.map((message) => message.attachment?.fileName ?? ''),
  ]
    .join(' ')
    .toLowerCase()
  return haystack.includes(normalized)
}

export function formatConversationTime(value: string | null | undefined): string {
  return formatRelative(value)
}

/** Bubble timestamp e.g. "24 Dec, 19:15". */
export function formatMessageTime(value: string): string {
  return formatDate(value, 'DD MMM, HH:mm')
}

/** Seconds rendered as m:ss for voice notes. */
export function formatDuration(totalSeconds: number): string {
  const safe = Math.max(0, Math.round(totalSeconds))
  const minutes = Math.floor(safe / 60)
  const seconds = safe % 60
  return `${minutes}:${String(seconds).padStart(2, '0')}`
}

export function formatFileSize(bytes: number | null): string {
  if (bytes === null || !Number.isFinite(bytes) || bytes < 0) {
    return ''
  }
  if (bytes < 1024) {
    return `${bytes} B`
  }
  if (bytes < 1024 * 1024) {
    const kilobytes = bytes / 1024
    return `${kilobytes.toFixed(kilobytes < 10 ? 1 : 0)} KB`
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** Triggers a browser download (or opens) for a signed/remote media URL. */
export function downloadFromUrl(url: string, fileName?: string): void {
  const anchor = document.createElement('a')
  anchor.href = url
  if (fileName) {
    anchor.download = fileName
  }
  anchor.rel = 'noopener'
  anchor.target = '_blank'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
}

export function getFileExtension(fileName: string): string {
  const dotIndex = fileName.lastIndexOf('.')
  if (dotIndex <= 0 || dotIndex === fileName.length - 1) {
    return 'FILE'
  }
  return fileName.slice(dotIndex + 1).toUpperCase()
}
