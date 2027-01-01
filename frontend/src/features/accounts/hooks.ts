import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { QueryClient } from '@tanstack/react-query'
import {
  createBill,
  createContact,
  createFinancialAccount,
  createLedgerAccount,
  createPayment,
  deleteBill,
  deleteContact,
  deleteFinancialAccount,
  deletePayment,
  getAccountingFormOptions,
  getAccountingOverview,
  getBalanceSheet,
  getBill,
  getLedgerStatement,
  getProfitLoss,
  listBills,
  listContacts,
  listFinancialAccounts,
  listLedgerAccounts,
  listPayables,
  listPayments,
  listReceivables,
  updateBill,
  updateContact,
  updateFinancialAccount,
  updateLedgerAccount,
  updatePayment,
} from '@/features/accounts/api'
import type {
  AccountType,
  BillListParams,
  ContactType,
  CreateAccountingContactInput,
  CreateFinancialAccountInput,
  CreateLedgerAccountInput,
  CreatePaymentInput,
  CreateVendorBillInput,
  LedgerQueryParams,
  PaymentListParams,
  PayableListParams,
  ReceivableListParams,
  UpdateAccountingContactInput,
  UpdateFinancialAccountInput,
  UpdateLedgerAccountInput,
  UpdatePaymentInput,
  UpdateVendorBillInput,
} from '@/features/accounts/types'

export const accountingKeys = {
  all: ['accounting'] as const,
  overview: (days: number) => [...accountingKeys.all, 'overview', days] as const,
  formOptions: () => [...accountingKeys.all, 'form-options'] as const,
  ledgerAccounts: (params?: { accountType?: AccountType; includeInactive?: boolean }) =>
    [...accountingKeys.all, 'ledger-accounts', params ?? {}] as const,
  financialAccounts: (includeInactive: boolean) =>
    [...accountingKeys.all, 'financial-accounts', includeInactive] as const,
  contacts: (params?: { contactType?: ContactType; q?: string; includeInactive?: boolean }) =>
    [...accountingKeys.all, 'contacts', params ?? {}] as const,
  bills: (params: BillListParams) => [...accountingKeys.all, 'bills', params] as const,
  bill: (id: string) => [...accountingKeys.all, 'bill', id] as const,
  payments: (params: PaymentListParams) => [...accountingKeys.all, 'payments', params] as const,
  ledger: (params: LedgerQueryParams) => [...accountingKeys.all, 'ledger', params] as const,
  receivables: (params: ReceivableListParams) =>
    [...accountingKeys.all, 'receivables', params] as const,
  payables: (params: PayableListParams) => [...accountingKeys.all, 'payables', params] as const,
  profitLoss: (params: { fromDate?: string; toDate?: string }) =>
    [...accountingKeys.all, 'profit-loss', params] as const,
  balanceSheet: (asOf?: string) => [...accountingKeys.all, 'balance-sheet', asOf ?? ''] as const,
}

/** Every accounting read (overview, reports, form options) derives from the ledger. */
function invalidateAccounting(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: accountingKeys.all })
}

// ---------------------------------------------------------------------------
// Reads
// ---------------------------------------------------------------------------

/** Cached metric cards, daily cashflow, channel breakdown and recent payments. */
export function useAccountingOverview(days = 60) {
  return useQuery({
    queryKey: accountingKeys.overview(days),
    queryFn: () => getAccountingOverview(days),
  })
}

/** Accounts, contacts, open documents, catalog items and next numbers for drawers. */
export function useAccountingFormOptions(enabled = true) {
  return useQuery({
    queryKey: accountingKeys.formOptions(),
    queryFn: getAccountingFormOptions,
    enabled,
  })
}

export function useLedgerAccounts(params?: {
  accountType?: AccountType
  includeInactive?: boolean
}) {
  return useQuery({
    queryKey: accountingKeys.ledgerAccounts(params),
    queryFn: () => listLedgerAccounts(params),
  })
}

export function useFinancialAccounts(includeInactive = false) {
  return useQuery({
    queryKey: accountingKeys.financialAccounts(includeInactive),
    queryFn: () => listFinancialAccounts(includeInactive),
  })
}

