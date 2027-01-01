import type {
  AccountType,
  AccountingContact,
  AccountingCurrency,
  AccountingFormOptions,
  AccountingOverview,
  AccountingPayment,
  BalanceSheetLine,
  BalanceSheetReport,
  BillCatalogItemOption,
  BillCatalogVariantOption,
  BillListParams,
  BillListResult,
  ChannelSummary,
  ContactType,
  CreateAccountingContactInput,
  CreateFinancialAccountInput,
  CreateLedgerAccountInput,
  CreatePaymentInput,
  CreateVendorBillInput,
  DailyCashflowPoint,
  FinancialAccount,
  FinancialAccountKind,
  LedgerAccount,
  LedgerAccountBrief,
  LedgerQueryParams,
  LedgerStatement,
  LedgerStatementLine,
  OpenBillOption,
  OpenInvoiceOption,
  OverviewMetrics,
  OverviewWindow,
  PaginationMeta,
  PayableItem,
  PayableListParams,
  PayablesResult,
  PayablesSummary,
  PaymentDirection,
  PaymentListParams,
  PaymentListResult,
  PaymentStatus,
  ProfitLossLine,
  ProfitLossReport,
  ReceivableItem,
  ReceivableListParams,
  ReceivablesResult,
  ReceivablesSummary,
  UpdateAccountingContactInput,
  UpdateFinancialAccountInput,
  UpdateLedgerAccountInput,
  UpdatePaymentInput,
  UpdateVendorBillInput,
  VendorBill,
  VendorBillItem,
} from '@/features/accounts/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/accounting` (mounted at
 * `/api/v1/accounting`).
 *
 * Reads and document writes (bills, receipts/payments) are open to every
 * authenticated tenant member; deleting documents and managing the chart of
 * accounts, money accounts and contacts are admin-only. All responses arrive
 * camelCased from `http.ts`; Decimal values are converted to numbers here.
 */

// ---------------------------------------------------------------------------
// Wire shapes (backend payloads after the camelCase transform)
// ---------------------------------------------------------------------------

interface WirePaginationMeta {
  page?: unknown
  pageSize?: unknown
  totalItems?: unknown
  totalPages?: unknown
  hasNext?: boolean
  hasPrev?: boolean
}

