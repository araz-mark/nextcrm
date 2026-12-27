import { TenantsPanel } from '@/features/tenants/components/TenantsPanel'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'

export default function TenantsPage() {
  return (
    <PageContainer
      title="Tenants"
      subtitle="Manage customer organisations, subscription plans and their admin accounts."
    >
      <TenantsPanel />
    </PageContainer>
  )
}
