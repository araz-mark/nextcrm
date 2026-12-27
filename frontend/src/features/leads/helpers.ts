import type { Lead, LeadDetail, LeadEvent, LeadFormSeed } from '@/features/leads/types'
import { formatDateTime, formatNumber } from '@/lib/utils/format'

const TAG_COLORS = [
  'blue',
  'cyan',
  'geekblue',
  'purple',
  'magenta',
  'gold',
  'green',
  'volcano',
]

/** Formats an optional lead value, keeping the currency code explicit. */
export function formatLeadValue(value: number | null, currency: string): string {
  if (value === null || Number.isNaN(value)) {
    return '—'
  }
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(value)
  } catch {
    // Unknown currency code — fall back to a plain code + number.
    return `${currency} ${formatNumber(Number(value.toFixed(2)))}`
  }
}

/** One-line summary of the lead's contact details for table cells. */
export function leadContactSummary(lead: Lead): string {
  const parts = [lead.company, lead.email, lead.phone].filter(
    (part): part is string => Boolean(part),
  )
  return parts.length > 0 ? parts.join(' · ') : '—'
}

/** Deterministic tag colour so the same tag keeps its colour between renders. */
export function tagColor(seed: string): string {
  let hash = 0
  for (let index = 0; index < seed.length; index += 1) {
    hash = (hash * 31 + seed.charCodeAt(index)) >>> 0
  }
  return TAG_COLORS[hash % TAG_COLORS.length] ?? 'default'
}

/** Trims an optional form value and turns blanks into `null`. */
export function cleanOptionalText(value: string | null | undefined): string | null {
  if (value === null || value === undefined) {
    return null
  }
  const trimmed = value.trim()
  return trimmed === '' ? null : trimmed
}

/** Two-letter initials for note/document author avatars. */
export function getInitials(name: string | null | undefined): string {
  const trimmed = (name ?? '').trim()
  if (trimmed === '') {
    return '?'
  }
  const parts = trimmed.split(/\s+/)
  const first = parts[0] ?? ''
  const last = parts.length > 1 ? (parts[parts.length - 1] ?? '') : ''
  const initials = `${first.charAt(0)}${last.charAt(0)}`.toUpperCase()
  return initials || '?'
}

/** Human-readable file size for lead documents. */
export function formatFileSize(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes) || bytes < 0) {
    return '—'
  }
  if (bytes < 1024) {
    return `${bytes} B`
  }
  const kb = bytes / 1024
  if (kb < 1024) {
    return `${kb < 10 ? kb.toFixed(1) : Math.round(kb)} KB`
  }
  const mb = kb / 1024
  if (mb < 1024) {
    return `${mb.toFixed(mb < 10 ? 1 : 0)} MB`
  }
  return `${(mb / 1024).toFixed(1)} GB`
}

/** Call / activity duration such as `4m 12s`. */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds) || seconds < 0) {
    return '—'
  }
  const whole = Math.round(seconds)
  if (whole < 60) {
    return `${whole}s`
  }
  const minutes = Math.floor(whole / 60)
  const remainder = whole % 60
  if (minutes < 60) {
    return remainder > 0 ? `${minutes}m ${remainder}s` : `${minutes}m`
  }
  const hours = Math.floor(minutes / 60)
  const leftMinutes = minutes % 60
  return leftMinutes > 0 ? `${hours}h ${leftMinutes}m` : `${hours}h`
}

/** Tag colour for a lead stage badge in the form header. */
export function stageTagColor(slug: string | null | undefined): string {
  switch ((slug ?? '').toLowerCase()) {
    case 'new':
      return 'blue'
    case 'contacted':
      return 'cyan'
    case 'qualified':
      return 'geekblue'
    case 'proposal':
      return 'gold'
    case 'negotiation':
      return 'orange'
    case 'won':
      return 'green'
    case 'lost':
      return 'red'
    case 'closed':
      return 'default'
    default:
      return 'purple'
  }
}

