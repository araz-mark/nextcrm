import type {
  CreateLeadInput,
  Lead,
  LeadAssignee,
  LeadAssigneeOption,
  LeadAssigneeRef,
  LeadAttribution,
  LeadCatalogItemOption,
  LeadDetail,
  LeadDetailCatalogItemRef,
  LeadDocument,
  LeadDocumentType,
  LeadEvent,
  LeadEventListResult,
  LeadEventSource,
  LeadFormOptions,
  LeadListParams,
  LeadListResult,
  LeadPriority,
  LeadSourceOption,
  LeadSourceRef,
  LeadStageOption,
  LeadStageRef,
  LeadTagOption,
  LeadTagRef,
  UpdateLeadInput,
} from '@/features/leads/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/leads` (mounted at `/api/v1/leads`).
 *
 * Reads, creates and updates are open to every authenticated tenant member;
 * deleting is admin-only. Responses embed stage/source/owner/tags/catalog items
 * and the attribution snapshot so the drawer and table need no extra lookups.
 */

// ---------------------------------------------------------------------------
// Wire shapes (backend payloads after the camelCase transform)
// ---------------------------------------------------------------------------

interface WireStageRef {
  id: string
  name: string
  slug: string
}

interface WireSourceRef {
  id: string
  name: string
  slug?: string | null
}

interface WireAssigneeRef {
  id: string
  name?: string | null
  email: string
}

interface WireTagRef {
  id: string
  name: string
  slug: string
}

interface WireCatalogItemRef {
  itemId: string
  itemName: string
  itemType: string
  variantId?: string | null
  variantTitle?: string | null
  label: string
}

interface WireAttribution {
  id: string
  leadId: string
  landingPageUrl?: string | null
  referrerUrl?: string | null
  utmSource?: string | null
  utmMedium?: string | null
  utmCampaign?: string | null
  utmTerm?: string | null
  utmContent?: string | null
  utmId?: string | null
  gclid?: string | null
  gbraid?: string | null
  wbraid?: string | null
  fbclid?: string | null
  msclkid?: string | null
  ttclid?: string | null
  liFatId?: string | null
  campaignId?: string | null
  adsetId?: string | null
  adId?: string | null
  extraParams?: Record<string, unknown> | null
  capturedAt?: string | null
}

interface WireLead {
  id: string
  tenantId?: string | null
  name: string
  email?: string | null
  phone?: string | null
  city?: string | null
  address?: string | null
  sourceId?: string | null
  source?: WireSourceRef | null
  stageId?: string | null
  stage?: WireStageRef | null
  priority?: string
  followupAt?: string | null
  initialNotes?: string | null
  activeStatus?: string
  wonAt?: string | null
  closedAt?: string | null
  createdBy?: string | null
  createdAt?: string | null
  updatedAt?: string | null
  tags?: WireTagRef[]
  ownerId?: string | null
  owner?: WireAssigneeRef | null
  followerIds?: string[]
  followers?: WireAssigneeRef[]
  catalogItems?: WireCatalogItemRef[]
  attribution?: WireAttribution | null
}

interface WireLeadPage {
  items?: WireLead[]
  meta?: {
    page?: unknown
    pageSize?: unknown
    totalItems?: unknown
  }
}

interface WireAssignee {
  id: string
  name?: string | null
  email: string
  role: string
}

interface WireAssigneeList {
  items?: WireAssignee[]
}

interface WireCatalogVariantOption {
  id: string
  title: string
}

interface WireCatalogItemOption {
  id: string
  name: string
  itemType: string
  variants?: WireCatalogVariantOption[]
}

interface WireFormOptions {
  stages?: WireStageRef[]
  sources?: WireSourceRef[]
  tags?: WireTagRef[]
  users?: WireAssignee[]
  catalogItems?: WireCatalogItemOption[]
}

interface WireLeadEvent {
  id: string
  leadId: string
  eventType: string
  eventSource: string
  actorId?: string | null
  actorName?: string | null
  description?: string | null
  payload?: Record<string, unknown> | null
  externalId?: string | null
  durationSeconds?: number | null
  occurredAt: string
}

interface WireLeadEventPage {
  items?: WireLeadEvent[]
  meta?: {
    page?: unknown
    pageSize?: unknown
    totalItems?: unknown
  }
}

