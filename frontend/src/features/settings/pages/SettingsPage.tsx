import { Tabs } from 'antd'
import type { TabsProps } from 'antd'
import { useSearchParams } from 'react-router-dom'
import { CatalogPanel } from '@/features/catalog/components/CatalogPanel'
import { CompanyProfilePanel } from '@/features/company-profile/components/CompanyProfilePanel'
import { ElevenLabsPanel } from '@/features/integrations/components/ElevenLabsPanel'
import { FacebookLeadsPanel } from '@/features/integrations/components/FacebookLeadsPanel'
import { StagesPanel } from '@/features/stages/components/StagesPanel'
import { SourcesPanel } from '@/features/sources/components/SourcesPanel'
import { TagsPanel } from '@/features/tags/components/TagsPanel'
import { UsersPanel } from '@/features/users/components/UsersPanel'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'
import { useAuthStore } from '@/store/authStore'

type SettingsTabKey =
  'users' | 'company' | 'stages' | 'sources' | 'tags' | 'catalog' | 'elevenlabs' | 'facebook'

export default function SettingsPage() {
  const currentUser = useAuthStore((state) => state.user)
  const isSuperadmin = currentUser?.role === 'superadmin'
  const isAdmin = currentUser?.role === 'admin'
  const [searchParams, setSearchParams] = useSearchParams()

  const requestedTab = searchParams.get('tab')
  const allowedTabs = isSuperadmin
    ? []
    : isAdmin
      ? ['company', 'stages', 'sources', 'tags', 'catalog', 'elevenlabs', 'facebook']
      : ['company', 'stages', 'sources', 'tags', 'catalog']
  const activeKey: SettingsTabKey =
    requestedTab && allowedTabs.includes(requestedTab) ? (requestedTab as SettingsTabKey) : 'users'

  const items: NonNullable<TabsProps['items']> = [
    {
      key: 'users',
      label: 'Users',
      children: <UsersPanel />,
    },
  ]

  // The superadmin has no tenant of their own, so there is no pipeline,
  // source list or tag list to manage.
  if (!isSuperadmin) {
    items.push(
      {
        key: 'company',
        label: 'Company Profile',
        children: <CompanyProfilePanel />,
      },
      {
        key: 'stages',
        label: 'Stages',
        children: <StagesPanel />,
      },
      {
        key: 'sources',
        label: 'Sources',
        children: <SourcesPanel />,
      },
      {
        key: 'tags',
        label: 'Tags',
        children: <TagsPanel />,
      },
      {
        key: 'catalog',
        label: 'Products & Services',
        children: <CatalogPanel />,
      },
    )
  }

  // Bot and Facebook Lead Ads credentials are tenant-admin only.
  if (!isSuperadmin && isAdmin) {
    items.push(
      {
        key: 'elevenlabs',
        label: 'Bot',
        children: <ElevenLabsPanel />,
      },
      {
        key: 'facebook',
        label: 'Facebook Leads',
        children: <FacebookLeadsPanel />,
      },
    )
  }

  const handleTabChange = (key: string) => {
    if (key === 'users') {
      setSearchParams({}, { replace: true })
    } else {
      setSearchParams({ tab: key }, { replace: true })
    }
  }

  return (
    <PageContainer
      title="Settings"
      subtitle={
        isSuperadmin
          ? 'Manage staff accounts for your organisation.'
          : 'Manage your team, company profile, the lead pipeline stages, sources and tags, and the products & services catalog.'
      }
    >
      <Tabs activeKey={activeKey} items={items} onChange={handleTabChange} />
    </PageContainer>
  )
}
