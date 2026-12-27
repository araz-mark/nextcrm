import {
  LinkOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  Card,
  Flex,
  Input,
  Spin,
  Switch,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import { useState } from 'react'
import { env } from '@/config/env'
import {
  useFacebookConfig,
  useUpdateFacebookConfig,
  useVerifyFacebook,
} from '@/features/integrations/hooks'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDateTime } from '@/lib/utils/format'

function buildWebhookUrl(webhookPath: string): string {
  const base = env.apiBaseUrl.replace(/\/+$/, '')
  const root = base.replace(/\/api(\/v1)?$/i, '')
  const path = webhookPath.startsWith('/') ? webhookPath : `/${webhookPath}`
  return root ? `${root}${path}` : path
}

/**
 * Tenant Facebook Lead Ads settings: Page access token, Page ID, webhook
 * verification + ingestion switch. Admin-only.
 */
export function FacebookLeadsPanel() {
  const { message } = AntApp.useApp()
  const configQuery = useFacebookConfig()
  const updateConfigMutation = useUpdateFacebookConfig()
  const verifyMutation = useVerifyFacebook()

  const [pageAccessTokenInput, setPageAccessTokenInput] = useState('')
  const [pageIdInput, setPageIdInput] = useState('')
  const [appSecretInput, setAppSecretInput] = useState('')
  const [togglingActive, setTogglingActive] = useState(false)

  const config = configQuery.data

  if (configQuery.isError && !config) {
    return (
      <Alert
        type="error"
        showIcon
        message="Could not load Facebook Lead Ads settings"
        description={getErrorMessage(configQuery.error)}
        action={
          <Button size="small" onClick={() => void configQuery.refetch()}>
            Retry
          </Button>
        }
      />
    )
  }

  if (!config) {
    return (
      <Flex align="center" justify="center" style={{ minHeight: 240 }}>
        <Spin tip="Loading Facebook Lead Ads settings…" />
      </Flex>
    )
  }

  const webhookUrl = buildWebhookUrl(config.webhookPath)
  const trimmedToken = pageAccessTokenInput.trim()
  const trimmedPageId = pageIdInput.trim()
  const trimmedAppSecret = appSecretInput.trim()
  const pageIdChanged = trimmedPageId !== '' && trimmedPageId !== (config.pageId ?? '')
  const hasChanges = trimmedToken !== '' || pageIdChanged || trimmedAppSecret !== ''

  const handleSave = async () => {
    if (!hasChanges) {
      return
    }
    try {
      await updateConfigMutation.mutateAsync({
        ...(trimmedToken ? { pageAccessToken: trimmedToken } : {}),
        ...(pageIdChanged ? { pageId: trimmedPageId } : {}),
        ...(trimmedAppSecret ? { appSecret: trimmedAppSecret } : {}),
      })
      setPageAccessTokenInput('')
      setPageIdInput('')
      setAppSecretInput('')
      message.success('Facebook Lead Ads settings saved')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleToggleActive = async (checked: boolean) => {
    setTogglingActive(true)
    try {
      await updateConfigMutation.mutateAsync({ isActive: checked })
      message.success(checked ? 'Facebook lead ingestion enabled' : 'Facebook lead ingestion paused')
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setTogglingActive(false)
    }
  }

  const handleVerify = async () => {
    try {
      await verifyMutation.mutateAsync()
      message.success('Page access token verified with Facebook')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <Flex vertical gap={16}>
      {configQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(configQuery.error)} />
      ) : null}

      <Card
        title={
          <Flex align="center" gap={8}>
            <SafetyCertificateOutlined />
            <span>Credentials</span>
            <Tag color={config.configured ? 'green' : 'default'} style={{ marginInlineStart: 4 }}>
              {config.configured ? 'Configured' : 'Not configured'}
            </Tag>
          </Flex>
        }
        extra={
          <Tooltip title={config.pageAccessTokenSet ? undefined : 'Save a Page access token first'}>
            <Button
              icon={<SafetyCertificateOutlined />}
              loading={verifyMutation.isPending}
              disabled={!config.pageAccessTokenSet}
              onClick={() => void handleVerify()}
            >
              Verify token
            </Button>
          </Tooltip>
        }
      >
        <Flex vertical gap={16}>
          <Flex gap={16} wrap>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>Page access token</Typography.Text>
              <Input.Password
                value={pageAccessTokenInput}
                onChange={(event) => setPageAccessTokenInput(event.target.value)}
                maxLength={512}
                autoComplete="off"
                placeholder={
                  config.pageAccessTokenSet
                    ? `Configured (${config.pageAccessTokenHint ?? '••••'}) — enter a new token to replace`
                    : 'Paste the Facebook Page access token'
                }
              />
            </Flex>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>Page ID</Typography.Text>
              <Input
                value={pageIdInput}
                onChange={(event) => setPageIdInput(event.target.value)}
                maxLength={120}
                autoComplete="off"
                placeholder={config.pageId ? `Configured (${config.pageId})` : 'e.g. 123456789012345'}
              />
            </Flex>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>App secret</Typography.Text>
              <Input.Password
                value={appSecretInput}
                onChange={(event) => setAppSecretInput(event.target.value)}
                maxLength={512}
                autoComplete="off"
                placeholder={
                  config.appSecretSet
                    ? `Configured (${config.appSecretHint ?? 'saved'}) - enter a new secret to replace`
                    : 'Paste the app secret from your Meta app (optional)'
                }
              />
            </Flex>
          </Flex>

          <Flex justify="flex-end" align="center" gap={12} wrap>
            <Flex align="center" gap={16} wrap>
              <Flex align="center" gap={8}>
                <Typography.Text>Webhook ingestion</Typography.Text>
                <Switch
                  checked={config.isActive}
                  loading={togglingActive}
                  onChange={(checked) => void handleToggleActive(checked)}
                  aria-label="Toggle Facebook webhook ingestion"
                />
              </Flex>
              <Button
                type="primary"
                loading={updateConfigMutation.isPending && !togglingActive}
                disabled={!hasChanges}
                onClick={() => void handleSave()}
              >
                Save settings
              </Button>
            </Flex>
          </Flex>

          <Flex align="center" gap={12} wrap>
            <Tag
              color={config.pageAccessTokenSet ? 'green' : 'default'}
              style={{ marginInlineEnd: 0 }}
            >
              Page token {config.pageAccessTokenSet ? config.pageAccessTokenHint ?? 'saved' : 'not set'}
            </Tag>
            <Tag color={config.pageId ? 'green' : 'default'} style={{ marginInlineEnd: 0 }}>
              Page ID {config.pageId ?? 'not set'}
            </Tag>
            <Tag
              color={config.appSecretSet ? 'green' : 'default'}
              style={{ marginInlineEnd: 0 }}
            >
              App secret {config.appSecretSet ? config.appSecretHint ?? 'saved' : 'not set'}
            </Tag>
            <Tag style={{ marginInlineEnd: 0 }}>
              Lead source: {config.leadSourceName ?? 'Facebook Form'}
            </Tag>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {config.lastVerifiedAt
                ? `Last verified ${formatDateTime(config.lastVerifiedAt)}`
                : 'Page access token not verified yet'}
            </Typography.Text>
          </Flex>
        </Flex>
      </Card>

      <Card
        title={
          <Flex align="center" gap={8}>
            <LinkOutlined />
            <span>Webhook endpoint</span>
          </Flex>
        }
      >
        <Flex vertical gap={14}>
          <Alert
            type={config.isActive ? 'success' : 'warning'}
            showIcon
            message={
              config.isActive
                ? 'Facebook lead ingestion is enabled for this tenant'
                : 'Facebook lead ingestion is paused — incoming events are rejected'
            }
            description="Configure this URL and Verify Token in the Meta app Webhooks settings, then subscribe the Page to the leadgen field."
          />

          <Flex gap={16} wrap>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>Webhook URL</Typography.Text>
              <div
                style={{
                  padding: '8px 12px',
                  border: '1px solid var(--sial-border)',
                  borderRadius: 8,
                  background: 'var(--sial-canvas)',
                }}
              >
                <Typography.Text
                  code
                  copyable={{ text: webhookUrl, tooltips: ['Copy webhook URL', 'Copied'] }}
                  style={{ wordBreak: 'break-all' }}
                >
                  {webhookUrl}
                </Typography.Text>
              </div>
            </Flex>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 240 }}>
              <Typography.Text strong>Verify token</Typography.Text>
              <div
                style={{
                  padding: '8px 12px',
                  border: '1px solid var(--sial-border)',
                  borderRadius: 8,
                  background: 'var(--sial-canvas)',
                }}
              >
                <Typography.Text
                  code
                  copyable={{ text: config.verifyToken, tooltips: ['Copy verify token', 'Copied'] }}
                  style={{ wordBreak: 'break-all' }}
                >
                  {config.verifyToken}
                </Typography.Text>
              </div>
            </Flex>
          </Flex>
        </Flex>
      </Card>
    </Flex>
  )
}
