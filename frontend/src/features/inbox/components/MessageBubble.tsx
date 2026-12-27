import {
  CheckOutlined,
  DownloadOutlined,
  FilePdfOutlined,
  FileTextOutlined,
} from '@ant-design/icons'
import { App as AntApp, Button, Flex, Tooltip, Typography } from 'antd'
import { VoiceNotePlayer } from '@/features/inbox/components/VoiceNotePlayer'
import {
  downloadFromUrl,
  formatFileSize,
  formatMessageTime,
  getFileExtension,
} from '@/features/inbox/helpers'
import type { InboxMessage } from '@/features/inbox/types'

interface MessageBubbleProps {
  message: InboxMessage
  senderName: string
  /** Conversation recording URL; voice notes seek to their turn offset. */
  recordingUrl?: string | null
}

/** One chat bubble — handles plain text, file attachments and voice notes. */
export function MessageBubble({ message, senderName, recordingUrl = null }: MessageBubbleProps) {
  const { message: messageApi } = AntApp.useApp()
  const isOutbound = message.direction === 'outbound'
  const attachment = message.attachment
  const extension = attachment ? getFileExtension(attachment.fileName) : ''
  const isPdf = extension === 'PDF'

  const handleDownload = () => {
    if (message.kind === 'voice' && recordingUrl) {
      downloadFromUrl(recordingUrl, `conversation-${message.id}.mp3`)
      return
    }
    if (attachment?.url) {
      downloadFromUrl(attachment.url, attachment.fileName)
      return
    }
    messageApi.info('Download is not available for this attachment.')
  }

  return (
    <div
      className={`inbox-message-row inbox-message-row--${isOutbound ? 'outbound' : 'inbound'}`}
    >
      <div className={`inbox-bubble inbox-bubble--${isOutbound ? 'outbound' : 'inbound'}`}>
        {!isOutbound ? (
          <Typography.Text type="secondary" className="inbox-bubble__sender">
            {senderName}
          </Typography.Text>
        ) : null}

        {message.kind === 'text' ? (
          <Typography.Text className="inbox-bubble__text">{message.body}</Typography.Text>
        ) : null}

        {message.kind === 'file' && attachment ? (
          <div className="inbox-file-card">
            <Flex align="center" gap={10} style={{ minWidth: 0 }}>
              <div className="inbox-file-card__icon">
                {isPdf ? <FilePdfOutlined /> : <FileTextOutlined />}
              </div>
              <Flex vertical style={{ minWidth: 0, flex: 1 }}>
                <Typography.Text strong ellipsis className="inbox-file-card__name">
                  {attachment.fileName}
                </Typography.Text>
                <Typography.Text type="secondary" className="inbox-file-card__meta">
                  {extension}
                  {attachment.sizeBytes !== null
                    ? ` · ${formatFileSize(attachment.sizeBytes)}`
                    : ''}
                </Typography.Text>
              </Flex>
              <Tooltip title="Download">
                <Button
                  type="text"
                  size="small"
                  icon={<DownloadOutlined />}
                  onClick={handleDownload}
                  aria-label={`Download ${attachment.fileName}`}
                />
              </Tooltip>
            </Flex>
            {message.body ? (
              <Typography.Text className="inbox-bubble__text inbox-file-card__caption">
                {message.body}
              </Typography.Text>
            ) : null}
          </div>
        ) : null}

        {message.kind === 'voice' ? (
          <VoiceNotePlayer
            key={recordingUrl ?? 'simulated'}
            durationSeconds={message.durationSeconds ?? 0}
            src={recordingUrl}
            startAtSeconds={message.audioStartSeconds ?? 0}
            onDownload={handleDownload}
          />
        ) : null}

        <div className="inbox-bubble__meta">
          <Typography.Text type="secondary" className="inbox-bubble__time">
            {formatMessageTime(message.sentAt)}
          </Typography.Text>
          {isOutbound ? (
            <span
              className="inbox-bubble__ticks"
              aria-label={message.status === 'read' ? 'Read' : 'Sent'}
            >
              <CheckOutlined />
            </span>
          ) : null}
        </div>
      </div>
    </div>
  )
}
