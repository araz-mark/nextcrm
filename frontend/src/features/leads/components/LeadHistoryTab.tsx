import {
  ArrowRightOutlined,
  CalendarOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
  EditOutlined,
  HistoryOutlined,
  MessageOutlined,
  PaperClipOutlined,
  PhoneOutlined,
  ReloadOutlined,
  SolutionOutlined,
  SwapOutlined,
  UserSwitchOutlined,
  WhatsAppOutlined,
} from '@ant-design/icons'
import { Flex, Tag, Timeline, Tooltip, Typography, theme } from 'antd'
import type { ReactNode } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { LEAD_EVENT_SOURCE_META } from '@/features/leads/constants'
import {
  formatChangeValue,
  formatDuration,
  leadFieldLabel,
  sortEventsNewestFirst,
} from '@/features/leads/helpers'
import type { LeadEvent } from '@/features/leads/types'
import { formatDateTime, formatRelative } from '@/lib/utils/format'

interface LeadHistoryTabProps {
  events: LeadEvent[]
}

interface EventVisual {
  label: string
  icon: ReactNode
  color: string
}

function prettifyEventType(eventType: string): string {
  const words = eventType.split(/[._]/).filter(Boolean)
  if (words.length === 0) {
    return eventType
  }
  return words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ')
}

