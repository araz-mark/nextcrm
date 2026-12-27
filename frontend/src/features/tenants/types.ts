import type { ListParams, Paginated } from '@/types/api'

/** Mirrors `SubscriptionType` in `backend/libs/contracts/models/tenant.py`. */
export type SubscriptionType = 'monthly' | 'yearly'

/** Mirrors `SubscriptionPlan`; decides which CRM features a tenant gets. */
export type SubscriptionPlan = 'basic' | 'silver' | 'premium'

export type TenantStatus = 'active' | 'inactive'

export interface Tenant {
  id: string
  name: string
  email: string
  phone?: string
  industry?: string
  subscriptionType: SubscriptionType
  subscriptionPlan: SubscriptionPlan
  status: TenantStatus
  subscriptionStartedAt?: string
  subscriptionExpiresAt?: string
  createdAt: string
  updatedAt: string
}

/** Admin account provisioned together with a tenant. */
export interface TenantAdmin {
  id: string
  tenantId: string
  email: string
  name?: string
  role: string
  status: string
}

export interface CreateTenantInput {
  name: string
  email: string
  phone?: string
  industry?: string
  subscriptionType: SubscriptionType
  subscriptionPlan: SubscriptionPlan
  subscriptionStartedAt?: string
  subscriptionExpiresAt?: string
  adminName?: string
  adminEmail?: string
  adminPassword: string
}

export interface UpdateTenantInput {
  name?: string
  email?: string
  phone?: string
  industry?: string
  subscriptionType?: SubscriptionType
  subscriptionPlan?: SubscriptionPlan
  status?: TenantStatus
  subscriptionExpiresAt?: string
}

export interface TenantListParams extends ListParams {
  subscriptionType?: SubscriptionType | 'all'
  subscriptionPlan?: SubscriptionPlan | 'all'
  status?: TenantStatus | 'all'
}

export interface CreateTenantResult {
  tenant: Tenant
  admin: TenantAdmin
}

export type TenantListResult = Paginated<Tenant>
