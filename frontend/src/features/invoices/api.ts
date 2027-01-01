import type {
  CreateInvoiceInput,
  Invoice,
  InvoiceCatalogItemOption,
  InvoiceCatalogVariantOption,
  InvoiceCurrency,
  InvoiceFormOptions,
  InvoiceItem,
  InvoiceListParams,
  InvoiceListResult,
  UpdateInvoiceInput,
} from '@/features/invoices/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/invoices` (mounted at `/api/v1/invoices`).
 *
 * Reads, creates and updates are open to every authenticated tenant member;
 * deleting is admin-only. Responses embed ordered line items so the drawer and
 * table need no extra lookups.
 */

// ---------------------------------------------------------------------------
// Wire shapes (backend payloads after the camelCase transform)
// ---------------------------------------------------------------------------

interface WireInvoiceItem {
  id: string
  tenantId?: string | null
  invoiceId?: string | null
  catalogItemId?: string | null
  catalogVariantId?: string | null
  description: string
  quantity?: unknown
  unitPrice?: unknown
  amount?: unknown
  position?: unknown
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireInvoice {
  id: string
  tenantId?: string | null
  leadId?: string | null
  invoiceNumber: string
  issueDate?: string | null
  dueDate?: string | null
  currency?: string | null
  customerName: string
  customerEmail?: string | null
  customerPhone?: string | null
  customerAddress?: string | null
  notes?: string | null
  subtotal?: unknown
  discountPercent?: unknown
  taxPercent?: unknown
  total?: unknown
  createdBy?: string | null
  createdAt?: string | null
  updatedAt?: string | null
  items?: WireInvoiceItem[]
}

interface WireInvoicePage {
  items?: WireInvoice[]
  meta?: {
    page?: unknown
    pageSize?: unknown
    totalItems?: unknown
  }
}

interface WireCatalogVariantOption {
  id: string
  title: string
  price?: unknown
  isDefault?: boolean | null
}

interface WireCatalogItemOption {
  id: string
  name: string
  itemType?: string | null
  currency?: string | null
  taxable?: boolean | null
  taxRate?: unknown
  variants?: WireCatalogVariantOption[]
}

interface WireFormOptions {
  nextNumber?: string | null
  catalogItems?: WireCatalogItemOption[]
}

// ---------------------------------------------------------------------------
// Normalizers
// ---------------------------------------------------------------------------

function toNumber(value: unknown, fallback = 0): number {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : fallback
  }
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : fallback
  }
  return fallback
}

function toOptionalNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === '') {
    return null
  }
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null
  }
  if (typeof value === 'string') {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function toInt(value: unknown, fallback: number): number {
  return toNumber(value, fallback)
}

function toOptionalText(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null
}

function asCurrency(value: unknown): InvoiceCurrency {
  return value === 'USD' || value === 'GBP' || value === 'SAR' || value === 'AED' ? value : 'PKR'
}

function toInvoiceItem(wire: WireInvoiceItem, invoiceId: string): InvoiceItem {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    invoiceId: wire.invoiceId ?? invoiceId,
    catalogItemId: wire.catalogItemId ?? null,
    catalogVariantId: wire.catalogVariantId ?? null,
    description: wire.description,
    quantity: toNumber(wire.quantity),
    unitPrice: toNumber(wire.unitPrice),
    amount: toNumber(wire.amount),
    position: toInt(wire.position, 0),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

/** Maps the backend InvoiceResponse onto the domain model. */
function toInvoice(wire: WireInvoice): Invoice {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    leadId: wire.leadId ?? null,
    invoiceNumber: wire.invoiceNumber,
    issueDate: (wire.issueDate ?? '').slice(0, 10),
    dueDate: wire.dueDate ? wire.dueDate.slice(0, 10) : null,
    currency: asCurrency(wire.currency),
    customerName: wire.customerName,
    customerEmail: toOptionalText(wire.customerEmail),
    customerPhone: toOptionalText(wire.customerPhone),
    customerAddress: toOptionalText(wire.customerAddress),
    notes: toOptionalText(wire.notes),
    subtotal: toNumber(wire.subtotal),
    discountPercent: toNumber(wire.discountPercent),
    taxPercent: toNumber(wire.taxPercent),
    total: toNumber(wire.total),
    createdBy: wire.createdBy ?? null,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
    items: (wire.items ?? []).map((item) => toInvoiceItem(item, wire.id)),
  }
}

function toVariantOption(wire: WireCatalogVariantOption): InvoiceCatalogVariantOption {
  return {
    id: wire.id,
    title: wire.title,
    price: toOptionalNumber(wire.price),
    isDefault: Boolean(wire.isDefault),
  }
}

function toCatalogItemOption(wire: WireCatalogItemOption): InvoiceCatalogItemOption {
  return {
    id: wire.id,
    name: wire.name,
    itemType: wire.itemType === 'product' ? 'product' : 'service',
    currency: asCurrency(wire.currency),
    taxable: wire.taxable !== false,
    taxRate: toOptionalNumber(wire.taxRate),
    variants: (wire.variants ?? []).map(toVariantOption),
  }
}

// ---------------------------------------------------------------------------
// Invoices
// ---------------------------------------------------------------------------

export async function listInvoices(params: InvoiceListParams): Promise<InvoiceListResult> {
  const page = await http.get<WireInvoicePage>(endpoints.invoices.list, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 20,
      q: params.q,
    },
  })
  return {
    items: (page.items ?? []).map(toInvoice),
    total: toInt(page.meta?.totalItems, 0),
    page: toInt(page.meta?.page, params.page ?? 1),
    pageSize: toInt(page.meta?.pageSize, params.pageSize ?? 20),
  }
}

/** Next invoice number plus active catalog products/services with prices. */
export async function getInvoiceFormOptions(): Promise<InvoiceFormOptions> {
  const response = await http.get<WireFormOptions>(endpoints.invoices.formOptions)
  return {
    nextNumber: response.nextNumber || 'INV-0001',
    catalogItems: (response.catalogItems ?? []).map(toCatalogItemOption),
  }
}

export async function getInvoice(id: string): Promise<Invoice> {
  const invoice = await http.get<WireInvoice>(endpoints.invoices.detail(id))
  return toInvoice(invoice)
}

export async function createInvoice(input: CreateInvoiceInput): Promise<Invoice> {
  const created = await http.post<WireInvoice>(endpoints.invoices.create, input)
  return toInvoice(created)
}

/** Patches an invoice; `items` replaces the line items and totals recompute. */
export async function updateInvoice(id: string, input: UpdateInvoiceInput): Promise<Invoice> {
  const updated = await http.patch<WireInvoice>(endpoints.invoices.update(id), input)
  return toInvoice(updated)
}

export async function deleteInvoice(id: string): Promise<void> {
  await http.delete<{ message: string; invoiceId: string }>(endpoints.invoices.remove(id))
}
