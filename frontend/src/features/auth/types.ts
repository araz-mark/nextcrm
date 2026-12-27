export interface AuthUser {
  id: string
  name: string
  email: string
  role: string
  emailVerified: boolean
}

export interface LoginCredentials {
  email: string
  password: string
}

export interface AuthSession {
  user: AuthUser
  accessToken: string
}
