import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createInvoice,
  deleteInvoice,
  getInvoice,
  getInvoiceFormOptions,
  listInvoices,
  updateInvoice,
} from '@/features/invoices/api'
import type {
  CreateInvoiceInput,
  InvoiceListParams,
  UpdateInvoiceInput,
} from '@/features/invoices/types'

export const invoiceKeys = {
  all: ['invoices'] as const,
  list: (params: InvoiceListParams) => [...invoiceKeys.all, 'list', params] as const,
  detail: (id: string) => [...invoiceKeys.all, 'detail', id] as const,
}

/** Kept separate from `invoiceKeys` so list/detail reads never refetch options. */
export const invoiceFormOptionKeys = {
  all: ['invoice-form-options'] as const,
  detail: () => [...invoiceFormOptionKeys.all, 'detail'] as const,
}

/** Accounting views (receivables, ledgers, reports) derive from posted invoices. */
const accountingQueryKey = ['accounting'] as const

/** Page-paginated invoice list; keeps the previous page visible while loading. */
export function useInvoices(params: InvoiceListParams) {
  return useQuery({
    queryKey: invoiceKeys.list(params),
    queryFn: () => listInvoices(params),
    placeholderData: keepPreviousData,
  })
}

/** Next invoice number plus priced catalog options for the invoice drawer. */
export function useInvoiceFormOptions() {
  return useQuery({
    queryKey: invoiceFormOptionKeys.detail(),
    queryFn: getInvoiceFormOptions,
  })
}

/** One invoice with its ordered line items (edit mode). */
export function useInvoice(id: string | null | undefined) {
  return useQuery({
    queryKey: invoiceKeys.detail(id ?? ''),
    queryFn: () => getInvoice(id as string),
    enabled: Boolean(id),
  })
}

export function useCreateInvoice() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CreateInvoiceInput) => createInvoice(input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: invoiceKeys.all })
      // The drawer's next number advances after a create.
      void queryClient.invalidateQueries({ queryKey: invoiceFormOptionKeys.all })
      void queryClient.invalidateQueries({ queryKey: accountingQueryKey })
    },
  })
}

export function useUpdateInvoice() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateInvoiceInput }) =>
      updateInvoice(id, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: invoiceKeys.all })
      void queryClient.invalidateQueries({ queryKey: accountingQueryKey })
    },
  })
}

export function useDeleteInvoice() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => deleteInvoice(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: invoiceKeys.all })
      void queryClient.invalidateQueries({ queryKey: invoiceFormOptionKeys.all })
      void queryClient.invalidateQueries({ queryKey: accountingQueryKey })
    },
  })
}