interface WireLeadDocument {
  id: string
  leadId: string
  documentType: string
  title?: string | null
  fileName: string
  storagePath: string
  mimeType?: string | null
  sizeBytes?: number | null
  uploadedBy?: string | null
  uploadedByName?: string | null
  invoiceId?: string | null
  createdAt: string
  updatedAt?: string | null
}

interface WireLeadDocumentList {
  items?: WireLeadDocument[]
}

interface WireLeadDocumentLink {
  url: string
  expiresIn: number
  fileName: string
  mimeType?: string | null
}

// ---------------------------------------------------------------------------
// Normalizers
// ---------------------------------------------------------------------------

function toNumber(value: unknown): number | null {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null
  }
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function toInt(value: unknown, fallback: number): number {
  return toNumber(value) ?? fallback
}

function toOptionalText(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null
}

function asPriority(value: unknown): LeadPriority {
  return value === 'low' || value === 'high' ? value : 'medium'
}

function toStageRef(wire: WireStageRef): LeadStageRef {
  return { id: wire.id, name: wire.name, slug: wire.slug }
}

function toSourceRef(wire: WireSourceRef): LeadSourceRef {
  return { id: wire.id, name: wire.name }
}

function toAssigneeRef(wire: WireAssigneeRef): LeadAssigneeRef {
  return { id: wire.id, name: toOptionalText(wire.name), email: wire.email }
}

function toTagRef(wire: WireTagRef): LeadTagRef {
  return { id: wire.id, name: wire.name, slug: wire.slug }
}

function toCatalogItemRef(wire: WireCatalogItemRef): LeadDetailCatalogItemRef {
  return {
    itemId: wire.itemId,
    itemName: wire.itemName,
    itemType: wire.itemType,
    variantId: wire.variantId ?? null,
    variantTitle: wire.variantTitle ?? null,
    label: wire.label,
  }
}

function toAttribution(wire: WireAttribution): LeadAttribution {
  return {
    id: wire.id,
    leadId: wire.leadId,
    landingPageUrl: wire.landingPageUrl ?? null,
    referrerUrl: wire.referrerUrl ?? null,
    utmSource: wire.utmSource ?? null,
    utmMedium: wire.utmMedium ?? null,
    utmCampaign: wire.utmCampaign ?? null,
    utmTerm: wire.utmTerm ?? null,
    utmContent: wire.utmContent ?? null,
    utmId: wire.utmId ?? null,
    gclid: wire.gclid ?? null,
    gbraid: wire.gbraid ?? null,
    wbraid: wire.wbraid ?? null,
    fbclid: wire.fbclid ?? null,
    msclkid: wire.msclkid ?? null,
    ttclid: wire.ttclid ?? null,
    liFatId: wire.liFatId ?? null,
    campaignId: wire.campaignId ?? null,
    adsetId: wire.adsetId ?? null,
    adId: wire.adId ?? null,
    extraParams: wire.extraParams ?? {},
    capturedAt: wire.capturedAt ?? '',
  }
}

/** Maps the backend LeadResponse onto the detail model used by the drawer. */
function toLeadDetail(wire: WireLead): LeadDetail {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    name: wire.name,
    email: toOptionalText(wire.email),
    phone: toOptionalText(wire.phone),
    city: toOptionalText(wire.city),
    address: toOptionalText(wire.address),
    sourceId: wire.sourceId ?? null,
    source: wire.source ? toSourceRef(wire.source) : null,
    stageId: wire.stageId ?? null,
    stage: wire.stage ? toStageRef(wire.stage) : null,
    priority: asPriority(wire.priority),
    followupAt: wire.followupAt ?? null,
    initialNotes: toOptionalText(wire.initialNotes),
    activeStatus: wire.activeStatus === 'closed' ? 'closed' : 'open',
    wonAt: wire.wonAt ?? null,
    closedAt: wire.closedAt ?? null,
    createdBy: wire.createdBy ?? null,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
    tags: (wire.tags ?? []).map(toTagRef),
    ownerId: wire.ownerId ?? null,
    owner: wire.owner ? toAssigneeRef(wire.owner) : null,
    followerIds: wire.followerIds ?? [],
    followers: (wire.followers ?? []).map(toAssigneeRef),
    catalogItems: (wire.catalogItems ?? []).map(toCatalogItemRef),
    attribution: wire.attribution ? toAttribution(wire.attribution) : null,
  }
}

