import type {
  LeadActiveStatus,
  LeadCurrency,
  LeadDocumentType,
  LeadEventSource,
  LeadPriority,
} from '@/features/leads/types'

export const LEAD_PRIORITY_OPTIONS: { value: LeadPriority; label: string }[] = [
  { value: 'low', label: 'Low' },
  { value: 'medium', label: 'Medium' },
  { value: 'high', label: 'High' },
]

export const LEAD_PRIORITY_META: Record<LeadPriority, { label: string; color: string }> = {
  low: { label: 'Low', color: 'default' },
  medium: { label: 'Medium', color: 'blue' },
  high: { label: 'High', color: 'red' },
}

export const LEAD_CURRENCY_OPTIONS: { value: LeadCurrency; label: string }[] = [
  { value: 'PKR', label: 'PKR — Pakistani Rupee' },
  { value: 'USD', label: 'USD — US Dollar' },
  { value: 'GBP', label: 'GBP — British Pound' },
  { value: 'SAR', label: 'SAR — Saudi Riyal' },
  { value: 'AED', label: 'AED — UAE Dirham' },
]

export const LEAD_ACTIVE_STATUS_OPTIONS: { value: LeadActiveStatus; label: string }[] = [
  { value: 'open', label: 'Open' },
  { value: 'closed', label: 'Closed' },
]

export const LEAD_ACTIVE_STATUS_META: Record<
  LeadActiveStatus,
  { label: string; color: string }
> = {
  open: { label: 'Open', color: 'green' },
  closed: { label: 'Closed', color: 'default' },
}

export const LEAD_DOCUMENT_TYPE_OPTIONS: { value: LeadDocumentType; label: string }[] = [
  { value: 'document', label: 'Document' },
  { value: 'invoice', label: 'Invoice' },
  { value: 'quotation', label: 'Quotation' },
  { value: 'contract', label: 'Contract' },
  { value: 'receipt', label: 'Receipt' },
  { value: 'other', label: 'Other' },
]

export const LEAD_DOCUMENT_TYPE_META: Record<
  LeadDocumentType,
  { label: string; color: string }
> = {
  document: { label: 'Document', color: 'blue' },
  invoice: { label: 'Invoice', color: 'green' },
  quotation: { label: 'Quotation', color: 'gold' },
  contract: { label: 'Contract', color: 'purple' },
  receipt: { label: 'Receipt', color: 'cyan' },
  other: { label: 'Other', color: 'default' },
}

export const LEAD_EVENT_SOURCE_META: Record<
  LeadEventSource,
  { label: string; color: string }
> = {
  crm: { label: 'CRM', color: 'default' },
  whatsapp: { label: 'WhatsApp', color: 'green' },
  api: { label: 'API', color: 'purple' },
  system: { label: 'System', color: 'default' },
  import: { label: 'Import', color: 'gold' },
}
