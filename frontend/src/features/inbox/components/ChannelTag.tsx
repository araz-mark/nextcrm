import { Tag } from 'antd'
import { INBOX_CHANNEL_META } from '@/features/inbox/constants'
import type { InboxChannel } from '@/features/inbox/types'

interface ChannelTagProps {
  channel: InboxChannel
}

/** Small channel chip used in the conversation list and thread header. */
export function ChannelTag({ channel }: ChannelTagProps) {
  const meta = INBOX_CHANNEL_META[channel]

  return (
    <Tag
      color={meta.tagColor}
      style={{
        marginInlineEnd: 0,
        paddingInline: 8,
        borderRadius: 999,
        fontSize: 11,
        lineHeight: '18px',
      }}
    >
      {meta.label}
    </Tag>
  )
}
