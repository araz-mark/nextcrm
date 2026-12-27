import { useEffect, useRef, useState } from 'react'
import { Button, Result, Spin } from 'antd'
import { Link, useSearchParams } from 'react-router-dom'
import { homePath } from '@/config/navigation'
import { verifyEmail } from '@/features/auth/api'
import { getErrorMessage } from '@/lib/api/errors'
import { useAuthStore } from '@/store/authStore'

type VerificationState =
  | { status: 'verifying' }
  | { status: 'success'; email: string }
  | { status: 'error'; message: string }

/**
 * Landing page for the verification email link (`/verify-email?token=...`).
 * Public: the single-use token is the proof, no session required.
 */
export default function VerifyEmailPage() {
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token') ?? ''
  const user = useAuthStore((state) => state.user)
  const patchUser = useAuthStore((state) => state.patchUser)
  const [state, setState] = useState<VerificationState>({ status: 'verifying' })
  // StrictMode mounts effects twice in dev; the token is single-use, so the
  // POST must fire exactly once.
  const startedRef = useRef(false)

  useEffect(() => {
    if (startedRef.current) {
      return
    }
    startedRef.current = true

    if (!token) {
      setState({
        status: 'error',
        message: 'This verification link is incomplete. Use the link from your email.',
      })
      return
    }

    verifyEmail(token)
      .then((result) => {
        setState({ status: 'success', email: result.email })
        // Keep a signed-in session in sync when it verifies its own address.
        if (user && user.email === result.email) {
          patchUser({ emailVerified: true })
        }
      })
      .catch((error) => {
        setState({ status: 'error', message: getErrorMessage(error) })
      })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once per mount
  }, [])

  if (state.status === 'verifying') {
    return (
      <Result
        icon={<Spin size="large" />}
        title="Verifying your email…"
        subTitle="This only takes a moment."
      />
    )
  }

  const continueLink = user ? (
    <Link to={homePath}>
      <Button type="primary">Back to dashboard</Button>
    </Link>
  ) : (
    <Link to="/login">
      <Button type="primary">Go to sign in</Button>
    </Link>
  )

  if (state.status === 'success') {
    return (
      <Result
        status="success"
        title="Email verified"
        subTitle={`${state.email} is confirmed. Your account is now secured.`}
        extra={continueLink}
      />
    )
  }

  return (
    <Result
      status="warning"
      title="Verification failed"
      subTitle={`${state.message} You can sign in and request a new link from your profile.`}
      extra={continueLink}
    />
  )
}