export function useAccountingContacts(params?: {
  contactType?: ContactType
  q?: string
  includeInactive?: boolean
}) {
  return useQuery({
    queryKey: accountingKeys.contacts(params),
    queryFn: () => listContacts(params),
  })
}

export function useVendorBills(params: BillListParams) {
  return useQuery({
    queryKey: accountingKeys.bills(params),
    queryFn: () => listBills(params),
    placeholderData: keepPreviousData,
  })
}

export function useVendorBill(id: string | null | undefined) {
  return useQuery({
    queryKey: accountingKeys.bill(id ?? ''),
    queryFn: () => getBill(id as string),
    enabled: Boolean(id),
  })
}

export function usePayments(params: PaymentListParams) {
  return useQuery({
    queryKey: accountingKeys.payments(params),
    queryFn: () => listPayments(params),
    placeholderData: keepPreviousData,
  })
}

export function useLedgerStatement(params: LedgerQueryParams, enabled = true) {
  return useQuery({
    queryKey: accountingKeys.ledger(params),
    queryFn: () => getLedgerStatement(params),
    placeholderData: keepPreviousData,
    enabled,
  })
}

export function useReceivables(params: ReceivableListParams) {
  return useQuery({
    queryKey: accountingKeys.receivables(params),
    queryFn: () => listReceivables(params),
    placeholderData: keepPreviousData,
  })
}

export function usePayables(params: PayableListParams) {
  return useQuery({
    queryKey: accountingKeys.payables(params),
    queryFn: () => listPayables(params),
    placeholderData: keepPreviousData,
  })
}

export function useProfitLoss(params: { fromDate?: string; toDate?: string }) {
  return useQuery({
    queryKey: accountingKeys.profitLoss(params),
    queryFn: () => getProfitLoss(params),
    placeholderData: keepPreviousData,
  })
}

export function useBalanceSheet(asOf?: string) {
  return useQuery({
    queryKey: accountingKeys.balanceSheet(asOf),
    queryFn: () => getBalanceSheet(asOf),
    placeholderData: keepPreviousData,
  })
}

// ---------------------------------------------------------------------------
// Chart of accounts mutations
// ---------------------------------------------------------------------------

export function useCreateLedgerAccount() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateLedgerAccountInput) => createLedgerAccount(input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useUpdateLedgerAccount() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateLedgerAccountInput }) =>
      updateLedgerAccount(id, input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

// ---------------------------------------------------------------------------
// Money account mutations
// ---------------------------------------------------------------------------

export function useCreateFinancialAccount() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateFinancialAccountInput) => createFinancialAccount(input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useUpdateFinancialAccount() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateFinancialAccountInput }) =>
      updateFinancialAccount(id, input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useDeleteFinancialAccount() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => deleteFinancialAccount(id),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

// ---------------------------------------------------------------------------
// Contact mutations
// ---------------------------------------------------------------------------

export function useCreateContact() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateAccountingContactInput) => createContact(input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useUpdateContact() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateAccountingContactInput }) =>
      updateContact(id, input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useDeleteContact() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => deleteContact(id),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

// ---------------------------------------------------------------------------
// Vendor bill mutations
// ---------------------------------------------------------------------------

export function useCreateBill() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreateVendorBillInput) => createBill(input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useUpdateBill() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateVendorBillInput }) =>
      updateBill(id, input),
    onSuccess: (_data, variables) => {
      invalidateAccounting(queryClient)
      void queryClient.invalidateQueries({ queryKey: accountingKeys.bill(variables.id) })
    },
  })
}

export function useDeleteBill() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => deleteBill(id),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

// ---------------------------------------------------------------------------
// Payment mutations
// ---------------------------------------------------------------------------

export function useCreatePayment() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: CreatePaymentInput) => createPayment(input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useUpdatePayment() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdatePaymentInput }) =>
      updatePayment(id, input),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}

export function useDeletePayment() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => deletePayment(id),
    onSuccess: () => invalidateAccounting(queryClient),
  })
}
