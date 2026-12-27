import type {
  CreateElevenLabsChannelInput,
  ElevenLabsChannel,
  ElevenLabsConfig,
  FacebookConfig,
  OutreachParamField,
  OutreachTemplateParam,
  UpdateElevenLabsChannelInput,
  UpdateElevenLabsConfigInput,
  UpdateFacebookConfigInput,
  WhatsAppTemplate,
} from '@/features/integrations/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/integrations`
 * (mounted at `/api/v1/integrations/elevenlabs`). Every call is admin-only.
 */

interface WireOutreachParam {
  field: string
  parameterName?: string | null
}

interface WireChannel {
  id: string
  tenantId?: string | null
  channel: string
  agentId: string
  phoneNumberId?: string | null
  label?: string | null
  leadSourceId?: string | null
  leadSourceName?: string | null
  leadSourceSlug?: string | null
  botEnabled?: boolean
  isActive?: boolean
  outreachEnabled?: boolean
  outreachTemplateName?: string | null
  outreachTemplateLanguage?: string | null
  outreachTemplateParams?: WireOutreachParam[]
  outreachSourceIds?: string[]
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireConfig {
  configured?: boolean
  apiKeySet?: boolean
  apiKeyHint?: string | null
  webhookSecretSet?: boolean
  webhookSecretHint?: string | null
  webhookToken: string
  webhookPath: string
  isActive?: boolean
  lastVerifiedAt?: string | null
  metaWabaId?: string | null
  metaTokenSet?: boolean
  metaTokenHint?: string | null
  channels?: WireChannel[]
}

const OUTREACH_PARAM_FIELDS: OutreachParamField[] = [
  'name',
  'first_name',
  'phone',
  'email',
  'city',
  'source',
]

function toOutreachParam(wire: WireOutreachParam): OutreachTemplateParam {
  const field = OUTREACH_PARAM_FIELDS.includes(wire.field as OutreachParamField)
    ? (wire.field as OutreachParamField)
    : 'name'
  return { field, parameterName: wire.parameterName ?? null }
}

function toChannel(wire: WireChannel): ElevenLabsChannel {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? '',
    channel: wire.channel === 'whatsapp' ? 'whatsapp' : 'website',
    agentId: wire.agentId,
    phoneNumberId: wire.phoneNumberId ?? null,
    label: wire.label ?? null,
    leadSourceId: wire.leadSourceId ?? null,
    leadSourceName: wire.leadSourceName ?? null,
    leadSourceSlug: wire.leadSourceSlug ?? null,
    botEnabled: Boolean(wire.botEnabled),
    isActive: wire.isActive ?? true,
    outreachEnabled: Boolean(wire.outreachEnabled),
    outreachTemplateName: wire.outreachTemplateName ?? null,
    outreachTemplateLanguage: wire.outreachTemplateLanguage ?? null,
    outreachTemplateParams: (wire.outreachTemplateParams ?? []).map(toOutreachParam),
    outreachSourceIds: wire.outreachSourceIds ?? [],
    createdAt: wire.createdAt ?? null,
    updatedAt: wire.updatedAt ?? null,
  }
}

function toConfig(wire: WireConfig): ElevenLabsConfig {
  return {
    configured: Boolean(wire.configured),
    apiKeySet: Boolean(wire.apiKeySet),
    apiKeyHint: wire.apiKeyHint ?? null,
    webhookSecretSet: Boolean(wire.webhookSecretSet),
    webhookSecretHint: wire.webhookSecretHint ?? null,
    webhookToken: wire.webhookToken,
    webhookPath: wire.webhookPath,
    isActive: wire.isActive ?? true,
    lastVerifiedAt: wire.lastVerifiedAt ?? null,
    metaWabaId: wire.metaWabaId ?? null,
    metaTokenSet: Boolean(wire.metaTokenSet),
    metaTokenHint: wire.metaTokenHint ?? null,
    channels: (wire.channels ?? []).map(toChannel),
  }
}

export async function getElevenLabsConfig(): Promise<ElevenLabsConfig> {
  const wire = await http.get<WireConfig>(endpoints.integrations.elevenlabs.config)
  return toConfig(wire)
}

export async function updateElevenLabsConfig(
  input: UpdateElevenLabsConfigInput,
): Promise<ElevenLabsConfig> {
  const payload: Record<string, unknown> = {}
  if (input.apiKey !== undefined) {
    payload.apiKey = input.apiKey
  }
  if (input.webhookSecret !== undefined) {
    payload.webhookSecret = input.webhookSecret
  }
  if (input.isActive !== undefined) {
    payload.isActive = input.isActive
  }
  if (input.metaWabaId !== undefined) {
    payload.metaWabaId = input.metaWabaId
  }
  if (input.metaAccessToken !== undefined) {
    payload.metaAccessToken = input.metaAccessToken
  }
  const wire = await http.put<WireConfig>(
    endpoints.integrations.elevenlabs.config,
    payload,
  )
  return toConfig(wire)
}

