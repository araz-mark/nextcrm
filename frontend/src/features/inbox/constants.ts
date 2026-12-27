import type { InboxChannel, InboxChannelFilter } from '@/features/inbox/types'

export interface InboxChannelMeta {
  label: string
  /** Ant Design Tag preset colour. */
  tagColor: string
}

export const INBOX_CHANNEL_META: Record<InboxChannel, InboxChannelMeta> = {
  whatsapp: { label: 'WhatsApp', tagColor: 'green' },
  messenger: { label: 'Messenger', tagColor: 'blue' },
  website: { label: 'Website', tagColor: 'purple' },
}

export interface InboxChannelFilterOption {
  value: InboxChannelFilter
  label: string
}

/** Tabs shown above the conversation list; every connected channel gets one. */
export const INBOX_CHANNEL_FILTERS: InboxChannelFilterOption[] = [
  { value: 'all', label: 'All' },
  { value: 'whatsapp', label: 'WhatsApp' },
  { value: 'messenger', label: 'Messenger' },
  { value: 'website', label: 'Website' },
]
