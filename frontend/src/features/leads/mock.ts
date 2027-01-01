import type {
  Lead,
  LeadAssigneeOption,
  LeadAttribution,
  LeadCatalogItemOption,
  LeadDocument,
  LeadEvent,
  LeadEventChange,
  LeadEventSource,
  LeadFormSeed,
  LeadMockBundle,
  LeadNote,
  LeadSourceOption,
  LeadStageOption,
  LeadTagOption,
} from '@/features/leads/types'
import { catalogOptionValue, sortEventsNewestFirst } from '@/features/leads/helpers'

/**
 * Mock fixtures for the lead create/edit drawer.
 *
 * The form renders against the `0008_leads` shape (leads, assignments, tags,
 * catalog items, notes, documents, events and attributions) but makes no API
 * calls. Saving writes to the module-level store below so reopening a lead
 * during the same session reflects the mock edits.
 */

const MIN_LATENCY_MS = 300
const MAX_LATENCY_MS = 600

function delay(): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, MIN_LATENCY_MS + Math.random() * (MAX_LATENCY_MS - MIN_LATENCY_MS))
  })
}

function nowIso(): string {
  return new Date().toISOString()
}

function minutesAgo(minutes: number): string {
  return new Date(Date.now() - minutes * 60 * 1000).toISOString()
}

function hoursAgo(hours: number): string {
  return new Date(Date.now() - hours * 60 * 60 * 1000).toISOString()
}

function daysAgo(days: number): string {
  return hoursAgo(days * 24)
}

function hoursFromNow(hours: number): string {
  return new Date(Date.now() + hours * 60 * 60 * 1000).toISOString()
}

let idCounter = 0

function nextMockId(prefix: string): string {
  idCounter += 1
  return `${prefix}_${Date.now().toString(36)}_${idCounter}`
}

// ---------------------------------------------------------------------------
// Tenant reference data (mock)
// ---------------------------------------------------------------------------

export const MOCK_STAGES: LeadStageOption[] = [
  { id: 'stage_new', name: 'New', slug: 'new' },
  { id: 'stage_contacted', name: 'Contacted', slug: 'contacted' },
  { id: 'stage_qualified', name: 'Qualified', slug: 'qualified' },
  { id: 'stage_proposal', name: 'Proposal Sent', slug: 'proposal' },
  { id: 'stage_negotiation', name: 'Negotiation', slug: 'negotiation' },
  { id: 'stage_won', name: 'Won', slug: 'won' },
  { id: 'stage_lost', name: 'Lost', slug: 'lost' },
]

export const MOCK_SOURCES: LeadSourceOption[] = [
  { id: 'source_facebook', name: 'Facebook Ads' },
  { id: 'source_google', name: 'Google Ads' },
  { id: 'source_website', name: 'Website Form' },
  { id: 'source_whatsapp', name: 'WhatsApp' },
  { id: 'source_instagram', name: 'Instagram' },
  { id: 'source_chatgpt', name: 'ChatGPT' },
  { id: 'source_referral', name: 'Referral' },
  { id: 'source_walkin', name: 'Walk-in' },
]

export const MOCK_TAGS: LeadTagOption[] = [
  { id: 'tag_hot', name: 'Hot Lead', slug: 'hot-lead' },
  { id: 'tag_tax_return', name: 'Tax Return', slug: 'tax-return' },
  { id: 'tag_self_assessment', name: 'Self Assessment', slug: 'self-assessment' },
  { id: 'tag_vat', name: 'VAT', slug: 'vat' },
  { id: 'tag_payroll', name: 'Payroll', slug: 'payroll' },
  { id: 'tag_company_accounts', name: 'Company Accounts', slug: 'company-accounts' },
  { id: 'tag_urgent', name: 'Urgent', slug: 'urgent' },
  { id: 'tag_referral', name: 'Referral', slug: 'referral' },
]

