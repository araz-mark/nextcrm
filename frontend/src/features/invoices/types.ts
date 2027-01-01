import type { CompanyCurrency } from '@/features/company-profile/types'

/**
 * Domain types for invoices.
 *
 * Mirrors `backend/services/invoices/src/api/schemas.py` and the `invoices` /
 * `invoice_items` models. Money values are plain numbers here; `api.ts`
 * converts the backend's Decimal strings at the boundary.
 */

/** Mirrors the currency check constraint on `invoices`. */
export type InvoiceCurrency = CompanyCurrency

/** One ordered line item (mirrors `InvoiceItemResponse`). */
export interface InvoiceItem {
  id: string
  tenantId: string
  invoiceId: string
  catalogItemId: string | null
  catalogVariantId: string | null
  description: string
  quantity: number
  unitPrice: number
  amount: number
  position: number
  createdAt: string
  updatedAt: string
}

/** One invoice with its ordered line items (mirrors `InvoiceResponse`). */
export interface Invoice {
  id: string
  tenantId: string
  leadId: string | null
  invoiceNumber: string
  issueDate: string
  dueDate: string | null
  currency: InvoiceCurrency
  customerName: string
  customerEmail: string | null
  customerPhone: string | null
  customerAddress: string | null
  notes: string | null
  subtotal: number
  discountPercent: number
  taxPercent: number
  total: number
  createdBy: string | null
  createdAt: string
  updatedAt: string
  items: InvoiceItem[]
}

export interface InvoiceListParams {
  page?: number
  pageSize?: number
  q?: string
}

export interface InvoiceListResult {
  items: Invoice[]
  total: number
  page: number
  pageSize: number
}

// ---------------------------------------------------------------------------
// Write models (mirror CreateInvoiceRequest / UpdateInvoiceRequest)
// ---------------------------------------------------------------------------

export interface InvoiceItemInput {
  catalogItemId?: string | null
  catalogVariantId?: string | null
  description: string
  quantity: number
  unitPrice: number
}

/** Payload for creating/updating an invoice from the invoice drawer. */
export interface CreateInvoiceInput {
  leadId?: string | null
  /** ISO date (`YYYY-MM-DD`). */
  issueDate?: string | null
  /** ISO date (`YYYY-MM-DD`). */
  dueDate?: string | null
  currency: InvoiceCurrency
  customerName: string
  customerEmail?: string | null
  customerPhone?: string | null
  customerAddress?: string | null
  notes?: string | null
  discountPercent: number
  taxPercent: number
  items: InvoiceItemInput[]
}

export type UpdateInvoiceInput = Partial<CreateInvoiceInput>

// ---------------------------------------------------------------------------
// Drawer form options (mirrors `GET /invoices/form-options`)
// ---------------------------------------------------------------------------

export interface InvoiceCatalogVariantOption {
  id: string
  title: string
  price: number | null
  isDefault: boolean
}

export interface InvoiceCatalogItemOption {
  id: string
  name: string
  itemType: 'product' | 'service'
  currency: string
  taxable: boolean
  /** Fraction 0..1 as stored on `catalog_items.tax_rate`. */
  taxRate: number | null
  variants: InvoiceCatalogVariantOption[]
}

export interface InvoiceFormOptions {
  nextNumber: string
  catalogItems: InvoiceCatalogItemOption[]
}
