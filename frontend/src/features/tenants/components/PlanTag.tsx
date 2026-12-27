import { Tag } from 'antd'
import { planCatalog } from '@/features/tenants/planCatalog'
import type { SubscriptionPlan } from '@/features/tenants/types'

interface PlanTagProps {
  plan: SubscriptionPlan | (string & {})
}

/** Single place where a tenant subscription plan becomes a label and colour. */
export function PlanTag({ plan }: PlanTagProps) {
  const meta = planCatalog[plan as SubscriptionPlan] ?? { label: plan, color: 'default' }

  return <Tag color={meta.color}>{meta.label}</Tag>
}
