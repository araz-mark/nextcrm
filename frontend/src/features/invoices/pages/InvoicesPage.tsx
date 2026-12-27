import { ComingSoon } from '@/components/feedback/ComingSoon'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function InvoicesPage() {
  return (
    <PageContainer title="Invoices" subtitle="Create and track customer invoices.">
      <ComingSoon description="Invoices are coming soon." />
    </PageContainer>
  )
}
