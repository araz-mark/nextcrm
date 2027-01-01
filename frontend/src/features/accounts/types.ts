/**
 * Domain types for the accounting module.
 *
 * Mirrors `backend/services/accounting/src/api/schemas.py` and the `0019`
 * accounting migration. Money values are plain numbers here; `api.ts` converts
 * the backend's Decimal strings at the boundary.
 */

export type AccountingCurrency = 'PKR' | 'USD' | 'GBP' | 'SAR' | 'AED'

export type AccountType = 'asset' | 'liability' | 'equity' | 'income' | 'expense'

export type FinancialAccountKind = 'cash' | 'bank' | 'mobile_wallet' | 'card' | 'other'

export type ContactType = 'customer' | 'vendor' | 'both'

export type PaymentDirection = 'in' | 'out'

export type PaymentStatus = 'unpaid' | 'partial' | 'paid'

export type ReceivableStatusFilter = PaymentStatus | 'overdue'

export interface PaginationMeta {
  page: number
  pageSize: number
  totalItems: number
  totalPages: number
  hasNext: boolean
  hasPrev: boolean
}

// ---------------------------------------------------------------------------
// Chart of accounts
// ---------------------------------------------------------------------------

export interface LedgerAccount {
  id: string
  tenantId: string
  code: string
  name: string
  accountType: AccountType
  accountSubtype: string
  systemKey: string | null
  description: string | null
  isActive: boolean
  debitTotal: number
  creditTotal: number
  balance: number
  createdAt: string
  updatedAt: string
}

export interface CreateLedgerAccountInput {
  code: string
  name: string
  accountType: AccountType
  accountSubtype?: string | null
  description?: string | null
  isActive?: boolean
}

export interface UpdateLedgerAccountInput {
  name?: string
  accountSubtype?: string | null
  description?: string | null
  isActive?: boolean
}

// ---------------------------------------------------------------------------
// Money accounts (receiving / payment modes)
// ---------------------------------------------------------------------------

export interface FinancialAccount {
  id: string
  tenantId: string
  name: string
  kind: FinancialAccountKind
  provider: string | null
  accountNumber: string | null
  currency: AccountingCurrency
  ledgerAccountId: string
  ledgerAccountCode: string | null
  isActive: boolean
  notes: string | null
  balance: number
  createdAt: string
  updatedAt: string
}

export interface CreateFinancialAccountInput {
  name: string
  kind: FinancialAccountKind
  provider?: string | null
  accountNumber?: string | null
  currency: AccountingCurrency
  notes?: string | null
  isActive?: boolean
}

export interface UpdateFinancialAccountInput {
  name?: string
  kind?: FinancialAccountKind
  provider?: string | null
  accountNumber?: string | null
  currency?: AccountingCurrency
  notes?: string | null
  isActive?: boolean
}

// ---------------------------------------------------------------------------
// Contacts
// ---------------------------------------------------------------------------

export interface AccountingContact {
  id: string
  tenantId: string
  name: string
  contactType: ContactType
  email: string | null
  phone: string | null
  address: string | null
  notes: string | null
  isActive: boolean
  createdAt: string
  updatedAt: string
}

export interface CreateAccountingContactInput {
  name: string
  contactType: ContactType
  email?: string | null
  phone?: string | null
  address?: string | null
  notes?: string | null
  isActive?: boolean
}

export interface UpdateAccountingContactInput {
  name?: string
  contactType?: ContactType
  email?: string | null
  phone?: string | null
  address?: string | null
  notes?: string | null
  isActive?: boolean
}

// ---------------------------------------------------------------------------
// Vendor bills (payables)
// ---------------------------------------------------------------------------

export interface VendorBillItem {
  id: string
  tenantId: string
  billId: string
  catalogItemId: string | null
  catalogVariantId: string | null
  description: string
  quantity: number
  unitCost: number
  amount: number
  position: number
  createdAt: string
  updatedAt: string
}

export interface VendorBill {
  id: string
  tenantId: string
  vendorId: string | null
  billNumber: string
  issueDate: string
  dueDate: string | null
  currency: AccountingCurrency
  vendorName: string
  vendorEmail: string | null
  vendorPhone: string | null
  vendorAddress: string | null
  notes: string | null
  subtotal: number
  taxPercent: number
  total: number
  paidAmount: number
  balanceDue: number
  paymentStatus: PaymentStatus
  isOverdue: boolean
  createdBy: string | null
  createdAt: string
  updatedAt: string
  items: VendorBillItem[]
}