/** Maps LeadResponse onto the row model rendered by the leads table. */
function toLead(wire: WireLead): Lead {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    name: wire.name,
    email: toOptionalText(wire.email),
    phone: toOptionalText(wire.phone),
    company: null,
    stageId: wire.stageId ?? null,
    stage: wire.stage ? toStageRef(wire.stage) : null,
    sourceId: wire.sourceId ?? null,
    source: wire.source ? toSourceRef(wire.source) : null,
    assignedTo: wire.ownerId ?? null,
    assignee: wire.owner ? toAssigneeRef(wire.owner) : null,
    priority: asPriority(wire.priority),
    activeStatus: wire.activeStatus === 'closed' ? 'closed' : 'open',
    value: null,
    currency: 'PKR',
    notes: toOptionalText(wire.initialNotes),
    tags: (wire.tags ?? []).map(toTagRef),
    catalogItems: (wire.catalogItems ?? []).map(toCatalogItemRef),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toLeadEvent(wire: WireLeadEvent): LeadEvent {
  return {
    id: wire.id,
    leadId: wire.leadId,
    eventType: wire.eventType,
    eventSource: wire.eventSource as LeadEventSource,
    actorId: wire.actorId ?? null,
    actorName: wire.actorName ?? null,
    description: wire.description ?? null,
    payload: (wire.payload ?? {}) as LeadEvent['payload'],
    externalId: wire.externalId ?? null,
    durationSeconds: wire.durationSeconds ?? null,
    occurredAt: wire.occurredAt,
  }
}

// ---------------------------------------------------------------------------
// Leads
// ---------------------------------------------------------------------------

export async function listLeads(params: LeadListParams): Promise<LeadListResult> {
  const page = await http.get<WireLeadPage>(endpoints.leads.list, {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 20,
      q: params.q,
      stageId: params.stageId,
      sourceId: params.sourceId,
      assigneeId: params.assigneeId,
      tagId: params.tagId,
      priority: params.priority,
      activeStatus: params.activeStatus,
    },
  })
  return {
    items: (page.items ?? []).map(toLead),
    total: toInt(page.meta?.totalItems, 0),
    page: toInt(page.meta?.page, params.page ?? 1),
    pageSize: toInt(page.meta?.pageSize, params.pageSize ?? 20),
  }
}

/** Tenant stages, sources, tags, active users and catalog items/variants. */
export async function getLeadFormOptions(): Promise<LeadFormOptions> {
  const response = await http.get<WireFormOptions>(endpoints.leads.formOptions)
  const stages: LeadStageOption[] = (response.stages ?? []).map((stage) => ({
    id: stage.id,
    name: stage.name,
    slug: stage.slug,
  }))
  const sources: LeadSourceOption[] = (response.sources ?? []).map((source) => ({
    id: source.id,
    name: source.name,
  }))
  const tags: LeadTagOption[] = (response.tags ?? []).map((tag) => ({
    id: tag.id,
    name: tag.name,
    slug: tag.slug,
  }))
  const users: LeadAssigneeOption[] = (response.users ?? []).map((user) => ({
    id: user.id,
    name: user.name ?? '',
    email: user.email,
    role: user.role,
  }))
  const catalogItems: LeadCatalogItemOption[] = (response.catalogItems ?? []).map((item) => ({
    id: item.id,
    name: item.name,
    itemType: item.itemType === 'product' ? 'product' : 'service',
    variants: (item.variants ?? []).map((variant) => ({
      id: variant.id,
      title: variant.title,
    })),
  }))
  return { stages, sources, tags, users, catalogItems }
}

export async function getLeadDetail(id: string): Promise<LeadDetail> {
  const lead = await http.get<WireLead>(endpoints.leads.detail(id))
  return toLeadDetail(lead)
}

export async function createLead(input: CreateLeadInput): Promise<LeadDetail> {
  const created = await http.post<WireLead>(endpoints.leads.create, input)
  return toLeadDetail(created)
}

/** Patches a lead; explicit nulls clear nullable fields, lists replace links. */
export async function updateLead(id: string, input: UpdateLeadInput): Promise<LeadDetail> {
  const updated = await http.patch<WireLead>(endpoints.leads.update(id), input)
  return toLeadDetail(updated)
}

