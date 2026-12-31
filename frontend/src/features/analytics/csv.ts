import type { AgingBucketId, AnalyticsBreakdownRow, AnalyticsReport } from '@/features/analytics/types'
import { formatDate } from '@/lib/utils/format'

/**
 * Client-side CSV export of the analytics report. The whole report is already
 * in memory, so the download mirrors exactly what the screen shows: summary,
 * monthly flow, distributions and every breakdown table.
 */

const AGE_BUCKET_LABELS: Record<AgingBucketId, string> = {
  '0-7d': '0 - 7 days',
  '8-14d': '8 - 14 days',
  '15-30d': '15 - 30 days',
  '31d+': 'Over 30 days',
}

type Cell = string | number | null | undefined

function escapeCell(value: Cell): string {
  const text = value === null || value === undefined ? '' : String(value)
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

function toRow(cells: Cell[]): string {
  return cells.map(escapeCell).join(',')
}

function ratioPercent(numerator: number, denominator: number): string {
  const percent = denominator > 0 ? (numerator / denominator) * 100 : 0
  return `${percent.toFixed(1)}%`
}

function breakdownSection(
  title: string,
  firstColumn: string,
  rows: AnalyticsBreakdownRow[],
): string[] {
  const lines: string[] = []
  lines.push(toRow([title]))
  lines.push(
    toRow([firstColumn, 'Leads', 'Active', 'Closed', 'Sale', 'Conv ratio', 'Closed ratio']),
  )
  for (const row of rows) {
    lines.push(
      toRow([
        row.sublabel ? `${row.label} (${row.sublabel})` : row.label,
        row.leads,
        row.active,
        row.closed,
        row.sale,
        ratioPercent(row.sale, row.leads),
        ratioPercent(row.closed, row.leads),
      ]),
    )
  }
  return lines
}

/** Render the whole report as CSV text (CRLF line endings). */
export function buildAnalyticsCsv(report: AnalyticsReport): string {
  const lines: string[] = []

  lines.push(toRow(['Lead analytics report']))
  lines.push(
    toRow(['Window', formatDate(report.startAt), formatDate(report.endAt)]),
  )
  lines.push('')

  lines.push(toRow(['Summary']))
  lines.push(toRow(['Metric', 'Value']))
  for (const kpi of report.kpis) {
    lines.push(toRow([kpi.label, kpi.value]))
  }
  lines.push(
    toRow(['Won value', `${report.health.currency} ${report.health.wonValue.toFixed(2)}`]),
  )
  lines.push(toRow(['Overdue follow-ups', report.health.overdueFollowUps]))
  lines.push('')

  lines.push(toRow(['Monthly flow']))
  lines.push(toRow(['Month', 'Leads Created', 'Won', 'Lost']))
  for (const point of report.trend) {
    lines.push(
      toRow([
        formatDate(point.periodStart, 'MMM YYYY'),
        point.leads,
        point.sales,
        point.lost,
      ]),
    )
  }
  lines.push('')

  lines.push(toRow(['Open leads by stage']))
  lines.push(toRow(['Stage', 'Open leads', 'Percent']))
  for (const stage of report.stages) {
    lines.push(toRow([stage.name, stage.count, `${stage.percent.toFixed(1)}%`]))
  }
  lines.push('')

  lines.push(toRow(['Open lead ageing']))
  lines.push(toRow(['Age bucket', 'Open leads']))
  for (const bucket of report.aging) {
    lines.push(toRow([AGE_BUCKET_LABELS[bucket.id], bucket.count]))
  }
  lines.push('')

  lines.push(...breakdownSection('Team performance', 'Team member', report.users))
  lines.push('')
  lines.push(...breakdownSection('Source performance', 'Lead source', report.sources))
  lines.push('')
  lines.push(...breakdownSection('Product performance', 'Product', report.products))
  lines.push('')
  lines.push(...breakdownSection('City performance', 'City', report.cities))

  return lines.join('\r\n')
}

/** Trigger a browser download for CSV text. */
export function downloadCsv(filename: string, content: string): void {
  // The BOM keeps Excel from mangling accented characters.
  const blob = new Blob([`\uFEFF${content}`], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}
