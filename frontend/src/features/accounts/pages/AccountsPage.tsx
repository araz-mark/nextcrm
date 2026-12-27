import { ComingSoon } from '@/components/feedback/ComingSoon'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function AccountsPage() {
  return (
    <PageContainer title="Accounts" subtitle="Manage organisations and their contacts.">
      <ComingSoon description="Accounts are coming soon." />
    </PageContainer>
  )
}
