import type {
  CompanyCurrency,
  CompanyProfile,
  UpdateCompanyProfileInput,
} from '@/features/company-profile/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Transport for the tenant company profile (`/api/v1/tenants/me/profile`).
 *
 * Reads are open to every authenticated tenant member so invoices and
 * proposals can render the company identity; writes are tenant-admin only.
 */

/** `CompanyProfileResponse` after the shared camelCase transform. */
interface WireCompanyProfile {
  id: string
  name: string
  email: string
  phone?: string | null
  industry?: string | null
  legalName?: string | null
  address?: string | null
  website?: string | null
  defaultCurrency?: string
  logoUrl?: string | null
  termsAndConditions?: string | null
  subscriptionType?: string
  subscriptionPlan?: string
  status?: string
  createdAt?: string | null
  updatedAt?: string | null
}

function asCurrency(value: unknown): CompanyCurrency {
  return value === 'USD' || value === 'GBP' || value === 'SAR' || value === 'AED' ? value : 'PKR'
}

function toProfile(wire: WireCompanyProfile): CompanyProfile {
  return {
    id: wire.id,
    name: wire.name,
    email: wire.email,
    phone: wire.phone ?? null,
    industry: wire.industry ?? null,
    legalName: wire.legalName ?? null,
    address: wire.address ?? null,
    website: wire.website ?? null,
    defaultCurrency: asCurrency(wire.defaultCurrency),
    logoUrl: wire.logoUrl ?? null,
    termsAndConditions: wire.termsAndConditions ?? null,
    subscriptionType: wire.subscriptionType ?? 'monthly',
    subscriptionPlan: wire.subscriptionPlan ?? 'basic',
    status: wire.status ?? 'active',
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

export async function getCompanyProfile(): Promise<CompanyProfile> {
  const profile = await http.get<WireCompanyProfile>(endpoints.companyProfile.get)
  return toProfile(profile)
}

export async function updateCompanyProfile(
  input: UpdateCompanyProfileInput,
): Promise<CompanyProfile> {
  const updated = await http.patch<WireCompanyProfile>(endpoints.companyProfile.update, input)
  return toProfile(updated)
}

export async function uploadCompanyLogo(file: File): Promise<CompanyProfile> {
  const formData = new FormData()
  formData.append('file', file)
  const updated = await http.upload<WireCompanyProfile>(
    endpoints.companyProfile.uploadLogo,
    formData,
  )
  return toProfile(updated)
}
