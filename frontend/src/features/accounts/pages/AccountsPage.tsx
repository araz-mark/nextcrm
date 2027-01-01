import { AccountsPanel } from '@/features/accounts/components/AccountsPanel'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function AccountsPage() {
  return (
    <PageContainer
      title="Accounts"
      subtitle="Ledgers, receivables, payables, money accounts and financial statements."
    >
      <AccountsPanel />
    </PageContainer>
  )
}
