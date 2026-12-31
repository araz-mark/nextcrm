import { AudioMutedOutlined, AudioOutlined, PhoneFilled, WhatsAppOutlined } from '@ant-design/icons'
import { Button, Flex, Modal, Spin, Tag, Tooltip, Typography, theme } from 'antd'
import { useEffect, useState } from 'react'
import './calls.css'

export interface WhatsAppCallDialerProps {
  open: boolean
  contactName?: string | null
  phone?: string | null
  onClose: () => void
}

/** Time the dialer shows "connecting" before switching to the live timer. */
const CONNECT_DELAY_MS = 2600

function formatCallClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds))
  const hours = Math.floor(safe / 3600)
  const minutes = Math.floor((safe % 3600) / 60)
  const seconds = safe % 60
  const paddedMinutes = String(minutes).padStart(2, '0')
  const paddedSeconds = String(seconds).padStart(2, '0')
  return hours > 0
    ? `${hours}:${paddedMinutes}:${paddedSeconds}`
    : `${paddedMinutes}:${paddedSeconds}`
}

interface DialerSessionProps {
  contactName?: string | null
  phone?: string | null
  onClose: () => void
}

/** Mounted only while the modal is open, so every call starts from a clean state. */
function DialerSession({ contactName, phone, onClose }: DialerSessionProps) {
  const { token } = theme.useToken()
  const [phase, setPhase] = useState<'connecting' | 'active'>('connecting')
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [muted, setMuted] = useState(false)

  useEffect(() => {
    const connectTimer = window.setTimeout(() => setPhase('active'), CONNECT_DELAY_MS)
    return () => window.clearTimeout(connectTimer)
  }, [])

  useEffect(() => {
    if (phase !== 'active') {
      return
    }
    const startedAt = Date.now()
    const ticker = window.setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000))
    }, 250)
    return () => window.clearInterval(ticker)
  }, [phase])

  const displayName = contactName?.trim() || phone?.trim() || 'Unknown contact'
  const isConnecting = phase === 'connecting'

  return (
    <div className="wa-dialer">
      <div className="wa-dialer__ring" style={{ color: token.colorSuccess }}>
        <span className="wa-dialer__pulse" aria-hidden="true" />
        <div className="wa-dialer__avatar" style={{ backgroundColor: token.colorSuccessBg }}>
          <WhatsAppOutlined />
        </div>
      </div>

      <Flex vertical align="center" gap={2}>
        <Typography.Text
          type="secondary"
          style={{ fontSize: 11, letterSpacing: 0.6, textTransform: 'uppercase' }}
        >
          WhatsApp call
        </Typography.Text>
        <Typography.Text strong style={{ fontSize: 18 }}>
          {displayName}
        </Typography.Text>
        {phone ? (
          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
            {phone}
          </Typography.Text>
        ) : null}
      </Flex>

      {isConnecting ? (
        <Flex align="center" justify="center" gap={8} style={{ minHeight: 58 }}>
          <Spin size="small" />
          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
            Connecting call via WhatsApp…
          </Typography.Text>
        </Flex>
      ) : (
        <Flex vertical align="center" justify="center" gap={4} style={{ minHeight: 58 }}>
          <Tag color="success" style={{ marginInlineEnd: 0 }}>
            Call in progress
          </Tag>
          <Typography.Text
            strong
            style={{ fontSize: 26, letterSpacing: 1, fontVariantNumeric: 'tabular-nums' }}
            aria-live="polite"
          >
            {formatCallClock(elapsedSeconds)}
          </Typography.Text>
        </Flex>
      )}

      <Flex align="center" className="wa-dialer__actions">
        <Flex vertical align="center" gap={6}>
          <Tooltip title={muted ? 'Unmute' : 'Mute'}>
            <Button
              shape="circle"
              size="large"
              type={muted ? 'primary' : 'default'}
              icon={muted ? <AudioMutedOutlined /> : <AudioOutlined />}
              onClick={() => setMuted((value) => !value)}
              aria-label={muted ? 'Unmute call' : 'Mute call'}
            />
          </Tooltip>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            {muted ? 'Muted' : 'Mute'}
          </Typography.Text>
        </Flex>
        <Flex vertical align="center" gap={6}>
          <Tooltip title="End call">
            <Button
              danger
              type="primary"
              shape="circle"
              size="large"
              icon={<PhoneFilled style={{ transform: 'rotate(135deg)' }} />}
              onClick={onClose}
              aria-label="End call"
            />
          </Tooltip>
          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
            End call
          </Typography.Text>
        </Flex>
      </Flex>

      <Typography.Text type="secondary" style={{ fontSize: 11 }}>
        Preview dialer — live calls will connect through the WhatsApp Call API.
      </Typography.Text>
    </div>
  )
}

/**
 * Simulated WhatsApp call dialog: shows connecting state, then an active call
 * timer. Swap the timer body for the real WhatsApp Call API once available.
 */
export function WhatsAppCallDialer({
  open,
  contactName = null,
  phone = null,
  onClose,
}: WhatsAppCallDialerProps) {
  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      closable={false}
      centered
      width={360}
      destroyOnHidden
      maskClosable={false}
      keyboard={false}
    >
      {open ? <DialerSession contactName={contactName} phone={phone} onClose={onClose} /> : null}
    </Modal>
  )
}