export interface VendorBillItemInput {
  catalogItemId?: string | null
  catalogVariantId?: string | null
  description: string
  quantity: number
  unitCost: number
}

export interface CreateVendorBillInput {
  vendorId?: string | null
  billNumber?: string | null
  /** ISO date (`YYYY-MM-DD`). */
  issueDate?: string | null
  /** ISO date (`YYYY-MM-DD`). */
  dueDate?: string | null
  currency: AccountingCurrency
  vendorName?: string | null
  vendorEmail?: string | null
  vendorPhone?: string | null
  vendorAddress?: string | null
  notes?: string | null
  taxPercent: number
  items: VendorBillItemInput[]
}

export type UpdateVendorBillInput = Partial<CreateVendorBillInput>

export interface BillListParams {
  page?: number
  pageSize?: number
  q?: string
  status?: ReceivableStatusFilter
}

export interface BillListResult {
  items: VendorBill[]
  total: number
  page: number
  pageSize: number
}

// ---------------------------------------------------------------------------
// Payments / receipts
// ---------------------------------------------------------------------------

export interface AccountingPayment {
  id: string
  tenantId: string
  paymentNumber: string
  direction: PaymentDirection
  financialAccountId: string
  financialAccountName: string | null
  contactId: string | null
  contactName: string | null
  partyName: string
  invoiceId: string | null
  invoiceNumber: string | null
  billId: string | null
  billNumber: string | null
  categoryAccountId: string | null
  categoryAccountName: string | null
  amount: number
  paymentDate: string
  reference: string | null
  notes: string | null
  createdBy: string | null
  createdAt: string
  updatedAt: string
}

export interface CreatePaymentInput {
  direction: PaymentDirection
  financialAccountId: string
  contactId?: string | null
  partyName?: string | null
  invoiceId?: string | null
  billId?: string | null
  categoryAccountId?: string | null
  amount: number
  /** ISO date (`YYYY-MM-DD`). */
  paymentDate?: string | null
  reference?: string | null
  notes?: string | null
}

export type UpdatePaymentInput = Partial<CreatePaymentInput>

export interface PaymentListParams {
  page?: number
  pageSize?: number
  direction?: PaymentDirection
  financialAccountId?: string
  contactId?: string
  invoiceId?: string
  billId?: string
  fromDate?: string
  toDate?: string
  q?: string
}

export interface PaymentListResult {
  items: AccountingPayment[]
  total: number
  page: number
  pageSize: number
}

// ---------------------------------------------------------------------------
// Drawer form options
// ---------------------------------------------------------------------------

export interface OpenInvoiceOption {
  id: string
  invoiceNumber: string
  issueDate: string
  dueDate: string | null
  currency: AccountingCurrency
  customerName: string
  total: number
  paidAmount: number
  balanceDue: number
}

export interface OpenBillOption {
  id: string
  billNumber: string
  issueDate: string
  dueDate: string | null
  currency: AccountingCurrency
  vendorName: string
  total: number
  paidAmount: number
  balanceDue: number
}

export interface BillCatalogVariantOption {
  id: string
  title: string
  price: number | null
  costPrice: number | null
  isDefault: boolean
}

export interface BillCatalogItemOption {
  id: string
  name: string
  itemType: 'product' | 'service'
  currency: AccountingCurrency
  variants: BillCatalogVariantOption[]
}

export interface AccountingFormOptions {
  nextBillNumber: string
  nextPaymentNumber: string
  financialAccounts: FinancialAccount[]
  contacts: AccountingContact[]
  ledgerAccounts: LedgerAccount[]
  openInvoices: OpenInvoiceOption[]
  openBills: OpenBillOption[]
  catalogItems: BillCatalogItemOption[]
}

// ---------------------------------------------------------------------------
// Ledger statement
// ---------------------------------------------------------------------------

export interface LedgerAccountBrief {
  id: string
  code: string
  name: string
  accountType: AccountType
  financialAccountId: string | null
  financialAccountName: string | null
}

