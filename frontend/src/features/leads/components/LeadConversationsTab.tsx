import { DownOutlined, RightOutlined, WhatsAppOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Button, Flex, Spin, Tag, Typography, theme } from 'antd'
import { useState } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { ChannelTag } from '@/features/inbox/components/ChannelTag'
import { ConversationRecordingBar } from '@/features/inbox/components/ConversationRecordingBar'
import { MessageBubble } from '@/features/inbox/components/MessageBubble'
import { VoiceNotePlayer } from '@/features/inbox/components/VoiceNotePlayer'
import { formatDuration, isEmptyRecordingSize } from '@/features/inbox/helpers'
import {
  useInboxConversation,
  useInboxConversations,
  useSyncInboxRecording,
} from '@/features/inbox/hooks'
import type { InboxConversation } from '@/features/inbox/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDateTime } from '@/lib/utils/format'
import '@/features/inbox/components/inbox.css'

interface LeadConversationsTabProps {
  leadId: string
  leadName?: string | null
}

const EXPANDED_BG = 'var(--sial-canvas)'

interface DummyCallRecording {
  id: string
  title: string
  durationSeconds: number
  recordedAt: string
  summary: string
}

function isoDaysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString()
}

/**
 * Preview call recordings shown for a few demo leads until the WhatsApp Call
 * API supplies real recordings.
 */
const DUMMY_RECORDINGS_BY_LEAD: Record<string, DummyCallRecording[]> = {
  'jamshed khan': [
    {
      id: 'dummy-jamshed-1',
      title: 'Inbound WhatsApp call',
      durationSeconds: 138,
      recordedAt: isoDaysAgo(1),
      summary:
        'Asked about Umrah package pricing and hotel options; follow-up promised for tomorrow.',
    },
    {
      id: 'dummy-jamshed-2',
      title: 'Outbound WhatsApp call',
      durationSeconds: 96,
      recordedAt: isoDaysAgo(4),
      summary: 'Confirmed passport details and shared the booking timeline over WhatsApp.',
    },
  ],
  'wajahat chohan': [
    {
      id: 'dummy-wajahat-1',
      title: 'Inbound WhatsApp call',
      durationSeconds: 204,
      recordedAt: isoDaysAgo(2),
      summary: 'Discussed family package options and payment plan; quote to be shared.',
    },
  ],
  'muhammad khubaib': [
    {
      id: 'dummy-khubaib-1',
      title: 'Outbound WhatsApp call',
      durationSeconds: 155,
      recordedAt: isoDaysAgo(3),
      summary: 'Walked through visa requirements and answered questions about required documents.',
    },
  ],
}

function normalizeLeadName(value: string): string {
  return value.trim().toLowerCase().replace(/\s+/g, ' ')
}

function dummyRecordingsForLead(leadName: string | null | undefined): DummyCallRecording[] {
  const normalized = normalizeLeadName(leadName ?? '')
  if (!normalized) {
    return []
  }
  const exact = DUMMY_RECORDINGS_BY_LEAD[normalized]
  if (exact) {
    return exact
  }
  const matchedKey = Object.keys(DUMMY_RECORDINGS_BY_LEAD).find(
    (key) => normalized.includes(key) || key.includes(normalized),
  )
  return matchedKey ? (DUMMY_RECORDINGS_BY_LEAD[matchedKey] ?? []) : []
}

/** Preview recording card with simulated playback until real audio is wired. */
function DummyRecordingCard({ recording }: { recording: DummyCallRecording }) {
  const { token } = theme.useToken()
  const { message } = AntApp.useApp()

  return (
    <div
      style={{
        border: `1px solid ${token.colorBorderSecondary}`,
        borderRadius: token.borderRadiusLG,
        overflow: 'hidden',
        background: token.colorBgContainer,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
          width: '100%',
          padding: '10px 12px',
          background: EXPANDED_BG,
        }}
      >
        <Flex align="center" gap={8} wrap="wrap" style={{ minWidth: 0 }}>
          <WhatsAppOutlined style={{ color: token.colorSuccess }} />
          <Tag color="green" style={{ marginInlineEnd: 0 }}>
            Recording
          </Tag>
          <Typography.Text strong style={{ fontSize: 13 }}>
            {recording.title}
          </Typography.Text>
          <Tag style={{ marginInlineEnd: 0 }}>
            Duration {formatDuration(recording.durationSeconds)}
          </Tag>
        </Flex>
        <Typography.Text type="secondary" style={{ fontSize: 12, flexShrink: 0 }}>
          {formatDateTime(recording.recordedAt)}
        </Typography.Text>
      </div>
      <div style={{ padding: '10px 12px 12px 31px' }}>
        <Typography.Paragraph type="secondary" style={{ margin: '0 0 8px', fontSize: 12.5 }}>
          {recording.summary}
        </Typography.Paragraph>
        <VoiceNotePlayer
          durationSeconds={recording.durationSeconds}
          onDownload={() =>
            message.info('Download will be available once the WhatsApp Call API is connected.')
          }
        />
      </div>
    </div>
  )
}

function conversationTimestamp(conversation: InboxConversation): string | null {
  return conversation.startedAt ?? conversation.endedAt ?? conversation.createdAt ?? null
}

interface LeadConversationDetailProps {
  conversation: InboxConversation
}