export const MOCK_ASSIGNEES: LeadAssigneeOption[] = [
  { id: 'user_1', name: 'Sana Malik', email: 'sana.malik@sialaccountants.com', role: 'admin' },
  {
    id: 'user_2',
    name: 'Ahmed Farooq',
    email: 'ahmed.farooq@sialaccountants.com',
    role: 'manager',
  },
  { id: 'user_3', name: 'Ayesha Khan', email: 'ayesha.khan@sialaccountants.com', role: 'user' },
  { id: 'user_4', name: 'Bilal Ahmed', email: 'bilal.ahmed@sialaccountants.com', role: 'user' },
  { id: 'user_6', name: 'Fatima Noor', email: 'fatima.noor@sialaccountants.com', role: 'user' },
  { id: 'user_7', name: 'Usman Ali', email: 'usman.ali@sialaccountants.com', role: 'user' },
  { id: 'user_8', name: 'Zainab Iqbal', email: 'zainab.iqbal@sialaccountants.com', role: 'admin' },
  { id: 'user_9', name: 'Hamza Tariq', email: 'hamza.tariq@sialaccountants.com', role: 'manager' },
]

export const MOCK_CATALOG_ITEMS: LeadCatalogItemOption[] = [
  {
    id: 'svc_self_assessment',
    name: 'Self Assessment Tax Return',
    itemType: 'service',
    variants: [
      { id: 'sa_standard', title: 'Standard' },
      { id: 'sa_property', title: 'With property income' },
      { id: 'sa_foreign', title: 'With foreign income' },
    ],
  },
  {
    id: 'svc_company_accounts',
    name: 'Company Accounts & Corporation Tax',
    itemType: 'service',
    variants: [
      { id: 'ca_micro', title: 'Micro-entity' },
      { id: 'ca_small', title: 'Small company' },
      { id: 'ca_medium', title: 'Medium company' },
    ],
  },
  {
    id: 'svc_vat',
    name: 'VAT Returns',
    itemType: 'service',
    variants: [
      { id: 'vat_quarterly', title: 'Quarterly' },
      { id: 'vat_monthly', title: 'Monthly' },
    ],
  },
  {
    id: 'svc_payroll',
    name: 'Payroll Bureau',
    itemType: 'service',
    variants: [
      { id: 'pay_5', title: 'Up to 5 employees' },
      { id: 'pay_20', title: '6–20 employees' },
      { id: 'pay_21', title: '21+ employees' },
    ],
  },
  { id: 'svc_bookkeeping', name: 'Bookkeeping', itemType: 'service', variants: [] },
  { id: 'svc_cis', name: 'CIS Returns', itemType: 'service', variants: [] },
  {
    id: 'prod_tax_guide',
    name: 'Self Assessment Guide 2026',
    itemType: 'product',
    variants: [{ id: 'guide_pdf', title: 'Digital (PDF)' }],
  },
  {
    id: 'prod_company_formation',
    name: 'Company Formation Bundle',
    itemType: 'product',
    variants: [
      { id: 'formation_standard', title: 'Standard' },
      { id: 'formation_premium', title: 'Premium' },
    ],
  },
]

export const MOCK_STAGE_SELECT_OPTIONS = MOCK_STAGES.map((stage) => ({
  value: stage.id,
  label: stage.name,
}))

export const MOCK_SOURCE_SELECT_OPTIONS = MOCK_SOURCES.map((source) => ({
  value: source.id,
  label: source.name,
}))

export const MOCK_TAG_SELECT_OPTIONS = MOCK_TAGS.map((tag) => ({
  value: tag.id,
  label: tag.name,
}))

export const MOCK_ASSIGNEE_SELECT_OPTIONS = MOCK_ASSIGNEES.map((assignee) => ({
  value: assignee.id,
  label: assignee.name,
}))

function catalogOptionsFor(itemType: LeadCatalogItemOption['itemType']) {
  const options: { value: string; label: string }[] = []
  for (const item of MOCK_CATALOG_ITEMS) {
    if (item.itemType !== itemType) {
      continue
    }
    options.push({ value: catalogOptionValue(item.id), label: item.name })
    for (const variant of item.variants) {
      options.push({
        value: catalogOptionValue(item.id, variant.id),
        label: `${item.name} — ${variant.title}`,
      })
    }
  }
  return options
}

export const MOCK_CATALOG_SELECT_OPTIONS = [
  { label: 'Services', options: catalogOptionsFor('service') },
  { label: 'Products', options: catalogOptionsFor('product') },
]

