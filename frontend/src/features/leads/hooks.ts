import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createLead,
  deleteLead,
  deleteLeadDocument,
  getLeadDetail,
  getLeadDocumentLink,
  getLeadFormOptions,
  listLeadAssignees,
  listLeadDocuments,
  listLeadEvents,
  listLeads,
  updateLead,
  uploadLeadDocument,
} from '@/features/leads/api'
import type { UploadLeadDocumentInput } from '@/features/leads/api'
import type { CreateLeadInput, LeadListParams, UpdateLeadInput } from '@/features/leads/types'
import { inboxKeys } from '@/features/inbox/hooks'
import { analyticsKeys } from '@/features/analytics/hooks'
import { dashboardKeys } from '@/features/dashboard/hooks'

export const leadKeys = {
  all: ['leads'] as const,
  list: (params: LeadListParams) => [...leadKeys.all, 'list', params] as const,
  detail: (id: string) => [...leadKeys.all, 'detail', id] as const,
  events: (id: string) => [...leadKeys.all, 'events', id] as const,
  documents: (id: string) => [...leadKeys.all, 'documents', id] as const,
}

/** Kept separate from `leadKeys` so lead mutations never refetch assignees. */
export const leadAssigneeKeys = {
  all: ['lead-assignees'] as const,
  list: () => [...leadAssigneeKeys.all, 'list'] as const,
}

/** Tenant dropdown data for the Lead Detail form (stages, sources, tags, users, catalog). */
export const leadFormOptionKeys = {
  all: ['lead-form-options'] as const,
  detail: () => [...leadFormOptionKeys.all, 'detail'] as const,
}

/** Page-paginated lead list; keeps the previous page visible while loading. */
export function useLeads(params: LeadListParams) {
  return useQuery({
    queryKey: leadKeys.list(params),
    queryFn: () => listLeads(params),
    placeholderData: keepPreviousData,
  })
}

/** Tenant-scoped dropdown options for the lead create/edit form. */
export function useLeadFormOptions() {
  return useQuery({
    queryKey: leadFormOptionKeys.detail(),
    queryFn: getLeadFormOptions,
  })
}

/** One lead with embedded refs, links and attribution (edit mode). */
export function useLeadDetail(id: string | null | undefined) {
  return useQuery({
    queryKey: leadKeys.detail(id ?? ''),
    queryFn: () => getLeadDetail(id as string),
    enabled: Boolean(id),
  })
}

/** Newest-first journey events for one lead (History tab). */
export function useLeadEvents(id: string | null | undefined) {
  return useQuery({
    queryKey: leadKeys.events(id ?? ''),
    queryFn: () => listLeadEvents(id as string),
    enabled: Boolean(id),
  })
}

/** Active tenant members available as lead assignees. */
export function useLeadAssignees() {
  return useQuery({
    queryKey: leadAssigneeKeys.list(),
    queryFn: listLeadAssignees,
  })
}

export function useCreateLead() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CreateLeadInput) => createLead(input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: leadKeys.all })
      // KPI cards, trend and funnel all read the leads table.
      void queryClient.invalidateQueries({ queryKey: dashboardKeys.all })
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.all })
    },
  })
}

export function useUpdateLead() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateLeadInput }) => updateLead(id, input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: leadKeys.all })
      // Inbox rows embed the lead name/phone, so keep them in sync with edits.
      void queryClient.invalidateQueries({ queryKey: inboxKeys.all })
      void queryClient.invalidateQueries({ queryKey: dashboardKeys.all })
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.all })
    },
  })
}

export function useDeleteLead() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => deleteLead(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: leadKeys.all })
      void queryClient.invalidateQueries({ queryKey: dashboardKeys.all })
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.all })
    },
  })
}

// ---------------------------------------------------------------------------
// Documents (uploaded files + auto-saved invoice PDFs)
// ---------------------------------------------------------------------------

/** Newest-first documents attached to one lead (Documents tab). */
export function useLeadDocuments(id: string | null | undefined) {
  return useQuery({
    queryKey: leadKeys.documents(id ?? ''),
    queryFn: () => listLeadDocuments(id as string),
    enabled: Boolean(id),
  })
}

function invalidateLeadDocuments(queryClient: ReturnType<typeof useQueryClient>, leadId: string) {
  // Documents also append journey events shown in the History tab.
  void queryClient.invalidateQueries({ queryKey: leadKeys.documents(leadId) })
  void queryClient.invalidateQueries({ queryKey: leadKeys.events(leadId) })
}

export function useUploadLeadDocument() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: UploadLeadDocumentInput) => uploadLeadDocument(input),
    onSuccess: (_document, variables) => invalidateLeadDocuments(queryClient, variables.leadId),
  })
}

export function useDeleteLeadDocument() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ leadId, documentId }: { leadId: string; documentId: string }) =>
      deleteLeadDocument(leadId, documentId),
    onSuccess: (_result, variables) => invalidateLeadDocuments(queryClient, variables.leadId),
  })
}

/** Fetches a short-lived signed URL right before sharing or opening a document. */
export function useLeadDocumentLink() {
  return useMutation({
    mutationFn: ({ leadId, documentId }: { leadId: string; documentId: string }) =>
      getLeadDocumentLink(leadId, documentId),
  })
}