/** Transcript + recording for one conversation, fetched lazily when expanded. */
function LeadConversationDetail({ conversation }: LeadConversationDetailProps) {
  const { message } = AntApp.useApp()
  const detailQuery = useInboxConversation(conversation.id, {
    refetchInterval: (query) => {
      const status = query.state.data?.audioStatus ?? conversation.audioStatus
      return status === 'pending' ? 5000 : false
    },
  })
  const syncRecording = useSyncInboxRecording()
  const detail =
    detailQuery.data && detailQuery.data.id === conversation.id ? detailQuery.data : null
  const merged = detail ? { ...conversation, ...detail, messages: detail.messages } : conversation
  const messages = merged.messages
  const detailError = detailQuery.isError ? getErrorMessage(detailQuery.error) : null
  const playableRecordingUrl = isEmptyRecordingSize(merged.audioSizeBytes)
    ? null
    : (merged.recordingUrl ?? null)

  const handleSync = async () => {
    try {
      await syncRecording.mutateAsync(conversation.id)
      message.success('Recording synced')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <div className="lead-conversation__detail">
      <ConversationRecordingBar
        audioStatus={merged.audioStatus}
        recordingUrl={merged.recordingUrl}
        audioError={merged.audioError}
        audioSizeBytes={merged.audioSizeBytes}
        durationSeconds={merged.durationSeconds}
        syncing={syncRecording.isPending}
        onSync={() => void handleSync()}
      />
      {detailError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load this conversation"
          description={detailError}
          action={
            <Button size="small" onClick={() => void detailQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : detailQuery.isLoading && !detail ? (
        <div className="inbox-messages__empty">
          <Spin tip="Loading transcript…" />
        </div>
      ) : messages.length === 0 ? (
        <div className="inbox-messages__empty">
          <EmptyState
            title="No messages yet"
            description="Transcript messages will appear here after the conversation ends."
          />
        </div>
      ) : (
        <div className="inbox-messages lead-conversation__messages">
          {messages.map((entry) => (
            <MessageBubble
              key={entry.id}
              message={entry}
              senderName={conversation.contactName}
              recordingUrl={playableRecordingUrl}
            />
          ))}
        </div>
      )}
    </div>
  )
}

/**
 * Lead drawer tab: lists the ElevenLabs conversations linked to this lead.
 * Expand a card to load the transcript and audio recording on demand.
 */
export function LeadConversationsTab({ leadId, leadName }: LeadConversationsTabProps) {
  const { token } = theme.useToken()
  const listQuery = useInboxConversations({ leadId, page: 1, pageSize: 100 })
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const conversations = listQuery.data?.items ?? []
  const dummyRecordings = dummyRecordingsForLead(leadName)
  const hasDummyRecordings = dummyRecordings.length > 0

  if (listQuery.isLoading) {
    return (
      <Flex align="center" justify="center" style={{ minHeight: 200 }}>
        <Spin tip="Loading conversations…" />
      </Flex>
    )
  }

  const listError = listQuery.isError ? getErrorMessage(listQuery.error) : null

  if (listError && !hasDummyRecordings) {
    return (
      <Alert
        type="error"
        showIcon
        message="Could not load conversations"
        description={listError}
        action={
          <Button size="small" onClick={() => void listQuery.refetch()}>
            Retry
          </Button>
        }
      />
    )
  }

  if (conversations.length === 0 && !hasDummyRecordings) {
    return (
      <EmptyState
        title="No conversations yet"
        description="Chats handled by the ElevenLabs bot on WhatsApp or the website widget will appear here."
      />
    )
  }

  return (
    <Flex vertical gap={10}>
      {listError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load conversations"
          description={listError}
          action={
            <Button size="small" onClick={() => void listQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      {dummyRecordings.map((recording) => (
        <DummyRecordingCard key={recording.id} recording={recording} />
      ))}

      {conversations.map((conversation) => {
        const isExpanded = expandedId === conversation.id
        const timestamp = conversationTimestamp(conversation)
        const title = conversation.contactName || 'Unknown contact'

        return (
          <div
            key={conversation.id}
            style={{
              border: `1px solid ${token.colorBorderSecondary}`,
              borderRadius: token.borderRadiusLG,
              overflow: 'hidden',
              background: token.colorBgContainer,
            }}
          >
            <button
              type="button"
              aria-expanded={isExpanded}
              onClick={() => setExpandedId(isExpanded ? null : conversation.id)}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
                width: '100%',
                padding: '10px 12px',
                border: 0,
                background: EXPANDED_BG,
                color: 'inherit',
                font: 'inherit',
                textAlign: 'left',
                cursor: 'pointer',
              }}
            >
              <Flex align="center" gap={8} wrap="wrap" style={{ minWidth: 0 }}>
                {isExpanded ? (
                  <DownOutlined style={{ fontSize: 11, color: token.colorTextTertiary }} />
                ) : (
                  <RightOutlined style={{ fontSize: 11, color: token.colorTextTertiary }} />
                )}
                <ChannelTag channel={conversation.channel} />
                <Typography.Text strong style={{ fontSize: 13 }}>
                  {title}
                </Typography.Text>
                {conversation.durationSeconds ? (
                  <Tag style={{ marginInlineEnd: 0 }}>
                    Duration {formatDuration(conversation.durationSeconds)}
                  </Tag>
                ) : null}
                {conversation.messageCount ? (
                  <Tag style={{ marginInlineEnd: 0 }}>{conversation.messageCount} messages</Tag>
                ) : null}
              </Flex>
              <Typography.Text type="secondary" style={{ fontSize: 12, flexShrink: 0 }}>
                {timestamp ? formatDateTime(timestamp) : ''}
              </Typography.Text>
            </button>

            {conversation.summary ? (
              <div style={{ padding: '0 12px 10px 31px' }}>
                <Typography.Paragraph
                  type="secondary"
                  style={{ margin: 0, fontSize: 12.5 }}
                  ellipsis={isExpanded ? undefined : { rows: 2 }}
                >
                  {conversation.summary}
                </Typography.Paragraph>
              </div>
            ) : null}

            {isExpanded ? <LeadConversationDetail conversation={conversation} /> : null}
          </div>
        )
      })}
    </Flex>
  )
}
