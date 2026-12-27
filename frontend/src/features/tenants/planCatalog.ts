import type { SubscriptionPlan, SubscriptionType } from '@/features/tenants/types'

interface PlanMeta {
  label: string
  color: string
  summary: string
  highlights: string[]
}

/**
 * Display copy for the plan tiers. Enforcement lives in the backend; this
 * only tells the superadmin what each plan includes while creating a tenant.
 */
export const planCatalog: Record<SubscriptionPlan, PlanMeta> = {
  basic: {
    label: 'Basic',
    color: 'default',
    summary: 'Up to 1,000 leads',
    highlights: ['Up to 1,000 leads', 'Core CRM only', 'No chatbot integration', 'No automation workflows'],
  },
  silver: {
    label: 'Silver',
    color: 'blue',
    summary: 'Up to 8,000 leads',
    highlights: [
      'Up to 8,000 leads',
      'Chatbot integration',
      'Voice integrations',
      'Automation workflows',
    ],
  },
  premium: {
    label: 'Premium',
    color: 'gold',
    summary: 'Highest limits with full feature access',
    highlights: [
      'Higher lead limits',
      'Chatbot and voice integrations',
      'Advanced automation workflows',
      'Priority support',
    ],
  },
}

export const subscriptionTypeLabels: Record<SubscriptionType, string> = {
  monthly: 'Monthly',
  yearly: 'Yearly',
}

export const planOptions = (Object.keys(planCatalog) as SubscriptionPlan[]).map((value) => ({
  value,
  label: `${planCatalog[value].label} — ${planCatalog[value].summary}`,
}))

export const subscriptionTypeOptions = (
  Object.keys(subscriptionTypeLabels) as SubscriptionType[]
).map((value) => ({ value, label: subscriptionTypeLabels[value] }))
