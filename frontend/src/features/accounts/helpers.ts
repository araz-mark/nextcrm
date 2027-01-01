import type {
  AccountType,
  AccountingCurrency,
  BillCatalogItemOption,
  BillCatalogVariantOption,
  ContactType,
  FinancialAccountKind,
  PaymentDirection,
  PaymentStatus,
} from '@/features/accounts/types'

/**
 * Pure helpers for the accounting feature.
 *
 * Bill totals mirror `backend/services/accounting/src/services/posting.py`
 * (`compute_bill_totals`, ROUND_HALF_UP on 2 decimals) so the live preview in
 * the bill drawer matches the amounts the API stores on save.
 */

export const ACCOUNTING_CURRENCIES: AccountingCurrency[] = ['PKR', 'USD', 'GBP', 'SAR', 'AED']

export const ACCOUNT_TYPE_LABELS: Record<AccountType, string> = {
  asset: 'Asset',
  liability: 'Liability',
  equity: 'Equity',
  income: 'Income',
  expense: 'Expense',
}

export const ACCOUNT_TYPE_OPTIONS: { value: AccountType; label: string }[] = (
  ['asset', 'liability', 'equity', 'income', 'expense'] as AccountType[]
).map((value) => ({ value, label: ACCOUNT_TYPE_LABELS[value] }))

export const FINANCIAL_KIND_LABELS: Record<FinancialAccountKind, string> = {
  cash: 'Cash',
  bank: 'Bank account',
  mobile_wallet: 'Mobile wallet',
  card: 'Card',
  other: 'Other',
}

export const FINANCIAL_KIND_OPTIONS: { value: FinancialAccountKind; label: string }[] = (
  ['bank', 'cash', 'mobile_wallet', 'card', 'other'] as FinancialAccountKind[]
).map((value) => ({ value, label: FINANCIAL_KIND_LABELS[value] }))

export const CONTACT_TYPE_LABELS: Record<ContactType, string> = {
  customer: 'Customer',
  vendor: 'Vendor',
  both: 'Customer & vendor',
}

export const CONTACT_TYPE_OPTIONS: { value: ContactType; label: string }[] = (
  ['customer', 'vendor', 'both'] as ContactType[]
).map((value) => ({ value, label: CONTACT_TYPE_LABELS[value] }))

export const DIRECTION_LABELS: Record<PaymentDirection, string> = {
  in: 'Received',
  out: 'Paid',
}

export const DIRECTION_OPTIONS: { value: PaymentDirection; label: string }[] = [
  { value: 'in', label: 'Money in (receipt)' },
  { value: 'out', label: 'Money out (payment)' },
]

export const PAYMENT_STATUS_LABELS: Record<PaymentStatus, string> = {
  unpaid: 'Unpaid',
  partial: 'Partial',
  paid: 'Paid',
}

export const RECEIVABLE_STATUS_OPTIONS: { value: PaymentStatus | 'overdue'; label: string }[] = [
  { value: 'unpaid', label: 'Unpaid' },
  { value: 'partial', label: 'Partial' },
  { value: 'paid', label: 'Paid' },
  { value: 'overdue', label: 'Overdue' },
]

export const SOURCE_TYPE_LABELS: Record<string, string> = {
  invoice: 'Invoice',
  bill: 'Vendor bill',
  payment: 'Receipt / payment',
  adjustment: 'Adjustment',
  opening: 'Opening balance',
}

/** Rounds a money value to 2 decimals, half-up, like the backend Decimal. */
export function roundMoney(value: number): number {
  if (!Number.isFinite(value)) {
    return 0
  }
  return Math.round((value + Number.EPSILON) * 100) / 100
}

/** Clamps a tax percent input into the 0..100 range the backend accepts. */
export function clampPercent(value: number): number {
  if (!Number.isFinite(value)) {
    return 0
  }
  return Math.min(100, Math.max(0, value))
}

/** `quantity * unitCost` rounded to 2 decimals. */
export function lineAmount(quantity: number, unitCost: number): number {
  const qty = Number.isFinite(quantity) ? quantity : 0
  const cost = Number.isFinite(unitCost) ? unitCost : 0
  return roundMoney(qty * cost)
}

/** Formats money with two fraction digits; falls back to code + number. */
export function formatAccountingMoney(
  value: number | null | undefined,
  currency: string = 'PKR',
): string {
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

/** Formats a signed balance (negative values rendered with a leading minus). */
export function formatSignedAccountingMoney(
  value: number | null | undefined,
  currency: string = 'PKR',
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—'
  }
  const absolute = formatAccountingMoney(Math.abs(value), currency)
  return value < 0 ? `−${absolute}` : absolute
}

/** UI-only bill line item while it is being edited in the bill drawer. */
export interface BillLineDraft {
  key: string
  catalogItemId: string | null
  catalogVariantId: string | null
  description: string
  quantity: number
  unitCost: number
}

export interface BillTotals {
  lineAmounts: number[]
  subtotal: number
  taxAmount: number
  total: number
}

let billLineCounter = 0

/** Stable React key for a draft bill line item. */
export function nextBillLineKey(): string {
  billLineCounter += 1
  return `bill_line_${Date.now().toString(36)}_${billLineCounter}`
}

/** Live bill totals matching the backend's ROUND_HALF_UP computation. */
export function computeBillTotals(
  items: { quantity: number; unitCost: number }[],
  taxPercent: number,
): BillTotals {
  const lineAmounts = items.map((item) => lineAmount(item.quantity, item.unitCost))
  const subtotal = roundMoney(lineAmounts.reduce((sum, amount) => sum + amount, 0))
  const tax = clampPercent(taxPercent)
  const taxAmount = roundMoney((subtotal * tax) / 100)
  const total = roundMoney(subtotal + taxAmount)
  return { lineAmounts, subtotal, taxAmount, total }
}

/** Encodes a catalog item (+ optional variant) for the bill line picker. */
export function billCatalogOptionValue(itemId: string, variantId?: string | null): string {
  return `${itemId}::${variantId ?? ''}`
}

/** Inverse of `billCatalogOptionValue`; returns null for malformed values. */
export function parseBillCatalogOptionValue(
  value: string,
): { itemId: string; variantId: string | null } | null {
  const [itemId, variantId] = value.split('::')
  if (!itemId) {
    return null
  }
  return { itemId, variantId: variantId ? variantId : null }
}

/** Default variant used when a catalog item is picked without a specific SKU. */
export function defaultVariantForBillItem(
  item: BillCatalogItemOption,
): BillCatalogVariantOption | null {
  if (item.variants.length === 0) {
    return null
  }
  return (
    item.variants.find((variant) => variant.isDefault) ??
    item.variants.find((variant) => variant.costPrice !== null) ??
    item.variants[0] ??
    null
  )
}