const FIELD_LABELS: Record<string, string> = {
  name: 'Name',
  email: 'Email',
  phone: 'Phone',
  city: 'City',
  address: 'Address',
  source: 'Source',
  source_id: 'Source',
  sourceId: 'Source',
  stage: 'Stage',
  stage_id: 'Stage',
  stageId: 'Stage',
  priority: 'Priority',
  active_status: 'Open status',
  activeStatus: 'Open status',
  followup_at: 'Follow-up',
  followupAt: 'Follow-up',
  initial_notes: 'Initial notes',
  initialNotes: 'Initial notes',
  tags: 'Tags',
  owner: 'Owner',
  followers: 'Followers',
  catalog_items: 'Products & services',
  catalogSelections: 'Products & services',
  won_at: 'Won at',
  closed_at: 'Closed at',
  landing_page_url: 'Landing page URL',
  referrer_url: 'Referrer URL',
  utm_source: 'utm_source',
  utm_medium: 'utm_medium',
  utm_campaign: 'utm_campaign',
  utm_term: 'utm_term',
  utm_content: 'utm_content',
  utm_id: 'utm_id',
}

/** Friendly label for the snake_case field name stored in event payloads. */
export function leadFieldLabel(field: string): string {
  const mapped = FIELD_LABELS[field]
  if (mapped) {
    return mapped
  }
  const spaced = field
    .replace(/[_.]+/g, ' ')
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .trim()
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

const CHANGE_VALUE_LABELS: Record<string, string> = {
  open: 'Open',
  closed: 'Closed',
  low: 'Low',
  medium: 'Medium',
  high: 'High',
}

/** Formats an event change value, turning ISO timestamps into readable dates. */
export function formatChangeValue(value: string | null | undefined): string {
  if (value === null || value === undefined) {
    return '—'
  }
  const trimmed = value.trim()
  if (trimmed === '') {
    return '—'
  }
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(trimmed)) {
    return formatDateTime(trimmed)
  }
  if (trimmed === 'true' || trimmed === 'false') {
    return trimmed === 'true' ? 'Yes' : 'No'
  }
  return CHANGE_VALUE_LABELS[trimmed.toLowerCase()] ?? trimmed
}

/** Newest-first ordering for lead journey events. */
export function sortEventsNewestFirst(events: LeadEvent[]): LeadEvent[] {
  return [...events].sort(
    (a, b) => new Date(b.occurredAt).getTime() - new Date(a.occurredAt).getTime(),
  )
}

/** Encodes a catalog product/service (and optional variant) for the multi-select. */
export function catalogOptionValue(itemId: string, variantId?: string | null): string {
  return variantId ? `variant:${itemId}:${variantId}` : `item:${itemId}`
}

/** Inverse of `catalogOptionValue`; returns null for malformed values. */
export function parseCatalogSelection(
  value: string,
): { itemId: string; variantId: string | null } | null {
  const [kind, itemId, variantId] = value.split(':')
  if (!itemId) {
    return null
  }
  if (kind === 'variant' && variantId) {
    return { itemId, variantId }
  }
  if (kind === 'item') {
    return { itemId, variantId: null }
  }
  return null
}

/** Maps a fetched lead detail onto the create/edit form seed. */
export function leadDetailToFormSeed(detail: LeadDetail): LeadFormSeed {
  return {
    id: detail.id,
    name: detail.name,
    email: detail.email,
    phone: detail.phone,
    city: detail.city,
    address: detail.address,
    sourceId: detail.sourceId,
    stageId: detail.stageId,
    priority: detail.priority,
    activeStatus: detail.activeStatus,
    followupAt: detail.followupAt,
    initialNotes: detail.initialNotes,
    tagIds: detail.tags.map((tag) => tag.id),
    ownerId: detail.ownerId,
    followerIds: detail.followerIds.filter((id) => id !== detail.ownerId),
    catalogSelections: detail.catalogItems.map((item) =>
      catalogOptionValue(item.itemId, item.variantId),
    ),
    wonAt: detail.wonAt,
    closedAt: detail.closedAt,
    createdAt: detail.createdAt,
    updatedAt: detail.updatedAt,
  }
}

/** Hostname shown in the tracking summary (without `www.`). */
export function urlHostname(url: string | null | undefined): string | null {
  if (!url) {
    return null
  }
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return null
  }
}

/** Pathname shown as "Source page" in the tracking summary. */
export function urlPathname(url: string | null | undefined): string | null {
  if (!url) {
    return null
  }
  try {
    const parsed = new URL(url)
    return parsed.pathname || '/'
  } catch {
    return null
  }
}
