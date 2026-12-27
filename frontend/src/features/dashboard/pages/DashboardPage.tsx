import { ComingSoon } from '@/components/feedback/ComingSoon'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function DashboardPage() {
  return (
    <PageContainer
      title="Dashboard"
      subtitle="Pipelines, activity and key metrics at a glance."
    >
      <ComingSoon description="Dashboard widgets are coming soon." />
    </PageContainer>
  )
}
