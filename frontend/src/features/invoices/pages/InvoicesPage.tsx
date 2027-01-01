import { InvoicesPanel } from '@/features/invoices/components/InvoicesPanel'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function InvoicesPage() {
  return (
    <PageContainer title="Invoices" subtitle="Create and track customer invoices.">
      <InvoicesPanel />
    </PageContainer>
  )
}
