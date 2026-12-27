import { SearchOutlined } from '@ant-design/icons'
import { Alert, Avatar, Button, Input, Segmented, Spin, Typography, theme } from 'antd'
import { useMemo, useState } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { ChannelTag } from '@/features/inbox/components/ChannelTag'
import { INBOX_CHANNEL_FILTERS } from '@/features/inbox/constants'
import {
  describeMessage,
  formatConversationTime,
  getConversationActivityMs,
  getInitials,
  getLastMessage,
  matchesConversationSearch,
} from '@/features/inbox/helpers'
import type { InboxChannelFilter, InboxConversation } from '@/features/inbox/types'

interface ConversationListProps {
  conversations: InboxConversation[]
  activeId: string | null
  onSelect: (conversationId: string) => void
  loading?: boolean
  error?: string | null
  onRetry?: () => void
}

/** Left panel: search + channel tabs + newest-first conversation rows. */
export function ConversationList({
  conversations,
  activeId,
  onSelect,
  loading = false,
  error = null,
  onRetry,
}: ConversationListProps) {
  const { token } = theme.useToken()
  const [search, setSearch] = useState('')
  const [channelFilter, setChannelFilter] = useState<InboxChannelFilter>('all')

  const visibleConversations = useMemo(() => {
    return conversations
      .filter((conversation) => {
        const matchesChannel =
          channelFilter === 'all' || conversation.channel === channelFilter
        return matchesChannel && matchesConversationSearch(conversation, search)
      })
      .sort((a, b) => getConversationActivityMs(b) - getConversationActivityMs(a))
  }, [conversations, channelFilter, search])

  const hasActiveFilters = search.trim() !== '' || channelFilter !== 'all'

  const handleReset = () => {
    setSearch('')
    setChannelFilter('all')
  }

  return (
    <>
      <div className="inbox-list__header">
        <Input
          allowClear
          className="inbox-search"
          prefix={<SearchOutlined />}
          placeholder="Search conversations…"
          aria-label="Search conversations"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <Segmented
          block
          size="small"
          className="inbox-channel-tabs"
          value={channelFilter}
          onChange={(value) => setChannelFilter(value as InboxChannelFilter)}
          options={INBOX_CHANNEL_FILTERS.map((option) => ({
            value: option.value,
            label: option.label,
          }))}
        />
      </div>

      {error ? (
        <div className="inbox-list__empty">
          <Alert
            type="error"
            showIcon
            message="Could not load conversations"
            description={error}
            action={
              onRetry ? (
                <Button size="small" onClick={onRetry}>
                  Retry
                </Button>
              ) : undefined
            }
          />
        </div>
      ) : loading && conversations.length === 0 ? (
        <div className="inbox-list__empty inbox-list__loading">
          <Spin tip="Loading conversations…" />
        </div>
      ) : (
        <div className="inbox-conversation-list" role="listbox" aria-label="Conversations">
          {visibleConversations.length === 0 ? (
            <div className="inbox-list__empty">
              <EmptyState
                title="No conversations found"
                description={
                  hasActiveFilters
                    ? 'Try a different search term or channel.'
                    : 'New chats will appear here once ElevenLabs finishes a conversation.'
                }
                action={
                  hasActiveFilters ? (
                    <Button size="small" onClick={handleReset}>
                      Clear filters
                    </Button>
                  ) : undefined
                }
              />
            </div>
          ) : (
            visibleConversations.map((conversation) => {
              const lastMessage = getLastMessage(conversation)
              const isActive = conversation.id === activeId

              return (
                <button
                  key={conversation.id}
                  type="button"
                  role="option"
                  aria-selected={isActive}
                  className={`inbox-conversation${isActive ? ' inbox-conversation--active' : ''}`}
                  onClick={() => onSelect(conversation.id)}
                >
                  <Avatar
                    size={38}
                    style={{
                      backgroundColor: token.colorFillSecondary,
                      color: token.colorText,
                      fontWeight: 600,
                      fontSize: 13,
                      flexShrink: 0,
                    }}
                  >
                    {getInitials(conversation.contactName)}
                  </Avatar>

                  <div className="inbox-conversation__body">
                    <div className="inbox-conversation__top">
                      <Typography.Text strong ellipsis className="inbox-conversation__name">
                        {conversation.contactName}
                      </Typography.Text>
                      <Typography.Text type="secondary" className="inbox-conversation__time">
                        {lastMessage ? formatConversationTime(lastMessage.sentAt) : ''}
                      </Typography.Text>
                    </div>

                    <div className="inbox-conversation__channel">
                      <ChannelTag channel={conversation.channel} />
                    </div>

                    <Typography.Text
                      type="secondary"
                      ellipsis
                      className="inbox-conversation__preview"
                    >
                      {lastMessage ? describeMessage(lastMessage) : 'No messages yet'}
                    </Typography.Text>
                  </div>
                </button>
              )
            })
          )}
        </div>
      )}
    </>
  )
}