export function catalogSelectionLabel(value: string): string {
  const parts = value.split(':')
  const kind = parts[0]
  const itemId = parts[1]
  const variantId = parts[2]
  const item = MOCK_CATALOG_ITEMS.find((entry) => entry.id === itemId)
  if (!item) {
    return value
  }
  if (kind === 'variant' && variantId) {
    const variant = item.variants.find((entry) => entry.id === variantId)
    return variant ? `${item.name} — ${variant.title}` : item.name
  }
  return item.name
}

export function mockStageById(id: string | null | undefined): LeadStageOption | undefined {
  return MOCK_STAGES.find((stage) => stage.id === id)
}

export function mockSourceById(id: string | null | undefined): LeadSourceOption | undefined {
  return MOCK_SOURCES.find((source) => source.id === id)
}

export function mockTagById(id: string | null | undefined): LeadTagOption | undefined {
  return MOCK_TAGS.find((tag) => tag.id === id)
}

export function mockAssigneeById(id: string | null | undefined): LeadAssigneeOption | undefined {
  return MOCK_ASSIGNEES.find((assignee) => assignee.id === id)
}

// ---------------------------------------------------------------------------
// Seed helpers
// ---------------------------------------------------------------------------

export function createEmptySeed(): LeadFormSeed {
  return {
    id: '',
    name: '',
    email: null,
    phone: null,
    city: null,
    address: null,
    sourceId: null,
    stageId: MOCK_STAGES[0]?.id ?? null,
    priority: 'medium',
    activeStatus: 'open',
    followupAt: null,
    initialNotes: null,
    tagIds: [],
    ownerId: null,
    followerIds: [],
    catalogSelections: [],
    wonAt: null,
    closedAt: null,
    createdAt: '',
    updatedAt: '',
  }
}

/** Bridges the legacy leads-table row onto the new schema's form seed. */
export function mockSeedFromLead(lead: Lead): LeadFormSeed {
  const legacyStage = lead.stage
  const legacySource = lead.source
  const legacyAssignee = lead.assignee

  const stage = MOCK_STAGES.find(
    (entry) =>
      entry.id === lead.stageId ||
      (legacyStage ? entry.slug === legacyStage.slug : false) ||
      (legacyStage ? entry.name.toLowerCase() === legacyStage.name.toLowerCase() : false),
  )
  const source = MOCK_SOURCES.find(
    (entry) =>
      entry.id === lead.sourceId ||
      (legacySource ? entry.name.toLowerCase() === legacySource.name.toLowerCase() : false),
  )
  const tagIds = lead.tags
    .map(
      (tag) =>
        MOCK_TAGS.find(
          (entry) => entry.id === tag.id || entry.name.toLowerCase() === tag.name.toLowerCase(),
        )?.id,
    )
    .filter((id): id is string => Boolean(id))
  const owner = MOCK_ASSIGNEES.find(
    (entry) =>
      entry.id === lead.assignedTo ||
      (legacyAssignee ? entry.email === legacyAssignee.email : false) ||
      (legacyAssignee?.name
        ? entry.name.toLowerCase() === legacyAssignee.name.toLowerCase()
        : false),
  )
  const followers = owner
    ? MOCK_ASSIGNEES.filter((entry) => entry.id !== owner.id)
        .slice(0, 1)
        .map((entry) => entry.id)
    : []

  return {
    id: lead.id,
    name: lead.name,
    email: lead.email,
    phone: lead.phone,
    city: null,
    address: null,
    sourceId: source?.id ?? null,
    stageId: stage?.id ?? MOCK_STAGES[0]?.id ?? null,
    priority: lead.priority,
    activeStatus: 'open',
    followupAt: null,
    initialNotes: lead.notes,
    tagIds,
    ownerId: owner?.id ?? null,
    followerIds: followers,
    catalogSelections: [catalogOptionValue('svc_self_assessment', 'sa_standard')],
    wonAt: legacyStage?.slug === 'won' ? lead.updatedAt || null : null,
    closedAt: null,
    createdAt: lead.createdAt || nowIso(),
    updatedAt: lead.updatedAt || nowIso(),
  }
}

// ---------------------------------------------------------------------------
// Mock bundle fixtures (notes, documents, events, attribution)
// ---------------------------------------------------------------------------

