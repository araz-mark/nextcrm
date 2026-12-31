const DEV_API_FALLBACK = 'http://localhost:8000/api'

function readApiBaseUrl(): string {
  const value = import.meta.env.VITE_API_BASE_URL?.trim()
  if (value) {
    return value
  }

  if (import.meta.env.PROD) {
    throw new Error('VITE_API_BASE_URL must be set for production builds.')
  }

  return DEV_API_FALLBACK
}

const apiBaseUrl = readApiBaseUrl()

/**
 * Public origin that external providers (ElevenLabs, Meta) must call for
 * webhooks. Explicit VITE_WEBHOOK_BASE_URL wins so local dev still shows the
 * live URL; otherwise derive the origin from the API base URL.
 */
function readWebhookBaseUrl(): string {
  const value = import.meta.env.VITE_WEBHOOK_BASE_URL?.trim()
  const base = value || apiBaseUrl
  return base.replace(/\/+$/, '').replace(/\/api(\/v1)?$/i, '')
}

export const env = {
  appName: import.meta.env.VITE_APP_NAME?.trim() || 'Next CRM',
  apiBaseUrl,
  webhookBaseUrl: readWebhookBaseUrl(),
  /** Mock mode is on unless the flag is explicitly set to "false". */
  useMockApi: import.meta.env.VITE_USE_MOCK_API !== 'false',
} as const
