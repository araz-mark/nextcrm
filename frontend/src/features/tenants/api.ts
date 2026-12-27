import type {
  CreateTenantInput,
  CreateTenantResult,
  SubscriptionPlan,
  SubscriptionType,
  Tenant,
  TenantAdmin,
  TenantListParams,
  TenantListResult,
  TenantStatus,
  UpdateTenantInput,
} from '@/features/tenants/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/** Wire shapes from `backend/services/tenants/src/api/schemas.py`. */
interface WireTenant {
  id: string
  name: string
  email: string
  phone?: string | null
  industry?: string | null
  subscriptionType: SubscriptionType
  subscriptionPlan: SubscriptionPlan
  status: TenantStatus
  subscriptionStartedAt?: string | null
  subscriptionExpiresAt?: string | null
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireTenantAdmin {
  id: string
  tenantId?: string | null
  email: string
  name?: string | null
  role: string
  status: string
}

interface WireTenantPage {
  items: WireTenant[]
  meta: {
    page: number
    pageSize: number
    totalItems: number
  }
}

interface WireCreateTenantResult {
  tenant: WireTenant
  admin: WireTenantAdmin
}

function toTenant(wire: WireTenant): Tenant {
  return {
    id: wire.id,
    name: wire.name,
    email: wire.email,
    phone: wire.phone ?? undefined,
    industry: wire.industry ?? undefined,
    subscriptionType: wire.subscriptionType,
    subscriptionPlan: wire.subscriptionPlan,
    status: wire.status,
    subscriptionStartedAt: wire.subscriptionStartedAt ?? undefined,
    subscriptionExpiresAt: wire.subscriptionExpiresAt ?? undefined,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toTenantAdmin(wire: WireTenantAdmin): TenantAdmin {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    email: wire.email,
    name: wire.name?.trim() || undefined,
    role: wire.role,
    status: wire.status,
  }
}

export async function listTenants(params: TenantListParams): Promise<TenantListResult> {
  const page = await http.get<WireTenantPage>(endpoints.tenants.list, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 10,
      search: params.search,
      // 'all' is a UI-only value; the backend filter is omitted instead.
      subscriptionType: params.subscriptionType === 'all' ? undefined : params.subscriptionType,
      subscriptionPlan: params.subscriptionPlan === 'all' ? undefined : params.subscriptionPlan,
      status: params.status === 'all' ? undefined : params.status,
    },
  })

  return {
    items: page.items.map(toTenant),
    total: page.meta.totalItems,
    page: page.meta.page,
    pageSize: page.meta.pageSize,
  }
}

/** `POST /tenants`: creates the tenant and its first admin in one call. */
export async function createTenant(input: CreateTenantInput): Promise<CreateTenantResult> {
  const created = await http.post<WireCreateTenantResult>(endpoints.tenants.create, {
    name: input.name.trim(),
    email: input.email.trim().toLowerCase(),
    phone: input.phone?.trim() || undefined,
    industry: input.industry?.trim() || undefined,
    subscriptionType: input.subscriptionType,
    subscriptionPlan: input.subscriptionPlan,
    subscriptionStartedAt: input.subscriptionStartedAt,
    subscriptionExpiresAt: input.subscriptionExpiresAt,
    adminName: input.adminName?.trim() || undefined,
    adminEmail: input.adminEmail?.trim().toLowerCase() || undefined,
    adminPassword: input.adminPassword,
  })

  return { tenant: toTenant(created.tenant), admin: toTenantAdmin(created.admin) }
}

export async function updateTenant(id: string, input: UpdateTenantInput): Promise<Tenant> {
  const updated = await http.patch<WireTenant>(endpoints.tenants.update(id), {
    name: input.name?.trim() || undefined,
    email: input.email?.trim().toLowerCase() || undefined,
    phone: input.phone?.trim() || undefined,
    industry: input.industry?.trim() || undefined,
    subscriptionType: input.subscriptionType,
    subscriptionPlan: input.subscriptionPlan,
    status: input.status,
    subscriptionExpiresAt: input.subscriptionExpiresAt,
  })

  return toTenant(updated)
}
