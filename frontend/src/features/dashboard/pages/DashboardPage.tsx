import type { Dayjs } from 'dayjs'
import { useMemo, useState } from 'react'
import { DashboardPanel } from '@/features/dashboard/components/DashboardPanel'
import { DateRangeFilter } from '@/features/dashboard/components/DateRangeFilter'
import {
  resolveCustomRange,
  resolvePresetRange,
  type ResolvedRange,
} from '@/features/dashboard/range'
import type { DashboardRangePreset } from '@/features/dashboard/types'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'
import { useAuthStore } from '@/store/authStore'

export default function DashboardPage() {
  const user = useAuthStore((state) => state.user)
  const isSuperadmin = user?.role === 'superadmin'
  const [preset, setPreset] = useState<DashboardRangePreset>('this-month')
  const [customRange, setCustomRange] = useState<[Dayjs, Dayjs] | null>(null)

  const range = useMemo<ResolvedRange>(() => {
    if (preset === 'custom' && customRange) {
      return resolveCustomRange(customRange)
    }
    return resolvePresetRange(preset === 'custom' ? 'this-month' : preset)
  }, [preset, customRange])

  const handlePresetChange = (next: DashboardRangePreset) => {
    // Seed the picker with the current window so switching to Custom keeps
    // showing data until the user picks new dates.
    if (next === 'custom' && !customRange) {
      setCustomRange([range.from, range.to])
    }
    setPreset(next)
  }

  const subtitle =
    user?.role === 'admin' || isSuperadmin
      ? 'Workspace-wide lead flow, sales and pipeline health at a glance.'
      : 'Lead flow, sales and pipeline health at a glance.'

  return (
    <PageContainer
      title="Dashboard"
      subtitle={subtitle}
      actions={
        isSuperadmin ? undefined : (
          <DateRangeFilter
            preset={preset}
            range={range}
            customRange={customRange}
            onPresetChange={handlePresetChange}
            onCustomRangeChange={setCustomRange}
          />
        )
      }
    >
      <DashboardPanel range={range} />
    </PageContainer>
  )
}