/** Append-only lead journey rendered newest-first with field change diffs. */
export function LeadHistoryTab({ events }: LeadHistoryTabProps) {
  const { token } = theme.useToken()
  const sorted = sortEventsNewestFirst(events)

  const visualFor = (eventType: string): EventVisual => {
    switch (eventType) {
      case 'lead.created':
        return { label: 'Lead created', icon: <SolutionOutlined />, color: token.colorPrimary }
      case 'lead.updated':
        return { label: 'Lead updated', icon: <EditOutlined />, color: token.colorPrimary }
      case 'stage.changed':
        return { label: 'Stage changed', icon: <SwapOutlined />, color: token.colorInfo }
      case 'lead.assigned':
        return {
          label: 'Assignment changed',
          icon: <UserSwitchOutlined />,
          color: token.colorInfo,
        }
      case 'whatsapp.conversation_started':
        return {
          label: 'WhatsApp conversation started',
          icon: <WhatsAppOutlined />,
          color: token.colorSuccess,
        }
      case 'whatsapp.message':
        return { label: 'WhatsApp message', icon: <MessageOutlined />, color: token.colorSuccess }
      case 'call.completed':
      case 'whatsapp.call_completed':
        return {
          label: 'WhatsApp call completed',
          icon: <PhoneOutlined />,
          color: token.colorSuccess,
        }
      case 'note.added':
        return { label: 'Note added', icon: <MessageOutlined />, color: token.colorPrimary }
      case 'note.updated':
        return { label: 'Note updated', icon: <EditOutlined />, color: token.colorPrimary }
      case 'note.deleted':
        return { label: 'Note deleted', icon: <DeleteOutlined />, color: token.colorTextSecondary }
      case 'document.uploaded':
        return { label: 'Document uploaded', icon: <PaperClipOutlined />, color: token.colorWarning }
      case 'document.deleted':
        return {
          label: 'Document removed',
          icon: <PaperClipOutlined />,
          color: token.colorTextSecondary,
        }
      case 'lead.closed':
        return { label: 'Lead closed', icon: <CloseCircleOutlined />, color: token.colorTextSecondary }
      case 'lead.reopened':
        return { label: 'Lead reopened', icon: <ReloadOutlined />, color: token.colorSuccess }
      case 'lead.won':
        return {
          label: 'Lead marked as won',
          icon: <CheckCircleOutlined />,
          color: token.colorSuccess,
        }
      case 'followup.scheduled':
        return { label: 'Follow-up scheduled', icon: <CalendarOutlined />, color: token.colorWarning }
      default:
        return {
          label: prettifyEventType(eventType),
          icon: <HistoryOutlined />,
          color: token.colorTextSecondary,
        }
    }
  }

  if (sorted.length === 0) {
    return (
      <EmptyState
        title="No history yet"
        description="Events like stage changes, calls, notes and document uploads will appear here."
      />
    )
  }

  return (
    <Timeline
      style={{ paddingTop: 4 }}
      items={sorted.map((event) => {
        const visual = visualFor(event.eventType)
        const sourceMeta = LEAD_EVENT_SOURCE_META[event.eventSource]
        const changes = event.payload.changes ?? []

        return {
          dot: <span style={{ fontSize: 14, color: visual.color }}>{visual.icon}</span>,
          children: (
            <div style={{ paddingBottom: 4 }}>
              <Flex justify="space-between" align="center" gap={8} wrap="wrap">
                <Flex align="center" gap={8} wrap="wrap">
                  <Typography.Text strong style={{ fontSize: 13 }}>
                    {visual.label}
                  </Typography.Text>
                  <Tag
                    color={sourceMeta.color}
                    style={{ marginInlineEnd: 0, fontSize: 11, lineHeight: '18px' }}
                  >
                    {sourceMeta.label}
                  </Tag>
                  {event.durationSeconds !== null ? (
                    <Tag color="green" style={{ marginInlineEnd: 0, fontSize: 11, lineHeight: '18px' }}>
                      Duration {formatDuration(event.durationSeconds)}
                    </Tag>
                  ) : null}
                </Flex>
                <Tooltip title={formatDateTime(event.occurredAt)}>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {formatRelative(event.occurredAt)}
                  </Typography.Text>
                </Tooltip>
              </Flex>

              {event.description ? (
                <Typography.Text style={{ display: 'block', marginTop: 4, fontSize: 13 }}>
                  {event.description}
                </Typography.Text>
              ) : null}

              {changes.length > 0 ? (
                <Flex
                  vertical
                  gap={6}
                  style={{
                    marginTop: 8,
                    padding: '8px 10px',
                    background: token.colorFillQuaternary,
                    border: `1px solid ${token.colorBorderSecondary}`,
                    borderRadius: token.borderRadius,
                  }}
                >
                  {changes.map((change, index) => {
                    const hasFrom = change.from !== null && change.from !== ''
                    return (
                      <Flex
                        key={`${change.field}-${index}`}
                        align="center"
                        gap={6}
                        wrap="wrap"
                        style={{ fontSize: 12 }}
                      >
                        <Typography.Text
                          type="secondary"
                          style={{ fontSize: 12, minWidth: 110 }}
                        >
                          {leadFieldLabel(change.field)}
                        </Typography.Text>
                        {hasFrom ? (
                          <Typography.Text delete type="secondary" style={{ fontSize: 12 }}>
                            {formatChangeValue(change.from)}
                          </Typography.Text>
                        ) : (
                          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            —
                          </Typography.Text>
                        )}
                        <ArrowRightOutlined
                          style={{ fontSize: 10, color: token.colorTextTertiary }}
                        />
                        <Typography.Text strong style={{ fontSize: 12 }}>
                          {formatChangeValue(change.to)}
                        </Typography.Text>
                      </Flex>
                    )
                  })}
                </Flex>
              ) : null}

              {event.actorName || event.externalId ? (
                <Flex align="center" gap={12} wrap="wrap" style={{ marginTop: 6 }}>
                  {event.actorName ? (
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      by {event.actorName}
                    </Typography.Text>
                  ) : null}
                  {event.externalId ? (
                    <Typography.Text
                      type="secondary"
                      copyable={{ text: event.externalId, tooltips: ['Copy reference', 'Copied'] }}
                      style={{ fontSize: 12 }}
                    >
                      Ref: {event.externalId}
                    </Typography.Text>
                  ) : null}
                </Flex>
              ) : null}
            </div>
          ),
        }
      })}
    />
  )
}