interface WireLedgerAccount {
  id: string
  tenantId?: string | null
  code: string
  name: string
  accountType?: string | null
  accountSubtype?: string | null
  systemKey?: string | null
  description?: string | null
  isActive?: boolean | null
  debitTotal?: unknown
  creditTotal?: unknown
  balance?: unknown
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireFinancialAccount {
  id: string
  tenantId?: string | null
  name: string
  kind?: string | null
  provider?: string | null
  accountNumber?: string | null
  currency?: string | null
  ledgerAccountId: string
  ledgerAccountCode?: string | null
  isActive?: boolean | null
  notes?: string | null
  balance?: unknown
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireContact {
  id: string
  tenantId?: string | null
  name: string
  contactType?: string | null
  email?: string | null
  phone?: string | null
  address?: string | null
  notes?: string | null
  isActive?: boolean | null
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireVendorBillItem {
  id: string
  tenantId?: string | null
  billId?: string | null
  catalogItemId?: string | null
  catalogVariantId?: string | null
  description: string
  quantity?: unknown
  unitCost?: unknown
  amount?: unknown
  position?: unknown
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireVendorBill {
  id: string
  tenantId?: string | null
  vendorId?: string | null
  billNumber: string
  issueDate?: string | null
  dueDate?: string | null
  currency?: string | null
  vendorName: string
  vendorEmail?: string | null
  vendorPhone?: string | null
  vendorAddress?: string | null
  notes?: string | null
  subtotal?: unknown
  taxPercent?: unknown
  total?: unknown
  paidAmount?: unknown
  balanceDue?: unknown
  paymentStatus?: string | null
  isOverdue?: boolean | null
  createdBy?: string | null
  createdAt?: string | null
  updatedAt?: string | null
  items?: WireVendorBillItem[]
}

interface WirePayment {
  id: string
  tenantId?: string | null
  paymentNumber: string
  direction?: string | null
  financialAccountId: string
  financialAccountName?: string | null
  contactId?: string | null
  contactName?: string | null
  partyName: string
  invoiceId?: string | null
  invoiceNumber?: string | null
  billId?: string | null
  billNumber?: string | null
  categoryAccountId?: string | null
  categoryAccountName?: string | null
  amount?: unknown
  paymentDate?: string | null
  reference?: string | null
  notes?: string | null
  createdBy?: string | null
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireOpenInvoiceOption {
  id: string
  invoiceNumber: string
  issueDate?: string | null
  dueDate?: string | null
  currency?: string | null
  customerName: string
  total?: unknown
  paidAmount?: unknown
  balanceDue?: unknown
}

interface WireOpenBillOption {
  id: string
  billNumber: string
  issueDate?: string | null
  dueDate?: string | null
  currency?: string | null
  vendorName: string
  total?: unknown
  paidAmount?: unknown
  balanceDue?: unknown
}

interface WireCatalogVariantOption {
  id: string
  title: string
  price?: unknown
  costPrice?: unknown
  isDefault?: boolean | null
}

interface WireCatalogItemOption {
  id: string
  name: string
  itemType?: string | null
  currency?: string | null
  variants?: WireCatalogVariantOption[]
}

interface WireFormOptions {
  nextBillNumber?: string | null
  nextPaymentNumber?: string | null
  financialAccounts?: WireFinancialAccount[]
  contacts?: WireContact[]
  ledgerAccounts?: WireLedgerAccount[]
  openInvoices?: WireOpenInvoiceOption[]
  openBills?: WireOpenBillOption[]
  catalogItems?: WireCatalogItemOption[]
}

interface WireLedgerAccountBrief {
  id: string
  code: string
  name: string
  accountType?: string | null
  financialAccountId?: string | null
  financialAccountName?: string | null
}

interface WireLedgerLine {
  id: string
  entryId: string
  entryNumber: string
  entryDate?: string | null
  sourceType?: string | null
  memo?: string | null
  description?: string | null
  ledgerAccountId: string
  accountCode: string
  accountName: string
  accountType?: string | null
  contactId?: string | null
  contactName?: string | null
  debit?: unknown
  credit?: unknown
  amount?: unknown
  runningBalance?: unknown
  paymentDirection?: string | null
  paymentNumber?: string | null
  partyName?: string | null
  reference?: string | null
  financialAccountId?: string | null
  channelName?: string | null
  channelKind?: string | null
  invoiceNumber?: string | null
  billNumber?: string | null
  documentNumber?: string | null
}

interface WireLedgerStatement {
  account?: WireLedgerAccountBrief | null
  openingBalance?: unknown
  closingBalance?: unknown
  periodDebit?: unknown
  periodCredit?: unknown
  fromDate?: string | null
  toDate?: string | null
  items?: WireLedgerLine[]
  meta?: WirePaginationMeta
}

interface WireReceivableItem {
  id: string
  invoiceNumber: string
  issueDate?: string | null
  dueDate?: string | null
  currency?: string | null
  customerName: string
  customerEmail?: string | null
  total?: unknown
  paidAmount?: unknown
  balanceDue?: unknown
  paymentStatus?: string | null
  isOverdue?: boolean | null
}

interface WireReceivablesSummary {
  totalDocuments?: unknown
  totalInvoiced?: unknown
  totalPaid?: unknown
  totalOutstanding?: unknown
}

interface WireReceivablesResult {
  items?: WireReceivableItem[]
  summary?: WireReceivablesSummary
  meta?: WirePaginationMeta
}

interface WirePayableItem {
  id: string
  billNumber: string
  issueDate?: string | null
  dueDate?: string | null
  currency?: string | null
  vendorName: string
  total?: unknown
  paidAmount?: unknown
  balanceDue?: unknown
  paymentStatus?: string | null
  isOverdue?: boolean | null
}

interface WirePayablesSummary {
  totalDocuments?: unknown
  totalBilled?: unknown
  totalPaid?: unknown
  totalOutstanding?: unknown
}

interface WirePayablesResult {
  items?: WirePayableItem[]
  summary?: WirePayablesSummary
  meta?: WirePaginationMeta
}

interface WireProfitLossLine {
  id: string
  code: string
  name: string
  accountSubtype?: string | null
  amount?: unknown
}

interface WireProfitLoss {
  fromDate?: string | null
  toDate?: string | null
  income?: WireProfitLossLine[]
  expenses?: WireProfitLossLine[]
  totalIncome?: unknown
  totalExpense?: unknown
  cogs?: unknown
  grossProfit?: unknown
  netProfit?: unknown
}

interface WireBalanceSheetLine {
  id: string
  code: string
  name: string
  accountSubtype?: string | null
  balance?: unknown
}

interface WireBalanceSheet {
  asOf?: string | null
  assets?: WireBalanceSheetLine[]
  liabilities?: WireBalanceSheetLine[]
  equity?: WireBalanceSheetLine[]
  totalAssets?: unknown
  totalLiabilities?: unknown
  totalEquity?: unknown
  retainedEarnings?: unknown
  isBalanced?: boolean | null
}

interface WireOverview {
  window?: {
    days?: unknown
    startDate?: string | null
    endDate?: string | null
  }
  metrics?: {
    amountReceived?: unknown
    amountPaid?: unknown
    netCashFlow?: unknown
    totalIncome?: unknown
    totalExpense?: unknown
    grossProfit?: unknown
    profitLoss?: unknown
    receivablesOutstanding?: unknown
    payablesOutstanding?: unknown
    moneyBalance?: unknown
  }
  dailySeries?: {
    date?: string | null
    received?: unknown
    paid?: unknown
    net?: unknown
  }[]
  channels?: {
    id: string
    name: string
    kind?: string | null
    provider?: string | null
    currency?: string | null
    isActive?: boolean | null
    received?: unknown
    paid?: unknown
    balance?: unknown
  }[]
  recentPayments?: WirePayment[]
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

function toDateOnly(value: unknown): string {
  return typeof value === 'string' ? value.slice(0, 10) : ''
}

function toOptionalDate(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value.slice(0, 10) : null
}

function asCurrency(value: unknown): AccountingCurrency {
  return value === 'USD' || value === 'GBP' || value === 'SAR' || value === 'AED' ? value : 'PKR'
}

function asAccountType(value: unknown): AccountType {
  return value === 'liability' ||
    value === 'equity' ||
    value === 'income' ||
    value === 'expense'
    ? value
    : 'asset'
}

function asFinancialKind(value: unknown): FinancialAccountKind {
  return value === 'cash' ||
    value === 'bank' ||
    value === 'mobile_wallet' ||
    value === 'card' ||
    value === 'other'
    ? value
    : 'other'
}

function asContactType(value: unknown): ContactType {
  return value === 'vendor' || value === 'both' ? value : 'customer'
}

function asDirection(value: unknown): PaymentDirection {
  return value === 'out' ? 'out' : 'in'
}

function asPaymentStatus(value: unknown): PaymentStatus {
  return value === 'paid' || value === 'partial' ? value : 'unpaid'
}

function toMeta(
  wire: WirePaginationMeta | undefined,
  fallbackPage: number,
  fallbackPageSize: number,
): PaginationMeta {
  return {
    page: toInt(wire?.page, fallbackPage),
    pageSize: toInt(wire?.pageSize, fallbackPageSize),
    totalItems: toInt(wire?.totalItems, 0),
    totalPages: toInt(wire?.totalPages, 0),
    hasNext: Boolean(wire?.hasNext),
    hasPrev: Boolean(wire?.hasPrev),
  }
}

function toLedgerAccount(wire: WireLedgerAccount): LedgerAccount {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    code: wire.code,
    name: wire.name,
    accountType: asAccountType(wire.accountType),
    accountSubtype: wire.accountSubtype ?? '',
    systemKey: toOptionalText(wire.systemKey),
    description: toOptionalText(wire.description),
    isActive: wire.isActive !== false,
    debitTotal: toNumber(wire.debitTotal),
    creditTotal: toNumber(wire.creditTotal),
    balance: toNumber(wire.balance),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toFinancialAccount(wire: WireFinancialAccount): FinancialAccount {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    name: wire.name,
    kind: asFinancialKind(wire.kind),
    provider: toOptionalText(wire.provider),
    accountNumber: toOptionalText(wire.accountNumber),
    currency: asCurrency(wire.currency),
    ledgerAccountId: wire.ledgerAccountId,
    ledgerAccountCode: toOptionalText(wire.ledgerAccountCode),
    isActive: wire.isActive !== false,
    notes: toOptionalText(wire.notes),
    balance: toNumber(wire.balance),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toContact(wire: WireContact): AccountingContact {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    name: wire.name,
    contactType: asContactType(wire.contactType),
    email: toOptionalText(wire.email),
    phone: toOptionalText(wire.phone),
    address: toOptionalText(wire.address),
    notes: toOptionalText(wire.notes),
    isActive: wire.isActive !== false,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toVendorBillItem(wire: WireVendorBillItem, billId: string): VendorBillItem {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    billId: wire.billId ?? billId,
    catalogItemId: toOptionalText(wire.catalogItemId),
    catalogVariantId: toOptionalText(wire.catalogVariantId),
    description: wire.description,
    quantity: toNumber(wire.quantity),
    unitCost: toNumber(wire.unitCost),
    amount: toNumber(wire.amount),
    position: toInt(wire.position, 0),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toVendorBill(wire: WireVendorBill): VendorBill {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    vendorId: toOptionalText(wire.vendorId),
    billNumber: wire.billNumber,
    issueDate: toDateOnly(wire.issueDate),
    dueDate: toOptionalDate(wire.dueDate),
    currency: asCurrency(wire.currency),
    vendorName: wire.vendorName,
    vendorEmail: toOptionalText(wire.vendorEmail),
    vendorPhone: toOptionalText(wire.vendorPhone),
    vendorAddress: toOptionalText(wire.vendorAddress),
    notes: toOptionalText(wire.notes),
    subtotal: toNumber(wire.subtotal),
    taxPercent: toNumber(wire.taxPercent),
    total: toNumber(wire.total),
    paidAmount: toNumber(wire.paidAmount),
    balanceDue: toNumber(wire.balanceDue),
    paymentStatus: asPaymentStatus(wire.paymentStatus),
    isOverdue: Boolean(wire.isOverdue),
    createdBy: toOptionalText(wire.createdBy),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
    items: (wire.items ?? []).map((item) => toVendorBillItem(item, wire.id)),
  }
}

function toPayment(wire: WirePayment): AccountingPayment {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    paymentNumber: wire.paymentNumber,
    direction: asDirection(wire.direction),
    financialAccountId: wire.financialAccountId,
    financialAccountName: toOptionalText(wire.financialAccountName),
    contactId: toOptionalText(wire.contactId),
    contactName: toOptionalText(wire.contactName),
    partyName: wire.partyName,
    invoiceId: toOptionalText(wire.invoiceId),
    invoiceNumber: toOptionalText(wire.invoiceNumber),
    billId: toOptionalText(wire.billId),
    billNumber: toOptionalText(wire.billNumber),
    categoryAccountId: toOptionalText(wire.categoryAccountId),
    categoryAccountName: toOptionalText(wire.categoryAccountName),
    amount: toNumber(wire.amount),
    paymentDate: toDateOnly(wire.paymentDate),
    reference: toOptionalText(wire.reference),
    notes: toOptionalText(wire.notes),
    createdBy: toOptionalText(wire.createdBy),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toOpenInvoiceOption(wire: WireOpenInvoiceOption): OpenInvoiceOption {
  return {
    id: wire.id,
    invoiceNumber: wire.invoiceNumber,
    issueDate: toDateOnly(wire.issueDate),
    dueDate: toOptionalDate(wire.dueDate),
    currency: asCurrency(wire.currency),
    customerName: wire.customerName,
    total: toNumber(wire.total),
    paidAmount: toNumber(wire.paidAmount),
    balanceDue: toNumber(wire.balanceDue),
  }
}

function toOpenBillOption(wire: WireOpenBillOption): OpenBillOption {
  return {
    id: wire.id,
    billNumber: wire.billNumber,
    issueDate: toDateOnly(wire.issueDate),
    dueDate: toOptionalDate(wire.dueDate),
    currency: asCurrency(wire.currency),
    vendorName: wire.vendorName,
    total: toNumber(wire.total),
    paidAmount: toNumber(wire.paidAmount),
    balanceDue: toNumber(wire.balanceDue),
  }
}

function toCatalogVariantOption(wire: WireCatalogVariantOption): BillCatalogVariantOption {
  return {
    id: wire.id,
    title: wire.title,
    price: toOptionalNumber(wire.price),
    costPrice: toOptionalNumber(wire.costPrice),
    isDefault: Boolean(wire.isDefault),
  }
}

function toCatalogItemOption(wire: WireCatalogItemOption): BillCatalogItemOption {
  return {
    id: wire.id,
    name: wire.name,
    itemType: wire.itemType === 'product' ? 'product' : 'service',
    currency: asCurrency(wire.currency),
    variants: (wire.variants ?? []).map(toCatalogVariantOption),
  }
}

function toLedgerBrief(wire: WireLedgerAccountBrief): LedgerAccountBrief {
  return {
    id: wire.id,
    code: wire.code,
    name: wire.name,
    accountType: asAccountType(wire.accountType),
    financialAccountId: toOptionalText(wire.financialAccountId),
    financialAccountName: toOptionalText(wire.financialAccountName),
  }
}

function toLedgerLine(wire: WireLedgerLine): LedgerStatementLine {
  return {
    id: wire.id,
    entryId: wire.entryId,
    entryNumber: wire.entryNumber,
    entryDate: toDateOnly(wire.entryDate),
    sourceType: wire.sourceType ?? 'adjustment',
    memo: toOptionalText(wire.memo),
    description: toOptionalText(wire.description),
    ledgerAccountId: wire.ledgerAccountId,
    accountCode: wire.accountCode,
    accountName: wire.accountName,
    accountType: asAccountType(wire.accountType),
    contactId: toOptionalText(wire.contactId),
    contactName: toOptionalText(wire.contactName),
    debit: toNumber(wire.debit),
    credit: toNumber(wire.credit),
    amount: toNumber(wire.amount),
    runningBalance: toNumber(wire.runningBalance),
    paymentDirection: wire.paymentDirection ? asDirection(wire.paymentDirection) : null,
    paymentNumber: toOptionalText(wire.paymentNumber),
    partyName: toOptionalText(wire.partyName),
    reference: toOptionalText(wire.reference),
    financialAccountId: toOptionalText(wire.financialAccountId),
    channelName: toOptionalText(wire.channelName),
    channelKind: wire.channelKind ? asFinancialKind(wire.channelKind) : null,
    invoiceNumber: toOptionalText(wire.invoiceNumber),
    billNumber: toOptionalText(wire.billNumber),
    documentNumber: toOptionalText(wire.documentNumber),
  }
}

function toReceivable(wire: WireReceivableItem): ReceivableItem {
  return {
    id: wire.id,
    invoiceNumber: wire.invoiceNumber,
    issueDate: toDateOnly(wire.issueDate),
    dueDate: toOptionalDate(wire.dueDate),
    currency: asCurrency(wire.currency),
    customerName: wire.customerName,
    customerEmail: toOptionalText(wire.customerEmail),
    total: toNumber(wire.total),
    paidAmount: toNumber(wire.paidAmount),
    balanceDue: toNumber(wire.balanceDue),
    paymentStatus: asPaymentStatus(wire.paymentStatus),
    isOverdue: Boolean(wire.isOverdue),
  }
}

function toPayable(wire: WirePayableItem): PayableItem {
  return {
    id: wire.id,
    billNumber: wire.billNumber,
    issueDate: toDateOnly(wire.issueDate),
    dueDate: toOptionalDate(wire.dueDate),
    currency: asCurrency(wire.currency),
    vendorName: wire.vendorName,
    total: toNumber(wire.total),
    paidAmount: toNumber(wire.paidAmount),
    balanceDue: toNumber(wire.balanceDue),
    paymentStatus: asPaymentStatus(wire.paymentStatus),
    isOverdue: Boolean(wire.isOverdue),
  }
}

function toProfitLossLine(wire: WireProfitLossLine): ProfitLossLine {
  return {
    id: String(wire.id),
    code: wire.code,
    name: wire.name,
    accountSubtype: wire.accountSubtype ?? '',
    amount: toNumber(wire.amount),
  }
}

function toBalanceSheetLine(wire: WireBalanceSheetLine): BalanceSheetLine {
  return {
    id: String(wire.id),
    code: wire.code,
    name: wire.name,
    accountSubtype: wire.accountSubtype ?? '',
    balance: toNumber(wire.balance),
  }
}

// ---------------------------------------------------------------------------
// Chart of accounts
// ---------------------------------------------------------------------------

export async function listLedgerAccounts(params?: {
  accountType?: AccountType
  includeInactive?: boolean
}): Promise<LedgerAccount[]> {
  const response = await http.get<{ items?: WireLedgerAccount[] }>(
    endpoints.accounting.ledgerAccounts,
    { params: { accountType: params?.accountType, includeInactive: params?.includeInactive } },
  )
  return (response.items ?? []).map(toLedgerAccount)
}

export async function createLedgerAccount(
  input: CreateLedgerAccountInput,
): Promise<LedgerAccount> {
  const created = await http.post<WireLedgerAccount>(endpoints.accounting.ledgerAccounts, input)
  return toLedgerAccount(created)
}

export async function updateLedgerAccount(
  id: string,
  input: UpdateLedgerAccountInput,
): Promise<LedgerAccount> {
  const updated = await http.patch<WireLedgerAccount>(endpoints.accounting.ledgerAccount(id), input)
  return toLedgerAccount(updated)
}

// ---------------------------------------------------------------------------
// Money accounts
// ---------------------------------------------------------------------------

export async function listFinancialAccounts(includeInactive = false): Promise<FinancialAccount[]> {
  const response = await http.get<{ items?: WireFinancialAccount[] }>(
    endpoints.accounting.financialAccounts,
    { params: { includeInactive } },
  )
  return (response.items ?? []).map(toFinancialAccount)
}

export async function createFinancialAccount(
  input: CreateFinancialAccountInput,
): Promise<FinancialAccount> {
  const created = await http.post<WireFinancialAccount>(
    endpoints.accounting.financialAccounts,
    input,
  )
  return toFinancialAccount(created)
}

export async function updateFinancialAccount(
  id: string,
  input: UpdateFinancialAccountInput,
): Promise<FinancialAccount> {
  const updated = await http.patch<WireFinancialAccount>(
    endpoints.accounting.financialAccount(id),
    input,
  )
  return toFinancialAccount(updated)
}

export async function deleteFinancialAccount(id: string): Promise<void> {
  await http.delete<{ message: string; id: string }>(endpoints.accounting.financialAccount(id))
}

// ---------------------------------------------------------------------------
// Contacts
// ---------------------------------------------------------------------------

export async function listContacts(params?: {
  contactType?: ContactType
  q?: string
  includeInactive?: boolean
}): Promise<AccountingContact[]> {
  const response = await http.get<{ items?: WireContact[] }>(endpoints.accounting.contacts, {
    params: {
      contactType: params?.contactType,
      q: params?.q,
      includeInactive: params?.includeInactive,
    },
  })
  return (response.items ?? []).map(toContact)
}

export async function createContact(
  input: CreateAccountingContactInput,
): Promise<AccountingContact> {
  const created = await http.post<WireContact>(endpoints.accounting.contacts, input)
  return toContact(created)
}

export async function updateContact(
  id: string,
  input: UpdateAccountingContactInput,
): Promise<AccountingContact> {
  const updated = await http.patch<WireContact>(endpoints.accounting.contact(id), input)
  return toContact(updated)
}

export async function deleteContact(id: string): Promise<void> {
  await http.delete<{ message: string; id: string }>(endpoints.accounting.contact(id))
}

// ---------------------------------------------------------------------------
// Vendor bills
// ---------------------------------------------------------------------------

export async function listBills(params: BillListParams): Promise<BillListResult> {
  const response = await http.get<{
    items?: WireVendorBill[]
    meta?: WirePaginationMeta
  }>(endpoints.accounting.bills, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 20,
      q: params.q,
      status: params.status,
    },
  })
  const meta = toMeta(response.meta, params.page ?? 1, params.pageSize ?? 20)
  return {
    items: (response.items ?? []).map(toVendorBill),
    total: meta.totalItems,
    page: meta.page,
    pageSize: meta.pageSize,
  }
}

export async function getBill(id: string): Promise<VendorBill> {
  const bill = await http.get<WireVendorBill>(endpoints.accounting.bill(id))
  return toVendorBill(bill)
}

export async function createBill(input: CreateVendorBillInput): Promise<VendorBill> {
  const created = await http.post<WireVendorBill>(endpoints.accounting.bills, input)
  return toVendorBill(created)
}

export async function updateBill(id: string, input: UpdateVendorBillInput): Promise<VendorBill> {
  const updated = await http.patch<WireVendorBill>(endpoints.accounting.bill(id), input)
  return toVendorBill(updated)
}

export async function deleteBill(id: string): Promise<void> {
  await http.delete<{ message: string; id: string }>(endpoints.accounting.bill(id))
}

// ---------------------------------------------------------------------------
// Payments / receipts
// ---------------------------------------------------------------------------

export async function listPayments(params: PaymentListParams): Promise<PaymentListResult> {
  const response = await http.get<{
    items?: WirePayment[]
    meta?: WirePaginationMeta
  }>(endpoints.accounting.payments, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 20,
      direction: params.direction,
      financialAccountId: params.financialAccountId,
      contactId: params.contactId,
      invoiceId: params.invoiceId,
      billId: params.billId,
      fromDate: params.fromDate,
      toDate: params.toDate,
      q: params.q,
    },
  })
  const meta = toMeta(response.meta, params.page ?? 1, params.pageSize ?? 20)
  return {
    items: (response.items ?? []).map(toPayment),
    total: meta.totalItems,
    page: meta.page,
    pageSize: meta.pageSize,
  }
}

export async function createPayment(input: CreatePaymentInput): Promise<AccountingPayment> {
  const created = await http.post<WirePayment>(endpoints.accounting.payments, input)
  return toPayment(created)
}

export async function updatePayment(
  id: string,
  input: UpdatePaymentInput,
): Promise<AccountingPayment> {
  const updated = await http.patch<WirePayment>(endpoints.accounting.payment(id), input)
  return toPayment(updated)
}

export async function deletePayment(id: string): Promise<void> {
  await http.delete<{ message: string; id: string }>(endpoints.accounting.payment(id))
}

// ---------------------------------------------------------------------------
// Form options
// ---------------------------------------------------------------------------

/** Next numbers plus accounts, contacts, open documents and catalog items. */
export async function getAccountingFormOptions(): Promise<AccountingFormOptions> {
  const response = await http.get<WireFormOptions>(endpoints.accounting.formOptions)
  return {
    nextBillNumber: response.nextBillNumber || 'BILL-0001',
    nextPaymentNumber: response.nextPaymentNumber || 'PMT-0001',
    financialAccounts: (response.financialAccounts ?? []).map(toFinancialAccount),
    contacts: (response.contacts ?? []).map(toContact),
    ledgerAccounts: (response.ledgerAccounts ?? []).map(toLedgerAccount),
    openInvoices: (response.openInvoices ?? []).map(toOpenInvoiceOption),
    openBills: (response.openBills ?? []).map(toOpenBillOption),
    catalogItems: (response.catalogItems ?? []).map(toCatalogItemOption),
  }
}

// ---------------------------------------------------------------------------
// Reports
// ---------------------------------------------------------------------------

export async function getLedgerStatement(params: LedgerQueryParams): Promise<LedgerStatement> {
  const response = await http.get<WireLedgerStatement>(endpoints.accounting.ledger, {
    params: {
      ledgerAccountId: params.ledgerAccountId,
      financialAccountId: params.financialAccountId,
      contactId: params.contactId,
      direction: params.direction,
      fromDate: params.fromDate,
      toDate: params.toDate,
      q: params.q,
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 25,
    },
  })
  return {
    account: response.account ? toLedgerBrief(response.account) : null,
    openingBalance: toNumber(response.openingBalance),
    closingBalance: toNumber(response.closingBalance),
    periodDebit: toNumber(response.periodDebit),
    periodCredit: toNumber(response.periodCredit),
    fromDate: toOptionalDate(response.fromDate),
    toDate: toOptionalDate(response.toDate),
    items: (response.items ?? []).map(toLedgerLine),
    meta: toMeta(response.meta, params.page ?? 1, params.pageSize ?? 25),
  }
}

export async function listReceivables(
  params: ReceivableListParams,
): Promise<ReceivablesResult> {
  const response = await http.get<WireReceivablesResult>(endpoints.accounting.receivables, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 20,
      q: params.q,
      status: params.status,
    },
  })
  const summary: ReceivablesSummary = {
    totalDocuments: toInt(response.summary?.totalDocuments, 0),
    totalInvoiced: toNumber(response.summary?.totalInvoiced),
    totalPaid: toNumber(response.summary?.totalPaid),
    totalOutstanding: toNumber(response.summary?.totalOutstanding),
  }
  return {
    items: (response.items ?? []).map(toReceivable),
    summary,
    meta: toMeta(response.meta, params.page ?? 1, params.pageSize ?? 20),
  }
}

export async function listPayables(params: PayableListParams): Promise<PayablesResult> {
  const response = await http.get<WirePayablesResult>(endpoints.accounting.payables, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 20,
      q: params.q,
      status: params.status,
    },
  })
  const summary: PayablesSummary = {
    totalDocuments: toInt(response.summary?.totalDocuments, 0),
    totalBilled: toNumber(response.summary?.totalBilled),
    totalPaid: toNumber(response.summary?.totalPaid),
    totalOutstanding: toNumber(response.summary?.totalOutstanding),
  }
  return {
    items: (response.items ?? []).map(toPayable),
    summary,
    meta: toMeta(response.meta, params.page ?? 1, params.pageSize ?? 20),
  }
}

export async function getProfitLoss(params: {
  fromDate?: string
  toDate?: string
}): Promise<ProfitLossReport> {
  const response = await http.get<WireProfitLoss>(endpoints.accounting.profitLoss, {
    params: { fromDate: params.fromDate, toDate: params.toDate },
  })
  return {
    fromDate: toOptionalDate(response.fromDate),
    toDate: toOptionalDate(response.toDate),
    income: (response.income ?? []).map(toProfitLossLine),
    expenses: (response.expenses ?? []).map(toProfitLossLine),
    totalIncome: toNumber(response.totalIncome),
    totalExpense: toNumber(response.totalExpense),
    cogs: toNumber(response.cogs),
    grossProfit: toNumber(response.grossProfit),
    netProfit: toNumber(response.netProfit),
  }
}

export async function getBalanceSheet(asOf?: string): Promise<BalanceSheetReport> {
  const response = await http.get<WireBalanceSheet>(endpoints.accounting.balanceSheet, {
    params: { asOf },
  })
  return {
    asOf: toDateOnly(response.asOf),
    assets: (response.assets ?? []).map(toBalanceSheetLine),
    liabilities: (response.liabilities ?? []).map(toBalanceSheetLine),
    equity: (response.equity ?? []).map(toBalanceSheetLine),
    totalAssets: toNumber(response.totalAssets),
    totalLiabilities: toNumber(response.totalLiabilities),
    totalEquity: toNumber(response.totalEquity),
    retainedEarnings: toNumber(response.retainedEarnings),
    isBalanced: Boolean(response.isBalanced),
  }
}

export async function getAccountingOverview(days = 60): Promise<AccountingOverview> {
  const response = await http.get<WireOverview>(endpoints.accounting.overview, {
    params: { days },
  })
  const window: OverviewWindow = {
    days: toInt(response.window?.days, days),
    startDate: toDateOnly(response.window?.startDate),
    endDate: toDateOnly(response.window?.endDate),
  }
  const metrics: OverviewMetrics = {
    amountReceived: toNumber(response.metrics?.amountReceived),
    amountPaid: toNumber(response.metrics?.amountPaid),
    netCashFlow: toNumber(response.metrics?.netCashFlow),
    totalIncome: toNumber(response.metrics?.totalIncome),
    totalExpense: toNumber(response.metrics?.totalExpense),
    grossProfit: toNumber(response.metrics?.grossProfit),
    profitLoss: toNumber(response.metrics?.profitLoss),
    receivablesOutstanding: toNumber(response.metrics?.receivablesOutstanding),
    payablesOutstanding: toNumber(response.metrics?.payablesOutstanding),
    moneyBalance: toNumber(response.metrics?.moneyBalance),
  }
  const dailySeries: DailyCashflowPoint[] = (response.dailySeries ?? []).map((point) => ({
    date: toDateOnly(point.date),
    received: toNumber(point.received),
    paid: toNumber(point.paid),
    net: toNumber(point.net),
  }))
  const channels: ChannelSummary[] = (response.channels ?? []).map((channel) => ({
    id: channel.id,
    name: channel.name,
    kind: asFinancialKind(channel.kind),
    provider: toOptionalText(channel.provider),
    currency: asCurrency(channel.currency),
    isActive: channel.isActive !== false,
    received: toNumber(channel.received),
    paid: toNumber(channel.paid),
    balance: toNumber(channel.balance),
  }))
  return {
    window,
    metrics,
    dailySeries,
    channels,
    recentPayments: (response.recentPayments ?? []).map(toPayment),
  }
}
