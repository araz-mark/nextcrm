/** Currencies allowed by the backend CHECK constraint. */
export type CompanyCurrency = 'PKR' | 'USD' | 'GBP' | 'SAR' | 'AED'

/** Company identity printed on invoices and proposals. */
export interface CompanyProfile {
  id: string
  name: string
  email: string
  phone: string | null
  industry: string | null
  legalName: string | null
  address: string | null
  website: string | null
  defaultCurrency: CompanyCurrency
  logoUrl: string | null
  termsAndConditions: string | null
  subscriptionType: string
  subscriptionPlan: string
  status: string
  createdAt: string
  updatedAt: string
}

/** Omitted keys stay untouched; explicit nulls clear optional fields. */
export interface UpdateCompanyProfileInput {
  name?: string
  email?: string
  phone?: string | null
  legalName?: string | null
  address?: string | null
  website?: string | null
  defaultCurrency?: CompanyCurrency
  logoUrl?: string | null
  termsAndConditions?: string | null
}
