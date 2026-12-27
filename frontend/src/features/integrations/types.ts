/**
 * Domain types for the tenant ElevenLabs integration.
 *
 * Mirrors `backend/services/integrations/src/api/schemas.py`. Credentials are
 * write-only: the backend only ever returns presence flags and masked hints.
 */

export type ElevenLabsChannelType = 'whatsapp' | 'website'

/** Lead fields a welcome-template parameter can pull from. */
export type OutreachParamField =
  | 'name'
  | 'first_name'
  | 'phone'
  | 'email'
  | 'city'
  | 'source'

export interface OutreachTemplateParam {
  field: OutreachParamField
  /** Named templates only; omit for positional {{1}}, {{2}} parameters. */
  parameterName?: string | null
}

/** An approved Meta template offered in the outreach picker. */
export interface WhatsAppTemplate {
  name: string
  language: string
  category: string | null
  bodyText: string
  /** Named body parameters in order; empty for positional templates. */
  parameterNames: string[]
  parameterCount: number
}

export interface ElevenLabsChannel {
  id: string
  tenantId: string
  channel: ElevenLabsChannelType
  agentId: string
  phoneNumberId: string | null
  label: string | null
  leadSourceId: string | null
  leadSourceName: string | null
  leadSourceSlug: string | null
  botEnabled: boolean
  isActive: boolean
  outreachEnabled: boolean
  outreachTemplateName: string | null
  outreachTemplateLanguage: string | null
  outreachTemplateParams: OutreachTemplateParam[]
  /** Lead sources outreach applies to; empty = every non-chat source. */
  outreachSourceIds: string[]
  createdAt: string | null
  updatedAt: string | null
}

export interface ElevenLabsConfig {
  configured: boolean
  apiKeySet: boolean
  apiKeyHint: string | null
  webhookSecretSet: boolean
  webhookSecretHint: string | null
  webhookToken: string
  webhookPath: string
  isActive: boolean
  lastVerifiedAt: string | null
  metaWabaId: string | null
  metaTokenSet: boolean
  metaTokenHint: string | null
  channels: ElevenLabsChannel[]
}

export interface UpdateElevenLabsConfigInput {
  apiKey?: string
  webhookSecret?: string
  isActive?: boolean
  metaWabaId?: string
  metaAccessToken?: string
}

export interface CreateElevenLabsChannelInput {
  channel: ElevenLabsChannelType
  agentId: string
  phoneNumberId?: string | null
  label?: string | null
  leadSourceId?: string | null
  botEnabled?: boolean
  isActive?: boolean
  outreachEnabled?: boolean
  outreachTemplateName?: string | null
  outreachTemplateLanguage?: string | null
  outreachTemplateParams?: OutreachTemplateParam[]
  outreachSourceIds?: string[]
}

export interface UpdateElevenLabsChannelInput {
  agentId?: string
  phoneNumberId?: string | null
  label?: string | null
  leadSourceId?: string | null
  botEnabled?: boolean
  isActive?: boolean
  outreachEnabled?: boolean
  outreachTemplateName?: string | null
  outreachTemplateLanguage?: string | null
  outreachTemplateParams?: OutreachTemplateParam[]
  outreachSourceIds?: string[]
}

// --- Facebook Lead Ads ------------------------------------------------------

export interface FacebookConfig {
  configured: boolean
  pageAccessTokenSet: boolean
  pageAccessTokenHint: string | null
  appSecretSet: boolean
  appSecretHint: string | null
  pageId: string | null
  webhookToken: string
  verifyToken: string
  webhookPath: string
  isActive: boolean
  lastVerifiedAt: string | null
  leadSourceId: string | null
  leadSourceName: string | null
  leadSourceSlug: string | null
}

export interface UpdateFacebookConfigInput {
  pageAccessToken?: string
  pageId?: string
  appSecret?: string
  isActive?: boolean
}
