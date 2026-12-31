import { Flex, Skeleton, Typography, theme } from 'antd'
import dayjs from 'dayjs'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { PointerEvent as ReactPointerEvent } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import type { DashboardTrendPoint, TrendGranularity } from '@/features/dashboard/types'
import { formatNumber } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

interface TrendLineChartProps {
  points: DashboardTrendPoint[]
  granularity: TrendGranularity
  loading?: boolean
  /** Override a series name in the legend and tooltip (e.g. "Leads Created"). */
  seriesLabels?: Partial<Record<SeriesKey, string>>
}

type SeriesKey = 'leads' | 'sales' | 'lost'

const SERIES: { key: SeriesKey; label: string }[] = [
  { key: 'leads', label: 'Leads' },
  { key: 'sales', label: 'Sales' },
  { key: 'lost', label: 'Lost' },
]

const CHART_HEIGHT = 300
const MARGIN = { top: 16, right: 28, bottom: 30, left: 46 }
const Y_TICKS = 4
const LABEL_MIN_SPACING = 72

/** Measures the chart container so the SVG renders at crisp 1:1 pixel sizes. */
function useContainerWidth() {
  const ref = useRef<HTMLDivElement | null>(null)
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const element = ref.current
    if (!element) {
      return
    }
    const observer = new ResizeObserver((entries) => {
      setWidth(Math.round(entries[0]?.contentRect.width ?? 0))
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  return { ref, width }
}

/** Round the axis step up to 1/2/5 × a power of ten so ticks stay whole numbers. */
function niceStep(raw: number): number {
  if (!Number.isFinite(raw) || raw <= 1) {
    return 1
  }
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const normalized = raw / magnitude
  const nice = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10
  return nice * magnitude
}

function formatBucketLabel(periodStart: string, granularity: TrendGranularity): string {
  const value = dayjs(periodStart)
  switch (granularity) {
    case 'hour':
      return value.format('HH:mm')
    case 'day':
    case 'week':
      return value.format('DD MMM')
    case 'month':
      return value.format('MMM YY')
  }
}

function formatTooltipLabel(periodStart: string, granularity: TrendGranularity): string {
  const value = dayjs(periodStart)
  switch (granularity) {
    case 'hour':
      return value.format('DD MMM YYYY, HH:mm')
    case 'day':
      return value.format('ddd, DD MMM YYYY')
    case 'week':
      return `Week of ${value.format('DD MMM YYYY')}`
    case 'month':
      return value.format('MMMM YYYY')
  }
}

/**
 * Multi-series line chart (leads created vs sales vs lost) drawn as a custom
 * SVG so no chart dependency is needed. Includes y/x axes, legend, hover guide
 * with exact counts, and empty/loading states.
 */
export function TrendLineChart({
  points,
  granularity,
  loading = false,
  seriesLabels,
}: TrendLineChartProps) {
  const { token } = theme.useToken()
  const { ref, width } = useContainerWidth()
  const [hoverIndex, setHoverIndex] = useState<number | null>(null)
  const series = useMemo(
    () =>
      SERIES.map((item) => ({
        ...item,
        label: seriesLabels?.[item.key] ?? item.label,
      })),
    [seriesLabels],
  )

  const seriesColors = useMemo<Record<SeriesKey, string>>(
    () => ({
      leads: token.colorPrimaryText,
      sales: token.colorSuccess,
      lost: token.colorError,
    }),
    [token.colorPrimaryText, token.colorSuccess, token.colorError],
  )

  const maxValue = useMemo(
    () => points.reduce((max, point) => Math.max(max, point.leads, point.sales, point.lost), 0),
    [points],
  )

  const step = niceStep(maxValue / Y_TICKS)
  const yMax = step * Y_TICKS
  const hasChart = points.length > 0 && maxValue > 0

  const plotWidth = Math.max(width - MARGIN.left - MARGIN.right, 1)
  const plotHeight = CHART_HEIGHT - MARGIN.top - MARGIN.bottom

  const xAt = (index: number): number => {
    if (points.length <= 1) {
      return MARGIN.left + plotWidth / 2
    }
    return MARGIN.left + (index / (points.length - 1)) * plotWidth
  }
  const yAt = (value: number): number => MARGIN.top + plotHeight - (value / yMax) * plotHeight

  // Pick tick and label steps from the viewport so the x axis stays readable.
  const labelEvery = Math.max(
    1,
    Math.ceil(points.length / Math.max(2, Math.floor(plotWidth / LABEL_MIN_SPACING))),
  )
  const labeledIndexes = new Set<number>()
  for (let index = 0; index < points.length; index += labelEvery) {
    labeledIndexes.add(index)
  }
  const lastIndex = points.length - 1
  if (lastIndex > 0 && !labeledIndexes.has(lastIndex)) {
    const previousShown = Math.floor(lastIndex / labelEvery) * labelEvery
    if (lastIndex - previousShown >= Math.max(1, Math.round(labelEvery / 2))) {
      labeledIndexes.add(lastIndex)
    }
  }

  const safeHoverIndex =
    hoverIndex !== null && hoverIndex < points.length ? hoverIndex : null
  const hoveredPoint = safeHoverIndex !== null ? points[safeHoverIndex] : undefined
  const hoverX = safeHoverIndex !== null ? xAt(safeHoverIndex) : 0
  const tooltipOnLeft = hoverX > width / 2

  const handlePointerMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (points.length === 0) {
      return
    }
    const rect = event.currentTarget.getBoundingClientRect()
    const relative = (event.clientX - rect.left - MARGIN.left) / plotWidth
    const clamped = Math.min(1, Math.max(0, relative))
    setHoverIndex(Math.round(clamped * (points.length - 1)))
  }

  return (
    <div>
      {hasChart && !loading ? (
        <Flex gap={16} wrap style={{ marginBottom: 4 }}>
          {series.map((item) => (
            <Flex key={item.key} align="center" gap={6}>
              <span
                style={{
                  width: 10,
                  height: 10,
                  borderRadius: 999,
                  background: seriesColors[item.key],
                  display: 'inline-block',
                }}
              />
              <Typography.Text type="secondary" style={{ fontSize: typography.size.small }}>
                {item.label}
              </Typography.Text>
            </Flex>
          ))}
        </Flex>
      ) : null}

      <div ref={ref} style={{ position: 'relative', width: '100%', minHeight: CHART_HEIGHT }}>
        {loading ? (
          <Skeleton active paragraph={{ rows: 7 }} />
        ) : !hasChart ? (
          <div
            style={{
              minHeight: CHART_HEIGHT,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <EmptyState
              title="No activity in this period"
              description="Leads created, sales won and lost leads will appear here."
            />
          </div>
        ) : width === 0 ? null : (
          <>
            <svg
              width={width}
              height={CHART_HEIGHT}
              role="img"
              aria-label="Leads created, sales and lost trend"
              style={{ display: 'block' }}
              onPointerMove={handlePointerMove}
              onPointerLeave={() => setHoverIndex(null)}
            >
              {Array.from({ length: Y_TICKS + 1 }, (_, tick) => {
                const value = tick * step
                const y = yAt(value)
                return (
                  <g key={`grid-${tick}`}>
                    <line
                      x1={MARGIN.left}
                      x2={width - MARGIN.right}
                      y1={y}
                      y2={y}
                      stroke={tick === 0 ? token.colorBorder : token.colorBorderSecondary}
                      strokeWidth={1}
                    />
                    <text
                      x={MARGIN.left - 8}
                      y={y + 4}
                      textAnchor="end"
                      fontSize={typography.size.caption}
                      fill={token.colorTextSecondary}
                    >
                      {formatNumber(value)}
                    </text>
                  </g>
                )
              })}

              {points.map((point, index) =>
                labeledIndexes.has(index) ? (
                  <text
                    key={`x-${point.periodStart}`}
                    x={xAt(index)}
                    y={CHART_HEIGHT - 8}
                    textAnchor="middle"
                    fontSize={typography.size.caption}
                    fill={token.colorTextSecondary}
                  >
                    {formatBucketLabel(point.periodStart, granularity)}
                  </text>
                ) : null,
              )}

              {safeHoverIndex !== null ? (
                <line
                  x1={hoverX}
                  x2={hoverX}
                  y1={MARGIN.top}
                  y2={MARGIN.top + plotHeight}
                  stroke={token.colorBorder}
                  strokeDasharray="4 4"
                />
              ) : null}

              {series.map((item) => {
                const path = points
                  .map((point, index) => {
                    const command = index === 0 ? 'M' : 'L'
                    return `${command} ${xAt(index).toFixed(1)} ${yAt(point[item.key]).toFixed(1)}`
                  })
                  .join(' ')
                return (
                  <path
                    key={item.key}
                    d={path}
                    fill="none"
                    stroke={seriesColors[item.key]}
                    strokeWidth={2.5}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                )
              })}

              {points.length <= 12
                ? series.map((item) =>
                    points.map((point, index) => (
                      <circle
                        key={`dot-${item.key}-${point.periodStart}`}
                        cx={xAt(index)}
                        cy={yAt(point[item.key])}
                        r={3}
                        fill={seriesColors[item.key]}
                        stroke={token.colorBgContainer}
                        strokeWidth={1.5}
                      />
                    )),
                  )
                : null}

              {hoveredPoint
                ? series.map((item) => (
                    <circle
                      key={`hover-dot-${item.key}`}
                      cx={hoverX}
                      cy={yAt(hoveredPoint[item.key])}
                      r={4.5}
                      fill={seriesColors[item.key]}
                      stroke={token.colorBgContainer}
                      strokeWidth={2}
                    />
                  ))
                : null}
            </svg>

            {hoveredPoint ? (
              <div
                style={{
                  position: 'absolute',
                  top: MARGIN.top,
                  left: tooltipOnLeft ? undefined : hoverX + 14,
                  right: tooltipOnLeft ? width - hoverX + 14 : undefined,
                  pointerEvents: 'none',
                  background: token.colorBgElevated,
                  border: `1px solid ${token.colorBorderSecondary}`,
                  borderRadius: token.borderRadius,
                  boxShadow: token.boxShadowSecondary,
                  padding: '10px 12px',
                  minWidth: 160,
                  zIndex: 2,
                }}
              >
                <Typography.Text strong style={{ fontSize: typography.size.small }}>
                  {formatTooltipLabel(hoveredPoint.periodStart, granularity)}
                </Typography.Text>
                <div style={{ marginTop: 6 }}>
                  {series.map((item) => (
                    <Flex
                      key={item.key}
                      justify="space-between"
                      align="center"
                      gap={16}
                      style={{ marginTop: 4 }}
                    >
                      <Flex align="center" gap={6}>
                        <span
                          style={{
                            width: 8,
                            height: 8,
                            borderRadius: '50%',
                            background: seriesColors[item.key],
                            display: 'inline-block',
                          }}
                        />
                        <Typography.Text style={{ fontSize: typography.size.small }}>
                          {item.label}
                        </Typography.Text>
                      </Flex>
                      <Typography.Text strong style={{ fontSize: typography.size.small }}>
                        {formatNumber(hoveredPoint[item.key])}
                      </Typography.Text>
                    </Flex>
                  ))}
                </div>
              </div>
            ) : null}
          </>
        )}
      </div>
    </div>
  )
}
