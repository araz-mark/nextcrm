import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'
import type { CompanyProfile } from '@/features/company-profile/types'
import type {
  Invoice,
  InvoiceCatalogItemOption,
  InvoiceCatalogVariantOption,
  InvoiceCurrency,
} from '@/features/invoices/types'

/**
 * Pure helpers for the invoice feature.
 *
 * Totals mirror `backend/services/invoices/src/services/invoice_service.py`
 * (ROUND_HALF_UP on 2 decimals) so the live preview in the drawer matches the
 * amounts the API stores on save. `print.ts` renders the same data to a
 * standalone dark invoice document.
 */

/** Currencies allowed by the backend CHECK constraint. */
export const INVOICE_CURRENCIES: InvoiceCurrency[] = ['PKR', 'USD', 'GBP', 'SAR', 'AED']

/** UI-only line item while it is being edited in the invoice drawer. */
export interface InvoiceLineDraft {
  key: string
  catalogItemId: string | null
  catalogVariantId: string | null
  description: string
  quantity: number
  unitPrice: number
}

export interface InvoiceTotals {
  lineAmounts: number[]
  subtotal: number
  discountAmount: number
  taxAmount: number
  total: number
}

/** Everything the printable invoice document needs, already formatted. */
export interface PrintableInvoiceItem {
  description: string
  quantity: number
  unitPrice: number
  amount: number
}

export interface PrintableInvoice {
  company: {
    name: string
    email: string | null
    phone: string | null
    address: string | null
    website: string | null
    logoUrl: string | null
  }
  invoiceNumber: string
  issueDate: string
  dueDate: string | null
  currency: string
  customerName: string
  customerEmail: string | null
  customerPhone: string | null
  customerAddress: string | null
  items: PrintableInvoiceItem[]
  subtotal: number
  discountPercent: number
  discountAmount: number
  taxPercent: number
  taxAmount: number
  total: number
  notes: string | null
}

export interface InvoiceDraftPrintInput {
  invoiceNumber: string
  issueDate: Dayjs | null
  dueDate: Dayjs | null
  currency: string
  customerName: string
  customerEmail: string
  customerPhone: string
  customerAddress: string
  lines: InvoiceLineDraft[]
  discountPercent: number
  taxPercent: number
  notes: string
}

let lineCounter = 0

/** Stable React key for a draft line item. */
export function nextLineKey(): string {
  lineCounter += 1
  return `line_${Date.now().toString(36)}_${lineCounter}`
}

/** Rounds a money value to 2 decimals, half-up, like the backend ``Decimal``. */
export function roundMoney(value: number): number {
  if (!Number.isFinite(value)) {
    return 0
  }
  return Math.round((value + Number.EPSILON) * 100) / 100
}

/** Clamps a percent input into the 0..100 range the backend accepts. */
export function clampPercent(value: number): number {
  if (!Number.isFinite(value)) {
    return 0
  }
  return Math.min(100, Math.max(0, value))
}

/** ``quantity * unit_price`` rounded to 2 decimals. */
export function lineAmount(quantity: number, unitPrice: number): number {
  const qty = Number.isFinite(quantity) ? quantity : 0
  const price = Number.isFinite(unitPrice) ? unitPrice : 0
  return roundMoney(qty * price)
}

/** Live invoice totals matching the backend's ROUND_HALF_UP computation. */
export function computeInvoiceTotals(
  items: { quantity: number; unitPrice: number }[],
  discountPercent: number,
  taxPercent: number,
): InvoiceTotals {
  const lineAmounts = items.map((item) => lineAmount(item.quantity, item.unitPrice))
  const subtotal = roundMoney(lineAmounts.reduce((sum, amount) => sum + amount, 0))
  const discount = clampPercent(discountPercent)
  const tax = clampPercent(taxPercent)
  const discountAmount = roundMoney((subtotal * discount) / 100)
  const taxable = subtotal - discountAmount
  const taxAmount = roundMoney((taxable * tax) / 100)
  const total = roundMoney(taxable + taxAmount)
  return { lineAmounts, subtotal, discountAmount, taxAmount, total }
}

/** Formats money with two fraction digits; falls back to code + number. */
export function formatInvoiceMoney(value: number | null | undefined, currency: string): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—'
  }
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  } catch {
    return `${currency} ${value.toFixed(2)}`
  }
}

/** Legal name when set, otherwise the tenant display name. */
export function companyDisplayName(profile: CompanyProfile | null | undefined): string {
  if (!profile) {
    return ''
  }
  const legal = profile.legalName?.trim()
  return legal && legal !== '' ? legal : profile.name.trim()
}

