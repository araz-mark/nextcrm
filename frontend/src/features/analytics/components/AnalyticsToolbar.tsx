import { DownloadOutlined } from '@ant-design/icons'
import { Button, Card, DatePicker, Flex, Select } from 'antd'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'
import type { AnalyticsFilterOption } from '@/features/analytics/types'

const { RangePicker } = DatePicker

interface AnalyticsToolbarProps {
  range: [Dayjs, Dayjs]
  onRangeChange: (range: [Dayjs, Dayjs]) => void
  userOptions: AnalyticsFilterOption[]
  categoryOptions: AnalyticsFilterOption[]
  userIds: string[]
  categoryIds: string[]
  onUserIdsChange: (ids: string[]) => void
  onCategoryIdsChange: (ids: string[]) => void
  onClearFilters: () => void
  onExport: () => void
  /** Disables Export while the first report is loading. */
  exportDisabled?: boolean
  optionsLoading?: boolean
}

/**
 * Filter bar of the analytics screen: period, team-member and product-type
 * narrowing, a reset for the dropdown filters and the CSV export.
 */
export function AnalyticsToolbar({
  range,
  onRangeChange,
  userOptions,
  categoryOptions,
  userIds,
  categoryIds,
  onUserIdsChange,
  onCategoryIdsChange,
  onClearFilters,
  onExport,
  exportDisabled = false,
  optionsLoading = false,
}: AnalyticsToolbarProps) {
  const hasDropdownFilters = userIds.length > 0 || categoryIds.length > 0

  return (
    <Card variant="outlined" style={{ marginBottom: 16 }}>
      <Flex gap={12} wrap align="center" justify="space-between">
        <Flex gap={12} wrap align="center" style={{ flex: 1, minWidth: 260 }}>
          <RangePicker
            value={range}
            allowClear={false}
            format="DD MMM YYYY"
            aria-label="Report period"
            onChange={(dates) => {
              if (Array.isArray(dates) && dates[0] && dates[1]) {
                onRangeChange([dates[0], dates[1]])
              }
            }}
            disabledDate={(current) => Boolean(current && current.isAfter(dayjs(), 'day'))}
          />
          <Select
            mode="multiple"
            allowClear
            showSearch
            optionFilterProp="label"
            maxTagCount="responsive"
            value={userIds}
            options={userOptions}
            placeholder="All users"
            loading={optionsLoading}
            onChange={onUserIdsChange}
            style={{ minWidth: 180 }}
            aria-label="Filter by team member"
          />
          <Select
            mode="multiple"
            allowClear
            showSearch
            optionFilterProp="label"
            maxTagCount="responsive"
            value={categoryIds}
            options={categoryOptions}
            placeholder="All product types"
            loading={optionsLoading}
            onChange={onCategoryIdsChange}
            style={{ minWidth: 200 }}
            aria-label="Filter by product type"
          />
          <Button onClick={onClearFilters} disabled={!hasDropdownFilters}>
            Clear filters
          </Button>
        </Flex>
        <Button
          type="primary"
          icon={<DownloadOutlined />}
          onClick={onExport}
          disabled={exportDisabled}
        >
          Export CSV
        </Button>
      </Flex>
    </Card>
  )
}
