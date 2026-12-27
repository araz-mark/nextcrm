import { CaretRightOutlined, DownloadOutlined, PauseOutlined } from '@ant-design/icons'
import { App as AntApp, Button, Flex, Tooltip, Typography } from 'antd'
import { useEffect, useRef, useState } from 'react'
import { formatDuration } from '@/features/inbox/helpers'

interface VoiceNotePlayerProps {
  durationSeconds: number
  /** Full conversation recording URL; when present playback uses real audio. */
  src?: string | null
  /** Offset in the recording where this turn starts (seconds). */
  startAtSeconds?: number
  onDownload: () => void
}

/** Deterministic waveform silhouette; heights are percentages of the track. */
const WAVEFORM_BARS = [
  38, 62, 45, 78, 55, 92, 48, 68, 40, 84, 58, 72, 44, 90, 52, 66, 36, 80, 50, 74, 42, 88, 60, 70, 46,
  82, 54, 64,
]

/**
 * Voice-note player. When a conversation recording URL is available playback
 * uses a hidden `<audio>` element seeked to the turn's start offset; otherwise
 * it falls back to simulated playback against the message duration (legacy
 * mock notes without media).
 */
export function VoiceNotePlayer({
  durationSeconds,
  src = null,
  startAtSeconds = 0,
  onDownload,
}: VoiceNotePlayerProps) {
  const { message: messageApi } = AntApp.useApp()
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const pendingSeekRef = useRef(false)
  const simulatedElapsedRef = useRef(0)
  const [isPlaying, setIsPlaying] = useState(false)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)

  const hasRealAudio = Boolean(src)
  const safeDuration = Math.max(0, durationSeconds)
  const safeStart = Math.max(0, startAtSeconds)

  // MessageBubble keys this component by recording URL, so a new recording
  // remounts fresh instead of needing a prop-change reset effect.
  // Simulated fallback used only when no recording URL exists.
  useEffect(() => {
    if (hasRealAudio || !isPlaying) {
      return
    }

    const startedAt = Date.now()
    const startElapsed = simulatedElapsedRef.current
    const remainingMs = Math.max(0, (safeDuration - startElapsed) * 1000)

    const progressTimer = window.setInterval(() => {
      const next = Math.min(startElapsed + (Date.now() - startedAt) / 1000, safeDuration)
      simulatedElapsedRef.current = next
      setElapsedSeconds(next)
    }, 200)

    const endTimer = window.setTimeout(() => {
      simulatedElapsedRef.current = safeDuration
      setElapsedSeconds(safeDuration)
      setIsPlaying(false)
    }, remainingMs)

    return () => {
      window.clearInterval(progressTimer)
      window.clearTimeout(endTimer)
    }
  }, [hasRealAudio, isPlaying, safeDuration])

  const seekToTurnStart = (audio: HTMLAudioElement) => {
    const targetStart =
      Number.isFinite(audio.duration) && audio.duration > 0
        ? Math.min(safeStart, Math.max(0, audio.duration - 0.05))
        : safeStart
    audio.currentTime = targetStart
    setElapsedSeconds(0)
  }

  const startRealPlayback = () => {
    const audio = audioRef.current
    if (!audio) {
      return
    }
    const inTurn =
      audio.currentTime >= safeStart - 0.1 &&
      (safeDuration <= 0 || audio.currentTime < safeStart + safeDuration - 0.05)
    if (!inTurn) {
      if (audio.readyState >= 1) {
        seekToTurnStart(audio)
      } else {
        pendingSeekRef.current = true
      }
    }
    const playPromise = audio.play()
    if (playPromise) {
      playPromise.catch(() => {
        pendingSeekRef.current = false
        messageApi.error('Could not play the recording')
      })
    }
  }

  const handleToggle = () => {
    if (hasRealAudio) {
      const audio = audioRef.current
      if (!audio) {
        return
      }
      if (isPlaying) {
        audio.pause()
        return
      }
      startRealPlayback()
      return
    }

    if (safeDuration <= 0) {
      return
    }
    if (!isPlaying && simulatedElapsedRef.current >= safeDuration) {
      simulatedElapsedRef.current = 0
      setElapsedSeconds(0)
    }
    setIsPlaying((value) => !value)
  }

  const handleLoadedMetadata = () => {
    const audio = audioRef.current
    if (!audio || !pendingSeekRef.current) {
      return
    }
    pendingSeekRef.current = false
    seekToTurnStart(audio)
  }

  const handleTimeUpdate = () => {
    const audio = audioRef.current
    if (!audio) {
      return
    }
    const elapsed = Math.max(0, audio.currentTime - safeStart)
    if (safeDuration > 0 && elapsed >= safeDuration) {
      audio.pause()
      setElapsedSeconds(safeDuration)
      return
    }
    setElapsedSeconds(safeDuration > 0 ? Math.min(elapsed, safeDuration) : elapsed)
  }

  const totalForProgress = safeDuration > 0 ? safeDuration : Math.max(elapsedSeconds, 1)
  const progressRatio =
    totalForProgress > 0
      ? Math.min(Math.max(elapsedSeconds / totalForProgress, 0), 1)
      : 0

  return (
    <div className="inbox-voice">
      {hasRealAudio ? (
        <audio
          ref={audioRef}
          src={src ?? undefined}
          preload="none"
          onPlay={() => setIsPlaying(true)}
          onPause={() => setIsPlaying(false)}
          onEnded={() => {
            setIsPlaying(false)
            setElapsedSeconds((previous) => (safeDuration > 0 ? safeDuration : previous))
          }}
          onTimeUpdate={handleTimeUpdate}
          onLoadedMetadata={handleLoadedMetadata}
          onError={() => {
            pendingSeekRef.current = false
            setIsPlaying(false)
          }}
        />
      ) : null}
      <Flex align="center" gap={10}>
        <Button
          type="primary"
          shape="circle"
          size="small"
          className="inbox-voice__play"
          icon={isPlaying ? <PauseOutlined /> : <CaretRightOutlined />}
          onClick={handleToggle}
          aria-label={isPlaying ? 'Pause voice note' : 'Play voice note'}
        />
        <div className="inbox-voice__waveform" aria-hidden="true">
          {WAVEFORM_BARS.map((height, index) => {
            const barRatio = (index + 0.5) / WAVEFORM_BARS.length
            const isPlayed = barRatio <= progressRatio
            return (
              <span
                key={index}
                className={`inbox-voice__bar${isPlayed ? ' inbox-voice__bar--played' : ''}`}
                style={{ height: `${height}%` }}
              />
            )
          })}
        </div>
        <Tooltip title="Download voice note">
          <Button
            type="text"
            size="small"
            icon={<DownloadOutlined />}
            onClick={onDownload}
            aria-label="Download voice note"
          />
        </Tooltip>
      </Flex>
      <Typography.Text type="secondary" className="inbox-voice__time">
        {formatDuration(Math.floor(elapsedSeconds))} / {formatDuration(safeDuration)}
      </Typography.Text>
    </div>
  )
}
