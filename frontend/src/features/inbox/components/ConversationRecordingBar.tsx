import { DownloadOutlined, ReloadOutlined } from '@ant-design/icons'
import { Alert, Button, Flex, Spin, Tag, Tooltip, Typography } from 'antd'
import { useState } from 'react'
import {
  downloadFromUrl,
  formatDuration,
  formatFileSize,
  isEmptyRecordingSize,
} from '@/features/inbox/helpers'
import type { InboxAudioStatus } from '@/features/inbox/types'

interface ConversationRecordingBarProps {
  audioStatus?: InboxAudioStatus
  recordingUrl?: string | null
  audioError?: string | null
  audioSizeBytes?: number | null
  durationSeconds?: number | null
  syncing?: boolean
  onSync?: () => void
}

/** Conversation-level recording status and player; hidden when audio is off. */
export function ConversationRecordingBar({
  audioStatus = 'none',
  recordingUrl = null,
  audioError = null,
  audioSizeBytes = null,
  durationSeconds = null,
  syncing = false,
  onSync,
}: ConversationRecordingBarProps) {
  // Tracks the recording URL that turned out to be silent/zero-length so a
  // different conversation URL naturally resets the hidden state.
  const [emptyRecordingUrl, setEmptyRecordingUrl] = useState<string | null>(null)

  if (audioStatus === 'none') {
    return null
  }

  if (audioStatus === 'pending') {
    return (
      <div className="inbox-recording inbox-recording--pending">
        <Flex align="center" gap={8}>
          <Spin size="small" />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Conversation recording is being prepared…
          </Typography.Text>
        </Flex>
      </div>
    )
  }

  if (audioStatus === 'failed') {
    return (
      <div className="inbox-recording">
        <Alert
          type="warning"
          showIcon
          message="Recording could not be downloaded"
          description={audioError ?? 'ElevenLabs did not return audio for this conversation yet.'}
          action={
            onSync ? (
              <Button
                size="small"
                icon={<ReloadOutlined />}
                loading={syncing}
                onClick={onSync}
              >
                Retry
              </Button>
            ) : undefined
          }
        />
      </div>
    )
  }

  if (
    isEmptyRecordingSize(audioSizeBytes) ||
    (recordingUrl !== null && emptyRecordingUrl === recordingUrl)
  ) {
    return null
  }

  return (
    <div className="inbox-recording">
      <Flex align="center" gap={10} wrap>
        <Tag color="green" style={{ marginInlineEnd: 0 }}>
          Recording
        </Tag>
        {durationSeconds ? (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {formatDuration(durationSeconds)}
          </Typography.Text>
        ) : null}
        {audioSizeBytes ? (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {formatFileSize(audioSizeBytes)}
          </Typography.Text>
        ) : null}
        {recordingUrl ? (
          <Tooltip title="Download recording">
            <Button
              type="text"
              size="small"
              icon={<DownloadOutlined />}
              style={{ marginInlineStart: 'auto' }}
              onClick={() => downloadFromUrl(recordingUrl, 'conversation-recording.mp3')}
              aria-label="Download recording"
            />
          </Tooltip>
        ) : null}
      </Flex>
      {recordingUrl ? (
        <audio
          className="inbox-recording__audio"
          controls
          preload="metadata"
          src={recordingUrl}
          onLoadedMetadata={(event) => {
            const { duration } = event.currentTarget
            // Text-only chats return a silent stub that reports 0:00 / no duration.
            if (Number.isNaN(duration) || duration <= 0) {
              setEmptyRecordingUrl(recordingUrl)
            }
          }}
          onError={() => setEmptyRecordingUrl(recordingUrl)}
        />
      ) : (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Recording is stored, but a playback link could not be resolved.
        </Typography.Text>
      )}
    </div>
  )
}
