import dayjs from 'dayjs'
import isoWeek from 'dayjs/plugin/isoWeek'
import type { Dayjs } from 'dayjs'
import type { DashboardRangePreset } from '@/features/dashboard/types'

dayjs.extend(isoWeek)

export interface ResolvedRange {
  from: Dayjs
  to: Dayjs
}

/** Every preset except `custom`, which resolves from the picker instead. */
export type PresetRange = Exclude<DashboardRangePreset, 'custom'>

export const RANGE_PRESET_OPTIONS: { value: DashboardRangePreset; label: string }[] = [
  { value: 'today', label: 'Today' },
  { value: 'yesterday', label: 'Yesterday' },
  { value: 'this-week', label: 'This Week' },
  { value: 'this-month', label: 'This Month' },
  { value: 'last-3-months', label: '3 Months' },
  { value: 'custom', label: 'Custom' },
]

/** Resolve a preset to local-day boundaries. Weeks start on Monday (isoWeek). */
export function resolvePresetRange(preset: PresetRange, now: Dayjs = dayjs()): ResolvedRange {
  switch (preset) {
    case 'today':
      return { from: now.startOf('day'), to: now.endOf('day') }
    case 'yesterday': {
      const yesterday = now.subtract(1, 'day')
      return { from: yesterday.startOf('day'), to: yesterday.endOf('day') }
    }
    case 'this-week':
      return { from: now.startOf('isoWeek'), to: now.endOf('day') }
    case 'this-month':
      return { from: now.startOf('month'), to: now.endOf('day') }
    case 'last-3-months':
      // First day of the month two months back: three full calendar months.
      return { from: now.subtract(2, 'month').startOf('month'), to: now.endOf('day') }
  }
}

/** Custom picker dates are whole days: start-of-day to end-of-day. */
export function resolveCustomRange(picked: [Dayjs, Dayjs]): ResolvedRange {
  return { from: picked[0].startOf('day'), to: picked[1].endOf('day') }
}

/** Human label for the resolved window, e.g. "01 Dec – 31 Dec 2026". */
export function formatRangeLabel(range: ResolvedRange): string {
  if (range.from.isSame(range.to, 'day')) {
    return range.from.format('DD MMM YYYY')
  }
  if (range.from.year() === range.to.year()) {
    return `${range.from.format('DD MMM')} – ${range.to.format('DD MMM YYYY')}`
  }
  return `${range.from.format('DD MMM YYYY')} – ${range.to.format('DD MMM YYYY')}`
}