function buildAttribution(leadId: string): LeadAttribution {
  const landingPageUrl =
    'https://sial-accountants.co.uk/services/tax-returns/?utm_source=meta&utm_medium=paid_social&utm_campaign=medical_dec26&utm_content=self_assessment_video&fbclid=IwAR2QwZcJ0YwZhcHbFaWQMMzUwNjg1NTMxNzl4AAEFj7TYXyQ9L5cJ1gkSclcRGDZN43V8TvyFqNY8FIdHIK_ph86C6rdSnSdw_aem_y693TjRx8g5xgFpFHf7uA&utm_id=1202572657591201598&utm_term=120257265759130159'
  return {
    id: 'attr_1',
    leadId,
    landingPageUrl,
    referrerUrl: 'http://m.facebook.com/',
    utmSource: 'meta',
    utmMedium: 'paid_social',
    utmCampaign: 'medical_dec26',
    utmTerm: '120257265759130159',
    utmContent: 'self_assessment_video',
    utmId: '1202572657591201598',
    gclid: null,
    gbraid: null,
    wbraid: null,
    fbclid:
      'IwAR2QwZcJ0YwZhcHbFaWQMMzUwNjg1NTMxNzl4AAEFj7TYXyQ9L5cJ1gkSclcRGDZN43V8TvyFqNY8FIdHIK_ph86C6rdSnSdw_aem_y693TjRx8g5xgFpFHf7uA',
    msclkid: null,
    ttclid: null,
    liFatId: null,
    campaignId: '1202572657591201598',
    adsetId: '1202572657591201500',
    adId: '1202572657591201588',
    extraParams: {
      ctwa_clid: 'AfJ0sampleClickToWhatsApp93jd',
      placement: 'facebook_feed',
    },
    capturedAt: hoursAgo(72),
  }
}

function buildMockNotes(leadId: string): LeadNote[] {
  const createdOne = minutesAgo(25)
  const createdTwo = hoursAgo(5)
  return [
    {
      id: 'note_1',
      leadId,
      body: 'Spoke briefly on WhatsApp — prefers a call after 4pm. Needs help with self assessment, has sole trader income alongside GP salary and child benefit repayment.',
      authorId: 'user_1',
      authorName: 'Sana Malik',
      createdAt: createdOne,
      updatedAt: createdOne,
    },
    {
      id: 'note_2',
      leadId,
      body: 'Sent fee schedule and onboarding checklist. Waiting for photo ID before opening the job.',
      authorId: 'user_2',
      authorName: 'Ahmed Farooq',
      createdAt: createdTwo,
      updatedAt: createdTwo,
    },
  ]
}

function buildMockDocuments(leadId: string): LeadDocument[] {
  const documentPath = (fileName: string) => `mock/leads/${leadId}/${fileName}`
  const docOne = minutesAgo(12)
  const docTwo = hoursAgo(6)
  const docThree = hoursAgo(20)
  return [
    {
      id: 'doc_1',
      leadId,
      documentType: 'document',
      title: 'Proof of identity — passport scan',
      fileName: 'passport-scan.jpg',
      storagePath: documentPath('passport-scan.jpg'),
      mimeType: 'image/jpeg',
      sizeBytes: 1228800,
      uploadedById: 'user_3',
      uploadedByName: 'Ayesha Khan',
      invoiceId: null,
      createdAt: docOne,
      updatedAt: docOne,
    },
    {
      id: 'doc_2',
      leadId,
      documentType: 'quotation',
      title: 'Fee quote — Self Assessment',
      fileName: 'fee-quote-self-assessment-2026.pdf',
      storagePath: documentPath('fee-quote-self-assessment-2026.pdf'),
      mimeType: 'application/pdf',
      sizeBytes: 188743,
      uploadedById: 'user_1',
      uploadedByName: 'Sana Malik',
      invoiceId: null,
      createdAt: docTwo,
      updatedAt: docTwo,
    },
    {
      id: 'doc_3',
      leadId,
      documentType: 'invoice',
      title: 'Invoice INV-2041',
      fileName: 'invoice-2041.pdf',
      storagePath: documentPath('invoice-2041.pdf'),
      mimeType: 'application/pdf',
      sizeBytes: 251658,
      uploadedById: 'user_1',
      uploadedByName: 'Sana Malik',
      invoiceId: null,
      createdAt: docThree,
      updatedAt: docThree,
    },
  ]
}