/** Two-letter initials for the logo fallback badge. */
export function companyInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) {
    return 'IN'
  }
  const first = parts[0]?.charAt(0) ?? ''
  const last = parts.length > 1 ? (parts[parts.length - 1]?.charAt(0) ?? '') : ''
  return `${first}${last}`.toUpperCase()
}

/** Encodes a catalog item (+ optional variant) for the line picker Select. */
export function catalogOptionValue(itemId: string, variantId?: string | null): string {
  return `${itemId}::${variantId ?? ''}`
}

/** Inverse of `catalogOptionValue`; returns null for malformed values. */
export function parseCatalogOptionValue(
  value: string,
): { itemId: string; variantId: string | null } | null {
  const [itemId, variantId] = value.split('::')
  if (!itemId) {
    return null
  }
  return { itemId, variantId: variantId ? variantId : null }
}

/** Default variant used when a catalog item is picked without a specific SKU. */
export function defaultVariantForOption(
  item: InvoiceCatalogItemOption,
): InvoiceCatalogVariantOption | null {
  if (item.variants.length === 0) {
    return null
  }
  return (
    item.variants.find((variant) => variant.isDefault) ??
    item.variants.find((variant) => variant.price !== null) ??
    item.variants[0] ??
    null
  )
}

function companyPrintableBlock(
  profile: CompanyProfile | null | undefined,
): PrintableInvoice['company'] {
  return {
    name: companyDisplayName(profile) || 'Your company',
    email: profile?.email ?? null,
    phone: profile?.phone ?? null,
    address: profile?.address ?? null,
    website: profile?.website ?? null,
    logoUrl: profile?.logoUrl ?? null,
  }
}

/** Builds the printable document from a stored invoice (Invoices table row). */
export function buildPrintableFromInvoice(
  invoice: Invoice,
  profile: CompanyProfile | null | undefined,
): PrintableInvoice {
  const totals = computeInvoiceTotals(invoice.items, invoice.discountPercent, invoice.taxPercent)
  return {
    company: companyPrintableBlock(profile),
    invoiceNumber: invoice.invoiceNumber,
    issueDate: invoice.issueDate ? dayjs(invoice.issueDate).format('DD MMM YYYY') : '—',
    dueDate: invoice.dueDate ? dayjs(invoice.dueDate).format('DD MMM YYYY') : null,
    currency: invoice.currency,
    customerName: invoice.customerName,
    customerEmail: invoice.customerEmail,
    customerPhone: invoice.customerPhone,
    customerAddress: invoice.customerAddress,
    items: invoice.items.map((item) => ({
      description: item.description,
      quantity: item.quantity,
      unitPrice: item.unitPrice,
      amount: lineAmount(item.quantity, item.unitPrice),
    })),
    subtotal: totals.subtotal,
    discountPercent: invoice.discountPercent,
    discountAmount: totals.discountAmount,
    taxPercent: invoice.taxPercent,
    taxAmount: totals.taxAmount,
    total: totals.total,
    notes: invoice.notes,
  }
}

/** Builds the printable document from the drawer's current (possibly unsaved) state. */
export function buildPrintableFromDraft(
  input: InvoiceDraftPrintInput,
  profile: CompanyProfile | null | undefined,
): PrintableInvoice {
  const totals = computeInvoiceTotals(input.lines, input.discountPercent, input.taxPercent)
  return {
    company: companyPrintableBlock(profile),
    invoiceNumber: input.invoiceNumber,
    issueDate: input.issueDate ? input.issueDate.format('DD MMM YYYY') : '—',
    dueDate: input.dueDate ? input.dueDate.format('DD MMM YYYY') : null,
    currency: input.currency,
    customerName: input.customerName.trim() || 'Customer',
    customerEmail: input.customerEmail.trim() || null,
    customerPhone: input.customerPhone.trim() || null,
    customerAddress: input.customerAddress.trim() || null,
    items: input.lines.map((line, index) => ({
      description: line.description.trim() || `Item ${index + 1}`,
      quantity: line.quantity,
      unitPrice: line.unitPrice,
      amount: totals.lineAmounts[index] ?? lineAmount(line.quantity, line.unitPrice),
    })),
    subtotal: totals.subtotal,
    discountPercent: clampPercent(input.discountPercent),
    discountAmount: totals.discountAmount,
    taxPercent: clampPercent(input.taxPercent),
    taxAmount: totals.taxAmount,
    total: totals.total,
    notes: input.notes.trim() || null,
  }
}
