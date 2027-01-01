import {
  AccountBookOutlined,
  BarChartOutlined,
  DashboardOutlined,
  FileTextOutlined,
  SettingOutlined,
  SwapOutlined,
  TeamOutlined,
} from '@ant-design/icons'
import { Card, Tabs } from 'antd'
import { useState } from 'react'
import { EmptyState } from '@/components/ui/EmptyState'
import { LedgerTab } from '@/features/accounts/components/LedgerTab'
import { OverviewTab } from '@/features/accounts/components/OverviewTab'
import { PayablesTab } from '@/features/accounts/components/PayablesTab'
import { PaymentsTab } from '@/features/accounts/components/PaymentsTab'
import { ReceivablesTab } from '@/features/accounts/components/ReceivablesTab'
import { ReportsTab } from '@/features/accounts/components/ReportsTab'
import { SettingsTab } from '@/features/accounts/components/SettingsTab'
import { useAuthStore } from '@/store/authStore'

/**
 * Accounting workspace: overview metrics, receivables, payables, channel
 * payments, bank-statement style ledger, financial statements and setup.
 * Accounting data is scoped to a tenant, so the platform superadmin sees a
 * guard instead of an empty ledger.
 */
export function AccountsPanel() {
  const currentUser = useAuthStore((state) => state.user)
  const [activeTab, setActiveTab] = useState('overview')
  const [overviewDays, setOverviewDays] = useState(60)

  if (currentUser?.role === 'superadmin') {
    return (
      <Card variant="outlined">
        <EmptyState
          title="Accounts is tenant-scoped"
          description="Sign in as a tenant user to manage ledgers, receivables, payables, money accounts and financial statements. Platform admins do not belong to a tenant's books."
        />
      </Card>
    )
  }

  const items = [
    {
      key: 'overview',
      label: 'Overview',
      icon: <DashboardOutlined />,
      children: (
        <OverviewTab
          days={overviewDays}
          onDaysChange={setOverviewDays}
          onOpenTab={setActiveTab}
        />
      ),
    },
    {
      key: 'receivables',
      label: 'Receivables',
      icon: <FileTextOutlined />,
      children: <ReceivablesTab />,
    },
    {
      key: 'payables',
      label: 'Payables',
      icon: <TeamOutlined />,
      children: <PayablesTab />,
    },
    {
      key: 'payments',
      label: 'Payments',
      icon: <SwapOutlined />,
      children: <PaymentsTab />,
    },
    {
      key: 'ledger',
      label: 'Ledger',
      icon: <AccountBookOutlined />,
      children: <LedgerTab />,
    },
    {
      key: 'reports',
      label: 'Reports',
      icon: <BarChartOutlined />,
      children: <ReportsTab />,
    },
    {
      key: 'setup',
      label: 'Setup',
      icon: <SettingOutlined />,
      children: <SettingsTab />,
    },
  ]

  return <Tabs activeKey={activeTab} onChange={setActiveTab} items={items} />
}
