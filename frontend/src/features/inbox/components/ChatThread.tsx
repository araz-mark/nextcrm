import { ArrowLeftOutlined, PhoneOutlined, UserOutlined } from '@ant-design/icons'
import { Alert, Avatar, Button, Flex, Spin, Tag, Tooltip, Typography, theme } from 'antd'
import { useEffect, useRef, useState } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { WhatsAppCallDialer } from '@/features/calls/components/WhatsAppCallDialer'
import { ChannelTag } from '@/features/inbox/components/ChannelTag'
import { ConversationRecordingBar } from '@/features/inbox/components/ConversationRecordingBar'
import { MessageBubble } from '@/features/inbox/components/MessageBubble'
import { MessageComposer } from '@/features/inbox/components/MessageComposer'
import { formatDuration, getInitials, isEmptyRecordingSize } from '@/features/inbox/helpers'
import type { InboxConversation } from '@/features/inbox/types'
import { LeadFormDrawer } from '@/features/leads/components/LeadFormDrawer'

interface ChatThreadProps {
  conversation: InboxConversation | null
  onBack: () => void
  loading?: boolean
  error?: string | null
  onRetry?: () => void
  syncingRecording?: boolean
  onSyncRecording?: () => void
}

function resolveCallPhone(conversation: InboxConversation): string | null {
  const direct = conversation.contactPhone?.trim()
  if (direct) {
    return direct
  }
  const handle = conversation.contactHandle?.trim() ?? ''
  return /^\+?[\d\s()-]{7,}$/.test(handle) ? handle : null
}

/**
 * Right panel: thread header, read-only transcript, recording player and a
 * disabled composer (replies are handled by the ElevenLabs bot).
 */
