import { toApiError } from '@/lib/api/errors'

/**
 * Carries a human-readable sign-in blocker (e.g. expired subscription) across
 * the full-page redirect to /login. A non-sensitive message in sessionStorage
 * — never a token, and never in the URL.
 */
const STORAGE_KEY = 'nextcrm:login-reason'

/** Backend error codes that must surface as a login-page alert. */
const BLOCKED_CODES = new Set([
  '2005', // SUBSCRIPTION_EXPIRED
  '2006', // TENANT_INACTIVE
])

const FALLBACK_MESSAGE = 'Your session has ended. Please sign in again.'

export function setLoginReason(message: string): void {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, message)
  } catch {
    // Storage unavailable (private mode) — the redirect still works, just
    // without the explanatory banner.
  }
}

/** Record the reason when an API failure is a billing/tenant block. */
export function noteAuthFailure(error: unknown): void {
  const apiError = toApiError(error)
  if (BLOCKED_CODES.has(apiError.code)) {
    setLoginReason(apiError.message || FALLBACK_MESSAGE)
  }
}

/** Read without clearing — safe under StrictMode's double render. */
export function readLoginReason(): string | null {
  try {
    return window.sessionStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

export function clearLoginReason(): void {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // Ignore — nothing to clean up when storage is unavailable.
  }
}