export interface LedgerStatementLine {
  id: string
  entryId: string
  entryNumber: string
  entryDate: string
  sourceType: string
  memo: string | null
  description: string | null
  ledgerAccountId: string
  accountCode: string
  accountName: string
  accountType: AccountType
  contactId: string | null
  contactName: string | null
  debit: number
  credit: number
  amount: number
  runningBalance: number
  paymentDirection: PaymentDirection | null
  paymentNumber: string | null
  partyName: string | null
  reference: string | null
  financialAccountId: string | null
  channelName: string | null
  channelKind: FinancialAccountKind | null
  invoiceNumber: string | null
  billNumber: string | null
  documentNumber: string | null
}

export interface LedgerStatement {
  account: LedgerAccountBrief | null
  openingBalance: number
  closingBalance: number
  periodDebit: number
  periodCredit: number
  fromDate: string | null
  toDate: string | null
  items: LedgerStatementLine[]
  meta: PaginationMeta
}

export interface LedgerQueryParams {
  ledgerAccountId?: string
  financialAccountId?: string
  contactId?: string
  direction?: PaymentDirection
  fromDate?: string
  toDate?: string
  q?: string
  page?: number
  pageSize?: number
}

// ---------------------------------------------------------------------------
// Receivables / payables
// ---------------------------------------------------------------------------

export interface ReceivableItem {
  id: string
  invoiceNumber: string
  issueDate: string
  dueDate: string | null
  currency: AccountingCurrency
  customerName: string
  customerEmail: string | null
  total: number
  paidAmount: number
  balanceDue: number
  paymentStatus: PaymentStatus
  isOverdue: boolean
}

export interface ReceivablesSummary {
  totalDocuments: number
  totalInvoiced: number
  totalPaid: number
  totalOutstanding: number
}

export interface ReceivablesResult {
  items: ReceivableItem[]
  summary: ReceivablesSummary
  meta: PaginationMeta
}

export interface PayableItem {
  id: string
  billNumber: string
  issueDate: string
  dueDate: string | null
  currency: AccountingCurrency
  vendorName: string
  total: number
  paidAmount: number
  balanceDue: number
  paymentStatus: PaymentStatus
  isOverdue: boolean
}

export interface PayablesSummary {
  totalDocuments: number
  totalBilled: number
  totalPaid: number
  totalOutstanding: number
}

export interface PayablesResult {
  items: PayableItem[]
  summary: PayablesSummary
  meta: PaginationMeta
}

export interface ReceivableListParams {
  page?: number
  pageSize?: number
  q?: string
  status?: ReceivableStatusFilter
}

export type PayableListParams = ReceivableListParams

// ---------------------------------------------------------------------------
// Reports
// ---------------------------------------------------------------------------

export interface ProfitLossLine {
  id: string
  code: string
  name: string
  accountSubtype: string
  amount: number
}

export interface ProfitLossReport {
  fromDate: string | null
  toDate: string | null
  income: ProfitLossLine[]
  expenses: ProfitLossLine[]
  totalIncome: number
  totalExpense: number
  cogs: number
  grossProfit: number
  netProfit: number
}

export interface BalanceSheetLine {
  id: string
  code: string
  name: string
  accountSubtype: string
  balance: number
}

export interface BalanceSheetReport {
  asOf: string
  assets: BalanceSheetLine[]
  liabilities: BalanceSheetLine[]
  equity: BalanceSheetLine[]
  totalAssets: number
  totalLiabilities: number
  totalEquity: number
  retainedEarnings: number
  isBalanced: boolean
}

// ---------------------------------------------------------------------------
// Overview
// ---------------------------------------------------------------------------

export interface OverviewWindow {
  days: number
  startDate: string
  endDate: string
}

export interface OverviewMetrics {
  amountReceived: number
  amountPaid: number
  netCashFlow: number
  totalIncome: number
  totalExpense: number
  grossProfit: number
  profitLoss: number
  receivablesOutstanding: number
  payablesOutstanding: number
  moneyBalance: number
}

export interface DailyCashflowPoint {
  date: string
  received: number
  paid: number
  net: number
}

export interface ChannelSummary {
  id: string
  name: string
  kind: FinancialAccountKind
  provider: string | null
  currency: AccountingCurrency
  isActive: boolean
  received: number
  paid: number
  balance: number
}

export interface AccountingOverview {
  window: OverviewWindow
  metrics: OverviewMetrics
  dailySeries: DailyCashflowPoint[]
  channels: ChannelSummary[]
  recentPayments: AccountingPayment[]
}
