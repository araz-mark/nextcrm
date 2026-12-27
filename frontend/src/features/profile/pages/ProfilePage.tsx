import { LockOutlined, IdcardOutlined, MailOutlined, SafetyCertificateOutlined } from '@ant-design/icons'
import { Alert, App as AntApp, Avatar, Button, Card, Descriptions, Flex, Form, Input, Tag, Typography, theme } from 'antd'
import { useNavigate } from 'react-router-dom'
import { useChangePassword, useResendVerification } from '@/features/auth/hooks'
import { passwordHint, passwordRules } from '@/features/users/passwordPolicy'
import { ThemeModeSwitch } from '@/components/ui/ThemeModeSwitch'
import { PageContainer } from '@/layouts/AppLayout/PageContainer'
import { getErrorMessage } from '@/lib/api/errors'
import { useAuthStore } from '@/store/authStore'
import { brand } from '@/theme/brand'

interface PasswordFormValues {
  currentPassword: string
  newPassword: string
  confirmPassword: string
}

function getInitials(name: string): string {
  return name
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('')
}

export default function ProfilePage() {
  const { token } = theme.useToken()
  const { message } = AntApp.useApp()
  const navigate = useNavigate()
  const [passwordForm] = Form.useForm<PasswordFormValues>()
  const user = useAuthStore((state) => state.user)
  const clearSession = useAuthStore((state) => state.clearSession)
  const changePasswordMutation = useChangePassword()
  const resendVerificationMutation = useResendVerification()

  if (!user) {
    return null
  }

  const handleResendVerification = async () => {
    try {
      const result = await resendVerificationMutation.mutateAsync()
      if (result.sent) {
        message.success(result.message)
      } else {
        message.warning(result.message)
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleChangePassword = async (values: PasswordFormValues) => {
    try {
      await changePasswordMutation.mutateAsync({
        currentPassword: values.currentPassword,
        newPassword: values.newPassword,
      })
      passwordForm.resetFields()
      // The backend revokes every token pair on password change, so this
      // session is over — send the user to sign in with the new password.
      message.success('Password updated. Please sign in again.')
      clearSession()
      navigate('/login', { replace: true })
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <PageContainer
      title="My profile"
      subtitle="Your signed-in account and the appearance of this workspace."
    >
      <Flex vertical gap={16} style={{ maxWidth: 760 }}>
        <Card>
          <Flex align="center" gap={16} wrap>
            <Avatar
              size={64}
              style={{ background: token.colorPrimary, color: brand.onPrimaryColor, fontSize: 22 }}
            >
              {getInitials(user.name)}
            </Avatar>
            <Flex vertical gap={2} style={{ minWidth: 0 }}>
              <Typography.Title level={4} style={{ margin: 0 }}>
                {user.name}
              </Typography.Title>
              <Typography.Text type="secondary">{user.email}</Typography.Text>
            </Flex>
            <Tag color="gold" variant="filled" style={{ marginInlineStart: 'auto' }}>
              {user.role}
            </Tag>
          </Flex>
        </Card>

        <Card title="Account details">
          <Descriptions
            column={1}
            colon={false}
            styles={{ label: { width: 180 } }}
            items={[
              {
                key: 'name',
                label: (
                  <Flex gap={8} align="center">
                    <IdcardOutlined /> Name
                  </Flex>
                ),
                children: user.name,
              },
              {
                key: 'email',
                label: (
                  <Flex gap={8} align="center">
                    <MailOutlined /> Email
                  </Flex>
                ),
                children: (
                  <Flex gap={8} align="center" wrap>
                    <span>{user.email}</span>
                    {user.emailVerified ? (
                      <Tag color="success" variant="filled">
                        Verified
                      </Tag>
                    ) : (
                      <Tag color="warning" variant="filled">
                        Not verified
                      </Tag>
                    )}
                  </Flex>
                ),
              },
              {
                key: 'role',
                label: (
                  <Flex gap={8} align="center">
                    <SafetyCertificateOutlined /> Role
                  </Flex>
                ),
                children: user.role,
              },
            ]}
          />
          {!user.emailVerified && (
            <Alert
              type="warning"
              showIcon
              style={{ marginTop: 16 }}
              message="Verify your email address"
              description="We sent a verification link to your inbox. Confirm it to secure your account."
              action={
                <Button
                  size="small"
                  loading={resendVerificationMutation.isPending}
                  onClick={handleResendVerification}
                >
                  Resend email
                </Button>
              }
            />
          )}
        </Card>

        <Card title="Change password">
          <Form<PasswordFormValues>
            form={passwordForm}
            layout="vertical"
            requiredMark={false}
            onFinish={handleChangePassword}
            style={{ maxWidth: 420 }}
          >
            <Typography.Paragraph type="secondary">
              Use your temporary password as the current password, then choose a new one you
              keep private.
            </Typography.Paragraph>
            <Form.Item
              name="currentPassword"
              label="Current password"
              rules={[{ required: true, message: 'Enter your current password' }]}
            >
              <Input.Password
                prefix={<LockOutlined />}
                placeholder="Current password"
                autoComplete="current-password"
              />
            </Form.Item>
            <Form.Item
              name="newPassword"
              label="New password"
              extra={passwordHint}
              rules={passwordRules}
            >
              <Input.Password
                prefix={<LockOutlined />}
                placeholder="New password"
                autoComplete="new-password"
              />
            </Form.Item>
            <Form.Item
              name="confirmPassword"
              label="Confirm new password"
              dependencies={['newPassword']}
              rules={[
                { required: true, message: 'Confirm your new password' },
                ({ getFieldValue }) => ({
                  validator(_rule, value) {
                    if (!value || getFieldValue('newPassword') === value) {
                      return Promise.resolve()
                    }
                    return Promise.reject(new Error('Passwords do not match'))
                  },
                }),
              ]}
            >
              <Input.Password
                prefix={<LockOutlined />}
                placeholder="Confirm new password"
                autoComplete="new-password"
              />
            </Form.Item>
            <Form.Item style={{ marginBottom: 0 }}>
              <Button type="primary" htmlType="submit" loading={changePasswordMutation.isPending}>
                Update password
              </Button>
            </Form.Item>
          </Form>
        </Card>

        <Card title="Appearance">
          <Flex vertical gap={12}>
            <Typography.Text type="secondary">
              Choose how the workspace looks. Your choice is saved automatically in this browser.
            </Typography.Text>
            <Flex>
              <ThemeModeSwitch block={false} />
            </Flex>
          </Flex>
        </Card>
      </Flex>
    </PageContainer>
  )
}
