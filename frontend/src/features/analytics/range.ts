import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'

/** Whole local days, today included: 90 calendar days, matching the API default. */
const DEFAULT_WINDOW_DAYS = 90

/** The analytics report opens on the last 90 days. */
export function defaultAnalyticsRange(now: Dayjs = dayjs()): [Dayjs, Dayjs] {
  return [now.subtract(DEFAULT_WINDOW_DAYS - 1, 'day').startOf('day'), now.endOf('day')]
}

/** Picker dates are whole days: start-of-day to end-of-day. */
export function resolveAnalyticsRange(picked: [Dayjs, Dayjs]): [Dayjs, Dayjs] {
  return [picked[0].startOf('day'), picked[1].endOf('day')]
}