export async function deleteLead(id: string): Promise<void> {
  await http.delete<{ message: string; leadId: string }>(endpoints.leads.remove(id))
}

/** Newest-first journey events for one lead. */
export async function listLeadEvents(
  id: string,
  params: { page?: number; pageSize?: number } = {},
): Promise<LeadEventListResult> {
  const page = await http.get<WireLeadEventPage>(endpoints.leads.events(id), {
    params: {
      page: params.page ?? 1,
      pageSize: params.pageSize ?? 100,
    },
  })
  return {
    items: (page.items ?? []).map(toLeadEvent),
    total: toInt(page.meta?.totalItems, 0),
  }
}

// ---------------------------------------------------------------------------
// Documents
// ---------------------------------------------------------------------------

const LEAD_DOCUMENT_TYPES: LeadDocumentType[] = [
  'document',
  'invoice',
  'quotation',
  'contract',
  'receipt',
  'other',
]

function asLeadDocumentType(value: unknown): LeadDocumentType {
  return LEAD_DOCUMENT_TYPES.includes(value as LeadDocumentType)
    ? (value as LeadDocumentType)
    : 'document'
}

function toLeadDocument(wire: WireLeadDocument): LeadDocument {
  return {
    id: wire.id,
    leadId: wire.leadId,
    documentType: asLeadDocumentType(wire.documentType),
    title: toOptionalText(wire.title),
    fileName: wire.fileName,
    storagePath: wire.storagePath,
    mimeType: toOptionalText(wire.mimeType),
    sizeBytes: toNumber(wire.sizeBytes),
    uploadedById: wire.uploadedBy ?? null,
    uploadedByName: toOptionalText(wire.uploadedByName),
    invoiceId: wire.invoiceId ?? null,
    createdAt: wire.createdAt,
    updatedAt: wire.updatedAt ?? wire.createdAt,
  }
}

/** Newest-first documents attached to one lead. */
export async function listLeadDocuments(leadId: string): Promise<LeadDocument[]> {
  const response = await http.get<WireLeadDocumentList>(endpoints.leads.documents(leadId))
  return (response.items ?? []).map(toLeadDocument)
}

export interface UploadLeadDocumentInput {
  leadId: string
  file: File
  documentType?: LeadDocumentType
  title?: string
  /** Pass the invoice id so regenerated invoice PDFs replace the prior copy. */
  invoiceId?: string | null
}

/** Uploads a file to the private bucket; returns its stored metadata. */
export async function uploadLeadDocument(input: UploadLeadDocumentInput): Promise<LeadDocument> {
  const formData = new FormData()
  formData.append('file', input.file, input.file.name)
  formData.append('document_type', input.documentType ?? 'document')
  if (input.title) {
    formData.append('title', input.title)
  }
  if (input.invoiceId) {
    formData.append('invoice_id', input.invoiceId)
  }
  const created = await http.upload<WireLeadDocument>(
    endpoints.leads.documents(input.leadId),
    formData,
  )
  return toLeadDocument(created)
}

export async function deleteLeadDocument(leadId: string, documentId: string): Promise<void> {
  await http.delete<{ message: string; documentId: string }>(
    endpoints.leads.document(leadId, documentId),
  )
}

export interface LeadDocumentLink {
  url: string
  expiresIn: number
  fileName: string
}

/** Short-lived signed URL for sharing or opening a stored document. */
export async function getLeadDocumentLink(
  leadId: string,
  documentId: string,
): Promise<LeadDocumentLink> {
  const link = await http.get<WireLeadDocumentLink>(
    endpoints.leads.documentLink(leadId, documentId),
  )
  return { url: link.url, expiresIn: toInt(link.expiresIn, 3600), fileName: link.fileName }
}

// ---------------------------------------------------------------------------
// Assignees
// ---------------------------------------------------------------------------

export async function listLeadAssignees(): Promise<LeadAssignee[]> {
  const response = await http.get<WireAssigneeList>(endpoints.leads.assignees)
  return (response.items ?? []).map((wire) => ({
    id: wire.id,
    name: toOptionalText(wire.name),
    email: wire.email,
    role: wire.role,
  }))
}