export async function verifyElevenLabsConfig(): Promise<ElevenLabsConfig> {
  const wire = await http.post<WireConfig>(endpoints.integrations.elevenlabs.verify)
  return toConfig(wire)
}

interface WireWhatsAppTemplate {
  name: string
  language: string
  category?: string | null
  bodyText?: string
  parameterNames?: string[]
  parameterCount?: number
}

/** Approved Meta templates for the outreach picker (fetched on demand). */
export async function listWhatsAppTemplates(): Promise<WhatsAppTemplate[]> {
  const wire = await http.get<{ templates?: WireWhatsAppTemplate[] }>(
    endpoints.integrations.elevenlabs.whatsappTemplates,
  )
  return (wire.templates ?? []).map((template) => ({
    name: template.name,
    language: template.language,
    category: template.category ?? null,
    bodyText: template.bodyText ?? '',
    parameterNames: template.parameterNames ?? [],
    parameterCount: template.parameterCount ?? 0,
  }))
}

export async function createElevenLabsChannel(
  input: CreateElevenLabsChannelInput,
): Promise<ElevenLabsChannel> {
  const wire = await http.post<WireChannel>(
    endpoints.integrations.elevenlabs.channels,
    input,
  )
  return toChannel(wire)
}

export async function updateElevenLabsChannel(
  id: string,
  input: UpdateElevenLabsChannelInput,
): Promise<ElevenLabsChannel> {
  const wire = await http.patch<WireChannel>(
    endpoints.integrations.elevenlabs.channel(id),
    input,
  )
  return toChannel(wire)
}

export async function deleteElevenLabsChannel(id: string): Promise<void> {
  await http.delete<{ message: string; channelId: string }>(
    endpoints.integrations.elevenlabs.channel(id),
  )
}

interface WireFacebookConfig {
  configured?: boolean
  pageAccessTokenSet?: boolean
  pageAccessTokenHint?: string | null
  appSecretSet?: boolean
  appSecretHint?: string | null
  pageId?: string | null
  webhookToken: string
  verifyToken: string
  webhookPath: string
  isActive?: boolean
  lastVerifiedAt?: string | null
  leadSourceId?: string | null
  leadSourceName?: string | null
  leadSourceSlug?: string | null
}

function toFacebookConfig(wire: WireFacebookConfig): FacebookConfig {
  return {
    configured: Boolean(wire.configured),
    pageAccessTokenSet: Boolean(wire.pageAccessTokenSet),
    pageAccessTokenHint: wire.pageAccessTokenHint ?? null,
    appSecretSet: Boolean(wire.appSecretSet),
    appSecretHint: wire.appSecretHint ?? null,
    pageId: wire.pageId ?? null,
    webhookToken: wire.webhookToken,
    verifyToken: wire.verifyToken,
    webhookPath: wire.webhookPath,
    isActive: wire.isActive ?? true,
    lastVerifiedAt: wire.lastVerifiedAt ?? null,
    leadSourceId: wire.leadSourceId ?? null,
    leadSourceName: wire.leadSourceName ?? null,
    leadSourceSlug: wire.leadSourceSlug ?? null,
  }
}

export async function getFacebookConfig(): Promise<FacebookConfig> {
  const wire = await http.get<WireFacebookConfig>(endpoints.integrations.facebook.config)
  return toFacebookConfig(wire)
}

export async function updateFacebookConfig(
  input: UpdateFacebookConfigInput,
): Promise<FacebookConfig> {
  const payload: Record<string, unknown> = {}
  if (input.pageAccessToken !== undefined) {
    payload.pageAccessToken = input.pageAccessToken
  }
  if (input.pageId !== undefined) {
    payload.pageId = input.pageId
  }
  if (input.appSecret !== undefined) {
    payload.appSecret = input.appSecret
  }
  if (input.isActive !== undefined) {
    payload.isActive = input.isActive
  }
  const wire = await http.put<WireFacebookConfig>(
    endpoints.integrations.facebook.config,
    payload,
  )
  return toFacebookConfig(wire)
}

export async function verifyFacebookConfig(): Promise<FacebookConfig> {
  const wire = await http.post<WireFacebookConfig>(endpoints.integrations.facebook.verify)
  return toFacebookConfig(wire)
}
