import {
  AudioOutlined,
  CloseOutlined,
  FileTextOutlined,
  PaperClipOutlined,
  SendOutlined,
} from '@ant-design/icons'
import { App as AntApp, Button, Flex, Input, Tooltip, Typography } from 'antd'
import { useRef, useState } from 'react'
import type { ChangeEvent, KeyboardEvent as ReactKeyboardEvent } from 'react'
import { formatFileSize } from '@/features/inbox/helpers'
import type { OutgoingMessageInput } from '@/features/inbox/types'

interface MessageComposerProps {
  onSend: (input: OutgoingMessageInput) => void
  disabled?: boolean
  disabledPlaceholder?: string
}

/** Reply box: Enter sends, Shift+Enter adds a new line, files attach locally for now. */
export function MessageComposer({
  onSend,
  disabled = false,
  disabledPlaceholder = 'This conversation is closed',
}: MessageComposerProps) {
  const { message: messageApi } = AntApp.useApp()
  const [value, setValue] = useState('')
  const [pendingFile, setPendingFile] = useState<File | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const canSend = !disabled && (value.trim().length > 0 || pendingFile !== null)

  const clearPendingFile = () => {
    setPendingFile(null)
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  const submit = () => {
    if (!canSend) {
      return
    }
    onSend({ body: value.trim(), file: pendingFile })
    setValue('')
    clearPendingFile()
  }

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      submit()
    }
  }

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null
    if (file) {
      setPendingFile(file)
    }
  }

  return (
    <div className="inbox-composer">
      <input ref={fileInputRef} type="file" hidden onChange={handleFileChange} />

      <div className="inbox-composer__box">
        {pendingFile ? (
          <Flex align="center" gap={8} className="inbox-composer__attachment">
            <FileTextOutlined />
            <Typography.Text ellipsis style={{ flex: 1, minWidth: 0, fontSize: 12 }}>
              {pendingFile.name}
            </Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 11, flexShrink: 0 }}>
              {formatFileSize(pendingFile.size)}
            </Typography.Text>
            <Button
              type="text"
              size="small"
              icon={<CloseOutlined />}
              onClick={clearPendingFile}
              disabled={disabled}
              aria-label="Remove attachment"
            />
          </Flex>
        ) : null}

        <Input.TextArea
          variant="borderless"
          className="inbox-composer__input"
          autoSize={{ minRows: 3, maxRows: 6 }}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={disabled ? disabledPlaceholder : 'Write a reply…'}
          aria-label="Message"
          disabled={disabled}
        />
      </div>

      <div className="inbox-composer__actions">
        <div className="inbox-composer__tools">
          <Tooltip title="Attach file">
            <Button
              icon={<PaperClipOutlined />}
              onClick={() => fileInputRef.current?.click()}
              disabled={disabled}
              aria-label="Attach file"
            />
          </Tooltip>
          <Tooltip title="Record voice note">
            <Button
              icon={<AudioOutlined />}
              onClick={() =>
                messageApi.info('Voice recording will be available once channel connectors are live.')
              }
              disabled={disabled}
              aria-label="Record voice note"
            />
          </Tooltip>
        </div>

        <Typography.Text type="secondary" className="inbox-composer__hint">
          Enter to send · Shift + Enter for a new line
        </Typography.Text>

        <Button type="primary" icon={<SendOutlined />} disabled={!canSend} onClick={submit}>
          Send
        </Button>
      </div>
    </div>
  )
}
