import { theme } from 'antd'

interface RatioBarProps {
  /** Fill share, 0..100. */
  percent: number
  color?: string
  height?: number
}

/** Thin horizontal progress bar shared by every distribution and ratio cell. */
export function RatioBar({ percent, color, height = 6 }: RatioBarProps) {
  const { token } = theme.useToken()
  const clamped = Math.max(0, Math.min(100, percent))

  return (
    <div
      style={{
        width: '100%',
        height,
        borderRadius: 999,
        background: token.colorFillTertiary,
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          width: `${clamped}%`,
          height: '100%',
          borderRadius: 999,
          background: color ?? token.colorPrimary,
          transition: 'width 0.3s ease',
        }}
      />
    </div>
  )
}
