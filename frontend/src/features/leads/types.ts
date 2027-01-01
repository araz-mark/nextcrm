import type { Dayjs } from 'dayjs'

/**
 * Domain types for leads.
 *
 * Mirrors `backend/services/leads/src/api/schemas.py` and the `leads` /
 * `lead_tag_assignments` models. Money values are plain numbers here; `api.ts`
 * converts the backend's Decimal strings at the boundary.
 */

/** Mirrors `LeadPriority` in `backend/libs/contracts/models/lead.py`. */
export type LeadPriority = 'low' | 'medium' | 'high'

/** Mirrors the currency check constraint on `leads`. */
export type LeadCurrency = 'PKR' | 'USD' | 'GBP' | 'SAR' | 'AED'

// ---------------------------------------------------------------------------
// Read models
// ---------------------------------------------------------------------------

export interface LeadStageRef {
  id: string
  name: string
  slug: string
}

export interface LeadSourceRef {
  id: string
  name: string
}

export interface LeadAssigneeRef {
  id: string
  name: string | null
  email: string
}

export interface LeadTagRef {
  id: string
  name: string
  slug: string
}

/** A tenant lead with embedded stage, source, assignee and tags. */
export interface Lead {
  id: string
  tenantId: string
  name: string
  email: string | null
  phone: string | null
  company: string | null
  stageId: string | null
  stage: LeadStageRef | null
  sourceId: string | null
  source: LeadSourceRef | null
  assignedTo: string | null
  assignee: LeadAssigneeRef | null
  priority: LeadPriority
  activeStatus: LeadActiveStatus
  value: number | null
  currency: LeadCurrency
  notes: string | null
  tags: LeadTagRef[]
  catalogItems: LeadDetailCatalogItemRef[]
  createdAt: string
  updatedAt: string
}

/** An active tenant member who can be assigned leads. */
export interface LeadAssignee {
  id: string
  name: string | null
  email: string
  role: string
}

export interface LeadListParams {
  page?: number
  pageSize?: number
  q?: string
  stageId?: string
  sourceId?: string
  assigneeId?: string
  tagId?: string
  priority?: LeadPriority
  activeStatus?: LeadActiveStatus
}

export interface LeadListResult {
  items: Lead[]
  total: number
  page: number
  pageSize: number
}

// ---------------------------------------------------------------------------
// Write models (mirror CreateLeadRequest / UpdateLeadRequest)
// ---------------------------------------------------------------------------

export interface LeadCatalogSelectionInput {
  itemId: string
  variantId?: string | null
}

/** Payload for creating/updating a lead from the General tab. */
export interface CreateLeadInput {
  name: string
  email?: string | null
  phone?: string | null
  city?: string | null
  address?: string | null
  sourceId?: string | null
  stageId?: string | null
  priority: LeadPriority
  activeStatus: LeadActiveStatus
  followupAt?: string | null
  initialNotes?: string | null
  tagIds?: string[]
  ownerId?: string | null
  followerIds?: string[]
  catalogItems?: LeadCatalogSelectionInput[]
}

export type UpdateLeadInput = Partial<CreateLeadInput>

// ---------------------------------------------------------------------------
// Full lead detail (mirrors `0008_leads`: leads, lead_assignments,
// lead_tag_assignments, lead_catalog_items, lead_notes, lead_documents,
// lead_events, lead_attributions).
// ---------------------------------------------------------------------------

/** Mirrors the `leadstatus` enum. */
export type LeadActiveStatus = 'open' | 'closed'

/** Mirrors the `leaddocumenttype` enum. */
export type LeadDocumentType =
  'document' | 'invoice' | 'quotation' | 'contract' | 'receipt' | 'other'

/** Mirrors the `leadeventsource` enum. */
export type LeadEventSource = 'crm' | 'whatsapp' | 'api' | 'system' | 'import'

export interface LeadStageOption {
  id: string
  name: string
  slug: string
}

export interface LeadSourceOption {
  id: string
  name: string
}

export interface LeadTagOption {
  id: string
  name: string
  slug: string
}

export interface LeadAssigneeOption {
  id: string
  name: string
  email: string
  role: string
}

export interface LeadCatalogVariantOption {
  id: string
  title: string
}

export interface LeadCatalogItemOption {
  id: string
  name: string
  itemType: 'product' | 'service'
  variants: LeadCatalogVariantOption[]
}

/** Tenant-scoped dropdown data returned by `GET /leads/form-options`. */
export interface LeadFormOptions {
  stages: LeadStageOption[]
  sources: LeadSourceOption[]
  tags: LeadTagOption[]
  users: LeadAssigneeOption[]
  catalogItems: LeadCatalogItemOption[]
}

