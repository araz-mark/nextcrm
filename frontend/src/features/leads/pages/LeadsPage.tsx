import { LeadsPanel } from '@/features/leads/components/LeadsPanel'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function LeadsPage() {
  return (
    <PageContainer title="Leads" subtitle="Track and manage leads across your pipeline.">
      <LeadsPanel />
    </PageContainer>
  )
}
