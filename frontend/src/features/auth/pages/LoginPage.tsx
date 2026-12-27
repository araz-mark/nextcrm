import { LockOutlined, MailOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Button, Flex, Form, Input, Typography } from 'antd'
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { homePath } from '@/config/navigation'
import { useLogin } from '@/features/auth/hooks'
import type { LoginCredentials } from '@/features/auth/types'
import { getErrorMessage } from '@/lib/api/errors'
import { clearLoginReason, readLoginReason } from '@/lib/auth/loginReason'

interface LoginLocationState {
  from?: string
}

export default function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const login = useLogin()
  const { message } = AntApp.useApp()

  const state = location.state as LoginLocationState | null
  const redirectTo = state?.from ?? homePath

  // Why the visitor landed here (e.g. expired subscription). Read during
  // render, cleared in an effect so StrictMode's double invoke keeps it.
  const [loginReason] = useState(readLoginReason)
  useEffect(() => {
    clearLoginReason()
  }, [])

  const initialValues: Partial<LoginCredentials> = {}

  const handleFinish = async (values: LoginCredentials) => {
    try {
      await login.mutateAsync(values)
      message.success('Welcome back')
      navigate(redirectTo, { replace: true })
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <Flex vertical gap={4}>
      <Typography.Title level={4} style={{ margin: 0 }}>
        Welcome back
      </Typography.Title>
      <Typography.Text type="secondary">
        Enter your credentials to access the dashboard.
      </Typography.Text>

      {loginReason && (
        <Alert
          type="warning"
          showIcon
          message={loginReason}
          style={{ marginTop: 16 }}
        />
      )}

      <Form<LoginCredentials>
        layout="vertical"
        requiredMark={false}
        onFinish={handleFinish}
        initialValues={initialValues}
        style={{ marginTop: 20 }}
      >
        <Form.Item
          name="email"
          label="Email"
          rules={[
            { required: true, message: 'Email is required' },
            { type: 'email', message: 'Enter a valid email address' },
          ]}
        >
          <Input prefix={<MailOutlined />} placeholder="you@company.com" autoComplete="email" />
        </Form.Item>

        <Form.Item
          name="password"
          label="Password"
          rules={[
            { required: true, message: 'Password is required' },
            { min: 6, message: 'Password must be at least 6 characters' },
          ]}
        >
          <Input.Password
            prefix={<LockOutlined />}
            placeholder="••••••••"
            autoComplete="current-password"
          />
        </Form.Item>

        <Form.Item style={{ marginBottom: 12, marginTop: 24 }}>
          <Button type="primary" htmlType="submit" block loading={login.isPending}>
            Sign in
          </Button>
        </Form.Item>
      </Form>

      <Typography.Text
        type="secondary"
        style={{ display: 'block', textAlign: 'center', fontSize: 12 }}
      >
        Accounts are created by your administrator.
      </Typography.Text>
    </Flex>
  )
}