/** One product/service attached to a lead (embedded in LeadResponse). */
export interface LeadDetailCatalogItemRef {
  itemId: string
  itemName: string
  itemType: string
  variantId: string | null
  variantTitle: string | null
  label: string
}

/** A single lead as returned by `GET /leads/{id}` (mirrors LeadResponse). */
export interface LeadDetail {
  id: string
  tenantId: string
  name: string
  email: string | null
  phone: string | null
  city: string | null
  address: string | null
  sourceId: string | null
  source: LeadSourceRef | null
  stageId: string | null
  stage: LeadStageRef | null
  priority: LeadPriority
  followupAt: string | null
  initialNotes: string | null
  activeStatus: LeadActiveStatus
  wonAt: string | null
  closedAt: string | null
  createdBy: string | null
  createdAt: string
  updatedAt: string
  tags: LeadTagRef[]
  ownerId: string | null
  owner: LeadAssigneeRef | null
  followerIds: string[]
  followers: LeadAssigneeRef[]
  catalogItems: LeadDetailCatalogItemRef[]
  attribution: LeadAttribution | null
}

/** Paginated journey events returned by `GET /leads/{id}/events`. */
export interface LeadEventListResult {
  items: LeadEvent[]
  total: number
}

/** One `lead_notes` row. */
export interface LeadNote {
  id: string
  leadId: string
  body: string
  authorId: string | null
  authorName: string | null
  createdAt: string
  updatedAt: string
}

/** One `lead_documents` row. */
export interface LeadDocument {
  id: string
  leadId: string
  documentType: LeadDocumentType
  title: string | null
  fileName: string
  storagePath: string
  mimeType: string | null
  sizeBytes: number | null
  uploadedById: string | null
  uploadedByName: string | null
  /** Set when the document is an auto-saved invoice PDF (one doc per invoice). */
  invoiceId: string | null
  createdAt: string
  updatedAt: string
}

/** A "field changed from → to" entry stored in `lead_events.payload.changes`. */
export interface LeadEventChange {
  field: string
  from: string | null
  to: string | null
}

/** One `lead_events` row — the append-only lead journey. */
export interface LeadEvent {
  id: string
  leadId: string
  eventType: string
  eventSource: LeadEventSource
  actorId: string | null
  actorName: string | null
  description: string | null
  payload: {
    changes?: LeadEventChange[]
    [key: string]: unknown
  }
  externalId: string | null
  durationSeconds: number | null
  occurredAt: string
}

/** One `lead_attributions` row (UTMs, click ids and ad ids). */
export interface LeadAttribution {
  id: string
  leadId: string
  landingPageUrl: string | null
  referrerUrl: string | null
  utmSource: string | null
  utmMedium: string | null
  utmCampaign: string | null
  utmTerm: string | null
  utmContent: string | null
  utmId: string | null
  gclid: string | null
  gbraid: string | null
  wbraid: string | null
  fbclid: string | null
  msclkid: string | null
  ttclid: string | null
  liFatId: string | null
  campaignId: string | null
  adsetId: string | null
  adId: string | null
  extraParams: Record<string, unknown>
  capturedAt: string
}

/** Values that seed the create/edit form (one `leads` row plus its joins). */
export interface LeadFormSeed {
  id: string
  name: string
  email: string | null
  phone: string | null
  city: string | null
  address: string | null
  sourceId: string | null
  stageId: string | null
  priority: LeadPriority
  activeStatus: LeadActiveStatus
  followupAt: string | null
  initialNotes: string | null
  tagIds: string[]
  /** UI splits the lead's assignees into a primary owner plus followers. */
  ownerId: string | null
  followerIds: string[]
  /** Encoded catalog selections: `item:<id>` or `variant:<itemId>:<variantId>`. */
  catalogSelections: string[]
  wonAt: string | null
  closedAt: string | null
  createdAt: string
  updatedAt: string
}

/** Everything the drawer renders for one lead (mock-backed for now). */
export interface LeadMockBundle {
  seed: LeadFormSeed
  notes: LeadNote[]
  documents: LeadDocument[]
  events: LeadEvent[]
  attribution: LeadAttribution | null
}

/** Field values held by the General tab Form (kept in sync with LeadFormSeed). */
export interface LeadGeneralValues {
  name: string
  email?: string
  phone?: string
  city?: string
  address?: string
  sourceId?: string
  stageId?: string
  priority: LeadPriority
  activeStatus: LeadActiveStatus
  followupAt?: Dayjs | null
  tagIds?: string[]
  initialNotes?: string
  ownerId?: string
  followerIds?: string[]
  catalogSelections?: string[]
}
