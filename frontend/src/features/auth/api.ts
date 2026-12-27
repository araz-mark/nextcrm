import { env } from '@/config/env'
import type { AuthSession, AuthUser, LoginCredentials } from '@/features/auth/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'
import { noteAuthFailure } from '@/lib/auth/loginReason'
import { setAccessToken } from '@/lib/auth/tokenStore'

const MOCK_LATENCY_MS = 500

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms)
  })
}

function toDisplayName(email: string): string {
  const [localPart] = email.split('@')
  if (!localPart) {
    return 'Next CRM Admin'
  }

  return localPart
    .split(/[._-]/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

/** `name` is nullable on the backend; the UI always renders a string. */
function normalizeUser(user: AuthUser): AuthUser {
  return {
    ...user,
    name: user.name?.trim() || user.email,
    emailVerified: user.emailVerified ?? false,
  }
}

/** Body of `POST /auth/refresh`: a token pair plus the current profile. */
interface RefreshPayload {
  accessToken?: string
  user?: AuthUser
}

/** Mock login: any valid email + 6 character password is accepted. */
export async function login(credentials: LoginCredentials): Promise<AuthSession> {
  if (env.useMockApi) {
    await delay(MOCK_LATENCY_MS)
    return {
      user: {
        id: 'usr_mock_1',
        name: toDisplayName(credentials.email) || 'Next CRM Admin',
        email: credentials.email,
        role: 'Owner',
        emailVerified: true,
      },
      accessToken: 'mock-access-token',
    }
  }

  return http
    .post<AuthSession>(endpoints.auth.login, credentials)
    .then((session) => ({ ...session, user: normalizeUser(session.user) }))
}

export interface ChangePasswordInput {
  currentPassword: string
  newPassword: string
}

/** Change the signed-in user's own password. */
export async function changePassword(input: ChangePasswordInput): Promise<void> {
  if (env.useMockApi) {
    await delay(MOCK_LATENCY_MS)
    return
  }

  await http.post<void>(endpoints.auth.changePassword, input)
}

export interface VerifyEmailResult {
  message: string
  email: string
}

/** Consume the single-use token from the verification email link. */
export async function verifyEmail(token: string): Promise<VerifyEmailResult> {
  if (env.useMockApi) {
    await delay(MOCK_LATENCY_MS)
    return { message: 'Email address verified', email: 'admin@nextcrm.example' }
  }

  return http.post<VerifyEmailResult>(endpoints.auth.verifyEmail, { token })
}

export interface ResendVerificationResult {
  message: string
  sent: boolean
}

/** Send a fresh verification link to the signed-in user's address. */
export async function resendVerification(): Promise<ResendVerificationResult> {
  if (env.useMockApi) {
    await delay(MOCK_LATENCY_MS)
    return { message: 'Verification email sent. Check your inbox (and spam folder).', sent: true }
  }

  return http.post<ResendVerificationResult>(endpoints.auth.resendVerification)
}

/** Silent session restore from the httpOnly refresh cookie. */
export async function fetchSession(): Promise<AuthSession | null> {
  if (env.useMockApi) {
    return null
  }

  try {
    const payload = await http.post<RefreshPayload>(endpoints.auth.refresh)
    if (!payload.accessToken) {
      return null
    }

    if (payload.user) {
      return { user: normalizeUser(payload.user), accessToken: payload.accessToken }
    }

    // A backend that rotates tokens without echoing the profile: resolve it
    // separately with the token we just received.
    setAccessToken(payload.accessToken)
    const user = await http.get<AuthUser>(endpoints.auth.me)
    return { user: normalizeUser(user), accessToken: payload.accessToken }
  } catch (error) {
    // An expired subscription blocks the silent restore too — keep the
    // reason so the login page can explain the bounce.
    noteAuthFailure(error)
    return null
  }
}
