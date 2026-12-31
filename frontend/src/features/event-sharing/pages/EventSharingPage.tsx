import { EventSharingPanel } from '@/features/event-sharing/components/EventSharingPanel'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function EventSharingPage() {
  return (
    <PageContainer
      title="Event Sharing"
      subtitle="Paid ads leads shared back to Facebook, Google and ChatGPT."
    >
      <EventSharingPanel />
    </PageContainer>
  )
}
