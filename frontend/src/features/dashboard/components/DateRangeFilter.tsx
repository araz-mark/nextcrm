import { DatePicker, Flex, Select, Typography } from 'antd'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'
import {
  RANGE_PRESET_OPTIONS,
  formatRangeLabel,
  type ResolvedRange,
} from '@/features/dashboard/range'
import type { DashboardRangePreset } from '@/features/dashboard/types'

const { RangePicker } = DatePicker

interface DateRangeFilterProps {
  preset: DashboardRangePreset
  /** The currently resolved window (used for the non-custom label). */
  range: ResolvedRange
  customRange: [Dayjs, Dayjs] | null
  onPresetChange: (preset: DashboardRangePreset) => void
  onCustomRangeChange: (range: [Dayjs, Dayjs]) => void
}

/** Preset dropdown plus a custom RangePicker, shown in the page header. */
export function DateRangeFilter({
  preset,
  range,
  customRange,
  onPresetChange,
  onCustomRangeChange,
}: DateRangeFilterProps) {
  return (
    <Flex align="center" gap={8} wrap>
      <Select
        value={preset}
        options={RANGE_PRESET_OPTIONS}
        onChange={onPresetChange}
        style={{ width: 150 }}
        aria-label="Date range"
      />
      {preset === 'custom' ? (
        <RangePicker
          value={customRange}
          allowClear={false}
          format="DD MMM YYYY"
          onChange={(dates) => {
            if (Array.isArray(dates) && dates[0] && dates[1]) {
              onCustomRangeChange([dates[0], dates[1]])
            }
          }}
          disabledDate={(current) => Boolean(current && current.isAfter(dayjs(), 'day'))}
        />
      ) : (
        <Typography.Text type="secondary">{formatRangeLabel(range)}</Typography.Text>
      )}
    </Flex>
  )
}