export interface CreateLeadEventInput {
  leadId: string
  eventType: string
  eventSource: LeadEventSource
  actorId?: string | null
  actorName?: string | null
  description?: string | null
  payload?: LeadEvent['payload']
  externalId?: string | null
  durationSeconds?: number | null
  occurredAt?: string
}

export function createLeadEvent(input: CreateLeadEventInput): LeadEvent {
  return {
    id: nextMockId('evt'),
    leadId: input.leadId,
    eventType: input.eventType,
    eventSource: input.eventSource,
    actorId: input.actorId ?? null,
    actorName: input.actorName ?? null,
    description: input.description ?? null,
    payload: input.payload ?? {},
    externalId: input.externalId ?? null,
    durationSeconds: input.durationSeconds ?? null,
    occurredAt: input.occurredAt ?? nowIso(),
  }
}

function buildMockEvents(leadId: string): LeadEvent[] {
  const events: LeadEvent[] = [
    createLeadEvent({
      leadId,
      eventType: 'document.uploaded',
      eventSource: 'crm',
      actorId: 'user_3',
      actorName: 'Ayesha Khan',
      description: 'Document uploaded: passport-scan.jpg',
      payload: { file_name: 'passport-scan.jpg', document_type: 'document' },
      occurredAt: minutesAgo(12),
    }),
    createLeadEvent({
      leadId,
      eventType: 'note.added',
      eventSource: 'crm',
      actorId: 'user_1',
      actorName: 'Sana Malik',
      description: 'Internal note added',
      payload: { note_id: 'note_1' },
      occurredAt: minutesAgo(25),
    }),
    createLeadEvent({
      leadId,
      eventType: 'call.completed',
      eventSource: 'whatsapp',
      actorId: 'user_3',
      actorName: 'Ayesha Khan',
      description: 'Outbound WhatsApp call — discussed engagement scope and fee estimate',
      payload: { direction: 'outbound', status: 'completed' },
      externalId: 'wacid.BAE5F9E2A1C4D7',
      durationSeconds: 252,
      occurredAt: hoursAgo(2),
    }),
    createLeadEvent({
      leadId,
      eventType: 'whatsapp.conversation_started',
      eventSource: 'whatsapp',
      description: 'WhatsApp conversation started from the Facebook Ads enquiry',
      payload: { channel: 'whatsapp' },
      externalId: 'wa_conv_9f2a1c4b',
      occurredAt: hoursAgo(2.3),
    }),
    createLeadEvent({
      leadId,
      eventType: 'lead.updated',
      eventSource: 'crm',
      actorId: 'user_1',
      actorName: 'Sana Malik',
      description: 'Stage, priority and follow-up updated',
      payload: {
        changes: [
          { field: 'stage', from: 'New', to: 'Contacted' },
          { field: 'priority', from: 'medium', to: 'high' },
          { field: 'followup_at', from: null, to: hoursFromNow(24) },
        ],
      },
      occurredAt: hoursAgo(5),
    }),
    createLeadEvent({
      leadId,
      eventType: 'lead.reopened',
      eventSource: 'crm',
      actorId: 'user_1',
      actorName: 'Sana Malik',
      description: 'Reopened after the lead replied on WhatsApp',
      payload: { changes: [{ field: 'active_status', from: 'closed', to: 'open' }] },
      occurredAt: hoursAgo(22),
    }),
    createLeadEvent({
      leadId,
      eventType: 'lead.closed',
      eventSource: 'crm',
      actorId: 'user_1',
      actorName: 'Sana Malik',
      description: 'Marked closed — duplicate enquiry from the same campaign',
      payload: { changes: [{ field: 'active_status', from: 'open', to: 'closed' }] },
      occurredAt: daysAgo(1),
    }),
    createLeadEvent({
      leadId,
      eventType: 'lead.assigned',
      eventSource: 'crm',
      actorId: 'user_1',
      actorName: 'Sana Malik',
      description: 'Owner assigned to Sana Malik with Ayesha Khan as follower',
      payload: {
        changes: [
          { field: 'owner', from: null, to: 'Sana Malik' },
          { field: 'followers', from: null, to: 'Ayesha Khan' },
        ],
      },
      occurredAt: hoursAgo(70),
    }),
    createLeadEvent({
      leadId,
      eventType: 'lead.created',
      eventSource: 'api',
      description: 'Captured from the Facebook Ads enquiry form',
      payload: { source: 'Facebook Ads', landing_page: '/services/tax-returns/' },
      occurredAt: hoursAgo(72),
    }),
  ]
  return sortEventsNewestFirst(events)
}

