import { Skeleton, theme } from 'antd'
import { EmptyState } from '@/components/ui/EmptyState'
import type { DashboardFunnelRow } from '@/features/dashboard/types'
import { formatNumber } from '@/lib/utils/format'
import { brand } from '@/theme/brand'
import { typography } from '@/theme/tokens'

interface PipelineFunnelProps {
  rows: DashboardFunnelRow[]
  loading?: boolean
}

const VIEW_WIDTH = 340
const ROW_HEIGHT = 46
const ROW_GAP = 4
const MAX_BAND_WIDTH = 300
const MIN_BAND_WIDTH = 124
const CENTER_X = VIEW_WIDTH / 2
const NAME_MAX_LENGTH = 18

function truncateName(name: string): string {
  if (name.length <= NAME_MAX_LENGTH) {
    return name
  }
  return `${name.slice(0, NAME_MAX_LENGTH - 1)}…`
}

function formatPercentLabel(percent: number): string {
  return `${Number.isInteger(percent) ? percent : Math.round(percent * 10) / 10}%`
}

/**
 * Open leads per pipeline stage as a stacked funnel: each band is a centered
 * trapezoid whose width reflects the stage's count (relative to the largest
 * stage) and tapers into the next stage's width. Zero-count stages stay visible
 * as muted bands so the full pipeline always reads top to bottom.
 */
export function PipelineFunnel({ rows, loading = false }: PipelineFunnelProps) {
  const { token } = theme.useToken()

  if (loading) {
    return <Skeleton active paragraph={{ rows: 7 }} />
  }

  if (rows.length === 0) {
    return (
      <EmptyState
        title="No pipeline stages yet"
        description="Add stages to your pipeline to see the funnel."
      />
    )
  }

  const maxCount = rows.reduce((max, row) => Math.max(max, row.count), 0)
  const widths = rows.map((row) => {
    if (maxCount <= 0) {
      return MIN_BAND_WIDTH
    }
    return MIN_BAND_WIDTH + (MAX_BAND_WIDTH - MIN_BAND_WIDTH) * (row.count / maxCount)
  })
  const viewHeight = rows.length * ROW_HEIGHT + (rows.length - 1) * ROW_GAP

  return (
    <svg
      viewBox={`0 0 ${VIEW_WIDTH} ${viewHeight}`}
      role="img"
      aria-label="Open leads per pipeline stage funnel"
      style={{
        width: '100%',
        maxWidth: 420,
        height: 'auto',
        display: 'block',
        margin: '0 auto',
      }}
    >
      <defs>
        <linearGradient
          id="pipeline-funnel-fill"
          x1="0"
          y1="0"
          x2="0"
          y2={viewHeight}
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor={token.colorPrimary} />
          <stop offset="100%" stopColor={token.colorPrimaryActive} />
        </linearGradient>
      </defs>
      {rows.map((row, index) => {
        const y = index * (ROW_HEIGHT + ROW_GAP)
        const topWidth = widths[index] ?? MIN_BAND_WIDTH
        const bottomWidth =
          index < rows.length - 1
            ? (widths[index + 1] ?? MIN_BAND_WIDTH)
            : Math.max(MIN_BAND_WIDTH * 0.75, topWidth * 0.72)
        const points = [
          `${CENTER_X - topWidth / 2},${y}`,
          `${CENTER_X + topWidth / 2},${y}`,
          `${CENTER_X + bottomWidth / 2},${y + ROW_HEIGHT}`,
          `${CENTER_X - bottomWidth / 2},${y + ROW_HEIGHT}`,
        ].join(' ')
        const isActive = row.count > 0
        const textColor = isActive ? brand.onPrimaryColor : token.colorTextSecondary
        return (
          <g key={row.key}>
            <polygon
              points={points}
              fill={isActive ? 'url(#pipeline-funnel-fill)' : token.colorFillTertiary}
              stroke={isActive ? 'none' : token.colorBorderSecondary}
              strokeWidth={isActive ? 0 : 1}
            />
            <text
              x={CENTER_X}
              y={y + ROW_HEIGHT / 2 - 3}
              textAnchor="middle"
              fontSize={typography.size.small}
              fontWeight={600}
              fill={textColor}
            >
              {truncateName(row.name)}
            </text>
            <text
              x={CENTER_X}
              y={y + ROW_HEIGHT / 2 + 12}
              textAnchor="middle"
              fontSize={typography.size.caption}
              fill={textColor}
              fillOpacity={0.8}
            >
              {`${formatNumber(row.count)} · ${formatPercentLabel(row.percent)}`}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
