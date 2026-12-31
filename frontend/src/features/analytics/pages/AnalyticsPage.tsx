import { Card } from 'antd'
import type { Dayjs } from 'dayjs'
import { useCallback, useState } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { AnalyticsPanel } from '@/features/analytics/components/AnalyticsPanel'
import { defaultAnalyticsRange } from '@/features/analytics/range'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'
import { useAuthStore } from '@/store/authStore'

export default function AnalyticsPage() {
  const user = useAuthStore((state) => state.user)
  const isAdmin = user?.role === 'admin'

  const [range, setRange] = useState<[Dayjs, Dayjs]>(() => defaultAnalyticsRange())
  const [userIds, setUserIds] = useState<string[]>([])
  const [categoryIds, setCategoryIds] = useState<string[]>([])

  const handleClearFilters = useCallback(() => {
    setUserIds([])
    setCategoryIds([])
  }, [])

  return (
    <PageContainer
      title="Analytics"
      subtitle="Lead reports for the selected period and filters — who captured them, where they came from, what they asked for and how they closed."
    >
      {isAdmin ? (
        <AnalyticsPanel
          range={range}
          onRangeChange={setRange}
          userIds={userIds}
          onUserIdsChange={setUserIds}
          categoryIds={categoryIds}
          onCategoryIdsChange={setCategoryIds}
          onClearFilters={handleClearFilters}
        />
      ) : (
        <Card variant="outlined">
          <EmptyState
            title="Analytics is for administrators"
            description="Deep lead reports are available to workspace admins. Ask your administrator for access."
          />
        </Card>
      )}
    </PageContainer>
  )
}