function buildEditingBundle(seed: LeadFormSeed): LeadMockBundle {
  const leadId = seed.id || 'draft'
  return {
    seed: {
      ...seed,
      tagIds: [...seed.tagIds],
      followerIds: [...seed.followerIds],
      catalogSelections: [...seed.catalogSelections],
    },
    notes: buildMockNotes(leadId),
    documents: buildMockDocuments(leadId),
    events: buildMockEvents(leadId),
    attribution: buildAttribution(leadId),
  }
}

// ---------------------------------------------------------------------------
// Module-level mock store (so saved edits survive reopening the drawer)
// ---------------------------------------------------------------------------

const mockStore = new Map<string, LeadMockBundle>()

function cloneBundle(bundle: LeadMockBundle): LeadMockBundle {
  return {
    seed: {
      ...bundle.seed,
      tagIds: [...bundle.seed.tagIds],
      followerIds: [...bundle.seed.followerIds],
      catalogSelections: [...bundle.seed.catalogSelections],
    },
    notes: bundle.notes.map((note) => ({ ...note })),
    documents: bundle.documents.map((document) => ({ ...document })),
    events: bundle.events.map((event) => ({
      ...event,
      payload: {
        ...event.payload,
        changes: event.payload.changes?.map((change) => ({ ...change })),
      },
    })),
    attribution: bundle.attribution
      ? { ...bundle.attribution, extraParams: { ...bundle.attribution.extraParams } }
      : null,
  }
}

export function loadMockLeadBundle(seed: LeadFormSeed | null): LeadMockBundle {
  if (!seed) {
    return {
      seed: createEmptySeed(),
      notes: [],
      documents: [],
      events: [],
      attribution: null,
    }
  }
  const saved = mockStore.get(seed.id)
  if (saved) {
    return cloneBundle(saved)
  }
  return buildEditingBundle(seed)
}

export async function saveMockLeadBundle(bundle: LeadMockBundle): Promise<void> {
  await delay()
  mockStore.set(bundle.seed.id, cloneBundle(bundle))
}

// ---------------------------------------------------------------------------
// Change tracking for the History tab (what updated to what)
// ---------------------------------------------------------------------------

function joinOrNull(values: (string | null | undefined)[]): string | null {
  const cleaned = values.filter((value): value is string => Boolean(value))
  return cleaned.length > 0 ? cleaned.join(', ') : null
}

function seedComparableValues(seed: LeadFormSeed): Record<string, string | null> {
  const stage = mockStageById(seed.stageId)
  const source = mockSourceById(seed.sourceId)
  const catalogLabels = seed.catalogSelections.map(catalogSelectionLabel)
  return {
    name: seed.name.trim() || null,
    email: seed.email,
    phone: seed.phone,
    city: seed.city,
    address: seed.address,
    source: source?.name ?? null,
    stage: stage?.name ?? null,
    priority: seed.priority,
    active_status: seed.activeStatus,
    followup_at: seed.followupAt,
    tags: joinOrNull(seed.tagIds.map((id) => mockTagById(id)?.name)),
    owner: mockAssigneeById(seed.ownerId)?.name ?? null,
    followers: joinOrNull(seed.followerIds.map((id) => mockAssigneeById(id)?.name)),
    catalog_items: joinOrNull(catalogLabels),
  }
}

export function diffLeadSeeds(before: LeadFormSeed, after: LeadFormSeed): LeadEventChange[] {
  const beforeValues = seedComparableValues(before)
  const afterValues = seedComparableValues(after)
  const changes: LeadEventChange[] = []
  for (const field of Object.keys(beforeValues)) {
    const from = beforeValues[field] ?? null
    const to = afterValues[field] ?? null
    if (from !== to) {
      changes.push({ field, from, to })
    }
  }
  return changes
}