export function ChatThread({
  conversation,
  onBack,
  loading = false,
  error = null,
  onRetry,
  syncingRecording = false,
  onSyncRecording,
}: ChatThreadProps) {
  const { token } = theme.useToken()
  const messagesContainerRef = useRef<HTMLDivElement | null>(null)
  // Conversation whose linked lead drawer is open; ties the drawer to this thread.
  const [leadDrawerConversationId, setLeadDrawerConversationId] = useState<string | null>(null)
  // Conversation whose preview WhatsApp dialer is open.
  const [dialerConversationId, setDialerConversationId] = useState<string | null>(null)
  const conversationId = conversation?.id ?? null
  const messageCount = conversation?.messages.length ?? 0

  useEffect(() => {
    const container = messagesContainerRef.current
    if (!container) {
      return
    }
    container.scrollTop = container.scrollHeight
  }, [conversationId, messageCount])

  if (!conversation) {
    return (
      <div className="inbox-thread__empty">
        <EmptyState
          title="No conversation selected"
          description="Choose a conversation from the list to view messages."
        />
      </div>
    )
  }

  const isOpen = conversation.status === 'open'
  const headerMeta = [
    conversation.contactHandle,
    conversation.leadName && conversation.leadName !== conversation.contactName
      ? `Lead: ${conversation.leadName}`
      : null,
    conversation.durationSeconds
      ? `Duration ${formatDuration(conversation.durationSeconds)}`
      : null,
  ]
    .filter(Boolean)
    .join(' · ')

  const showMessages = conversation.messages.length > 0
  const leadId = conversation.leadId ?? null
  const leadDrawerOpen = Boolean(leadId) && leadDrawerConversationId === conversation.id
  const callPhone = resolveCallPhone(conversation)
  const dialerOpen = Boolean(callPhone) && dialerConversationId === conversation.id
  // Text-only chats get a silent stub recording; keep it out of voice-note bubbles.
  const playableRecordingUrl = isEmptyRecordingSize(conversation.audioSizeBytes)
    ? null
    : (conversation.recordingUrl ?? null)

  return (
    <>
      <header className="inbox-thread__header">
        <Flex align="center" gap={12} style={{ minWidth: 0 }}>
          <Button
            className="inbox-back-button"
            type="text"
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={onBack}
            aria-label="Back to conversations"
          />
          <Avatar
            size={40}
            style={{
              backgroundColor: token.colorFillSecondary,
              color: token.colorText,
              fontWeight: 600,
              flexShrink: 0,
            }}
          >
            {getInitials(conversation.contactName)}
          </Avatar>
          <Flex vertical style={{ minWidth: 0 }}>
            <Flex align="center" gap={8} style={{ minWidth: 0 }}>
              <Typography.Text strong ellipsis style={{ fontSize: 15 }}>
                {conversation.contactName}
              </Typography.Text>
              <ChannelTag channel={conversation.channel} />
            </Flex>
            <Typography.Text type="secondary" ellipsis style={{ fontSize: 12 }}>
              {headerMeta || 'Conversation'}
            </Typography.Text>
          </Flex>
        </Flex>

        <Flex align="center" gap={8} style={{ flexShrink: 0 }}>
          {leadId ? (
            <Tooltip title="Open lead details">
              <Button
                size="small"
                icon={<UserOutlined />}
                onClick={() => setLeadDrawerConversationId(conversation.id)}
              >
                Lead
              </Button>
            </Tooltip>
          ) : null}
          <Tooltip title={callPhone ? 'Call via WhatsApp' : 'No phone number on file'}>
            <Button
              size="small"
              icon={<PhoneOutlined />}
              disabled={!callPhone}
              onClick={() => setDialerConversationId(conversation.id)}
              aria-label={`Call ${conversation.contactName} via WhatsApp`}
            >
              Call
            </Button>
          </Tooltip>
          <Tag
            style={{
              marginInlineEnd: 0,
              flexShrink: 0,
              borderColor: 'transparent',
              backgroundColor: isOpen ? token.colorPrimaryBg : token.colorFillQuaternary,
              color: isOpen ? token.colorPrimaryText : token.colorTextSecondary,
            }}
          >
            {isOpen ? 'Open' : 'Closed'}
          </Tag>
        </Flex>
      </header>

      <ConversationRecordingBar
        audioStatus={conversation.audioStatus}
        recordingUrl={conversation.recordingUrl}
        audioError={conversation.audioError}
        audioSizeBytes={conversation.audioSizeBytes}
        durationSeconds={conversation.durationSeconds}
        syncing={syncingRecording}
        onSync={onSyncRecording}
      />

      <div
        ref={messagesContainerRef}
        className="inbox-messages"
        role="log"
        aria-label={`Messages with ${conversation.contactName}`}
      >
        {error ? (
          <Alert
            type="error"
            showIcon
            message="Could not load this conversation"
            description={error}
            action={
              onRetry ? (
                <Button size="small" onClick={onRetry}>
                  Retry
                </Button>
              ) : undefined
            }
          />
        ) : loading && !showMessages ? (
          <div className="inbox-messages__empty">
            <Spin tip="Loading transcript…" />
          </div>
        ) : !showMessages ? (
          <div className="inbox-messages__empty">
            <EmptyState
              title="No messages yet"
              description="Transcript messages will appear here after the conversation ends."
            />
          </div>
        ) : (
          conversation.messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              senderName={conversation.contactName}
              recordingUrl={playableRecordingUrl}
            />
          ))
        )}
      </div>

      <MessageComposer
        onSend={() => undefined}
        disabled
        disabledPlaceholder="Transcript is read-only — replies are handled by the ElevenLabs bot"
      />

      <LeadFormDrawer
        open={leadDrawerOpen}
        mode="edit"
        leadId={leadId}
        onClose={() => setLeadDrawerConversationId(null)}
      />

      <WhatsAppCallDialer
        open={dialerOpen}
        contactName={conversation.contactName}
        phone={callPhone}
        onClose={() => setDialerConversationId(null)}
      />
    </>
  )
}
