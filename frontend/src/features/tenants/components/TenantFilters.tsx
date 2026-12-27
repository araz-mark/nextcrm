import { Select } from 'antd'
import type { ReactNode } from 'react'
import { FilterBar } from '@/components/ui/FilterBar'
import type { SubscriptionPlan, TenantStatus } from '@/features/tenants/types'

const planOptions: { value: SubscriptionPlan | 'all'; label: string }[] = [
  { value: 'all', label: 'All plans' },
  { value: 'basic', label: 'Basic' },
  { value: 'silver', label: 'Silver' },
  { value: 'premium', label: 'Premium' },
]

const statusOptions: { value: TenantStatus | 'all'; label: string }[] = [
  { value: 'all', label: 'All statuses' },
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
]

interface TenantFiltersProps {
  search: string
  onSearchChange: (value: string) => void
  plan: SubscriptionPlan | 'all'
  onPlanChange: (value: SubscriptionPlan | 'all') => void
  status: TenantStatus | 'all'
  onStatusChange: (value: TenantStatus | 'all') => void
  onReset: () => void
  resetDisabled?: boolean
  extra?: ReactNode
}

export function TenantFilters({
  search,
  onSearchChange,
  plan,
  onPlanChange,
  status,
  onStatusChange,
  onReset,
  resetDisabled = false,
  extra,
}: TenantFiltersProps) {
  return (
    <FilterBar
      searchValue={search}
      onSearchChange={onSearchChange}
      searchPlaceholder="Search tenants by name or email…"
      onReset={onReset}
      resetDisabled={resetDisabled}
      extra={extra}
    >
      <Select<SubscriptionPlan | 'all'>
        value={plan}
        onChange={onPlanChange}
        options={planOptions}
        style={{ width: 150 }}
        aria-label="Filter by subscription plan"
      />
      <Select<TenantStatus | 'all'>
        value={status}
        onChange={onStatusChange}
        options={statusOptions}
        style={{ width: 150 }}
        aria-label="Filter by status"
      />
    </FilterBar>
  )
}
