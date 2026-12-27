import {
  CloudSyncOutlined,
  DeleteOutlined,
  EditOutlined,
  LinkOutlined,
  PlusOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  Card,
  Flex,
  Input,
  Space,
  Spin,
  Switch,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { env } from '@/config/env'
import { ChannelTag } from '@/features/inbox/components/ChannelTag'
import { ChannelFormDrawer } from '@/features/integrations/components/ChannelFormDrawer'
import type { ChannelFormValues } from '@/features/integrations/components/ChannelFormDrawer'
import {
  useCreateElevenLabsChannel,
  useDeleteElevenLabsChannel,
  useElevenLabsConfig,
  useUpdateElevenLabsChannel,
  useUpdateElevenLabsConfig,
  useVerifyElevenLabs,
} from '@/features/integrations/hooks'
import type { ElevenLabsChannel } from '@/features/integrations/types'
import { useSources } from '@/features/sources/hooks'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDateTime } from '@/lib/utils/format'

type Columns<T> = NonNullable<TableProps<T>['columns']>

function buildWebhookUrl(webhookPath: string): string {
  const base = env.apiBaseUrl.replace(/\/+$/, '')
  const root = base.replace(/\/api(\/v1)?$/i, '')
  const path = webhookPath.startsWith('/') ? webhookPath : `/${webhookPath}`
  return root ? `${root}${path}` : path
}

/**
 * Tenant bot settings: write-only credentials, webhook setup,
 * channel mappings and the WhatsApp bot pause switch. Admin-only.
 */
export function ElevenLabsPanel() {
  const { message } = AntApp.useApp()
  const configQuery = useElevenLabsConfig()
  const sourcesQuery = useSources()
  const updateConfigMutation = useUpdateElevenLabsConfig()
  const verifyMutation = useVerifyElevenLabs()
  const createChannelMutation = useCreateElevenLabsChannel()
  const updateChannelMutation = useUpdateElevenLabsChannel()
  const deleteChannelMutation = useDeleteElevenLabsChannel()

  const [apiKeyInput, setApiKeyInput] = useState('')
  const [webhookSecretInput, setWebhookSecretInput] = useState('')
  const [wabaIdInput, setWabaIdInput] = useState('')
  const [metaTokenInput, setMetaTokenInput] = useState('')
  const [togglingActive, setTogglingActive] = useState(false)
  const [togglingChannelId, setTogglingChannelId] = useState<string | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editingChannel, setEditingChannel] = useState<ElevenLabsChannel | null>(null)

  const config = configQuery.data
  const sources = sourcesQuery.data ?? []

  if (configQuery.isError && !config) {
    return (
      <Alert
        type="error"
        showIcon
        message="Could not load bot settings"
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
        <Spin tip="Loading bot settings…" />
      </Flex>
    )
  }

  const webhookUrl = buildWebhookUrl(config.webhookPath)
  const hasNewCredentials = apiKeyInput.trim() !== '' || webhookSecretInput.trim() !== ''

  const handleSaveCredentials = async () => {
    const apiKey = apiKeyInput.trim()
    const webhookSecret = webhookSecretInput.trim()
    if (!apiKey && !webhookSecret) {
      return
    }
    try {
      await updateConfigMutation.mutateAsync({
        ...(apiKey ? { apiKey } : {}),
        ...(webhookSecret ? { webhookSecret } : {}),
      })
      setApiKeyInput('')
      setWebhookSecretInput('')
      message.success('Credentials saved')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleToggleActive = async (checked: boolean) => {
    setTogglingActive(true)
    try {
      await updateConfigMutation.mutateAsync({ isActive: checked })
      message.success(checked ? 'Webhook ingestion enabled' : 'Webhook ingestion paused')
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setTogglingActive(false)
    }
  }

  const handleVerify = async () => {
    try {
      await verifyMutation.mutateAsync()
      message.success('API key verified')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const hasNewMetaFields = wabaIdInput.trim() !== '' || metaTokenInput.trim() !== ''

  const handleSaveMetaSync = async () => {
    const metaWabaId = wabaIdInput.trim()
    const metaAccessToken = metaTokenInput.trim()
    if (!metaWabaId && !metaAccessToken) {
      return
    }
    try {
      await updateConfigMutation.mutateAsync({
        ...(metaWabaId ? { metaWabaId } : {}),
        ...(metaAccessToken ? { metaAccessToken } : {}),
      })
      setWabaIdInput('')
      setMetaTokenInput('')
      message.success('Template sync settings saved')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const openCreateChannel = () => {
    setEditingChannel(null)
    setDrawerOpen(true)
  }

  const openEditChannel = (channel: ElevenLabsChannel) => {
    setEditingChannel(channel)
    setDrawerOpen(true)
  }

  const closeDrawer = () => {
    setDrawerOpen(false)
    setEditingChannel(null)
  }

  const handleChannelSubmit = async (values: ChannelFormValues) => {
    const agentId = values.agentId.trim()
    const phoneNumberId =
      values.channel === 'whatsapp' ? values.phoneNumberId?.trim() || null : null
    const label = values.label?.trim() || null
    const leadSourceId = values.leadSourceId || null
    const outreachFields =
      values.channel === 'whatsapp'
        ? {
            outreachEnabled: values.outreachEnabled ?? false,
            outreachTemplateName: values.outreachTemplateName?.trim() || null,
            outreachTemplateLanguage: values.outreachTemplateLanguage?.trim() || null,
            outreachTemplateParams: (values.outreachTemplateParams ?? []).map((param) => ({
              field: param.field,
              ...(param.parameterName?.trim()
                ? { parameterName: param.parameterName.trim() }
                : {}),
            })),
            outreachSourceIds: values.outreachSourceIds ?? [],
          }
        : {}

    try {
      if (editingChannel) {
        await updateChannelMutation.mutateAsync({
          id: editingChannel.id,
          input: {
            agentId,
            phoneNumberId,
            label,
            leadSourceId,
            isActive: values.isActive ?? true,
            ...(values.channel === 'whatsapp'
              ? { botEnabled: values.botEnabled ?? false }
              : {}),
            ...outreachFields,
          },
        })
        message.success('Channel updated')
      } else {
        await createChannelMutation.mutateAsync({
          channel: values.channel,
          agentId,
          phoneNumberId,
          label,
          leadSourceId,
          isActive: values.isActive ?? true,
          ...(values.channel === 'whatsapp'
            ? { botEnabled: values.botEnabled ?? true }
            : {}),
          ...outreachFields,
        })
        message.success('Channel added')
      }
      closeDrawer()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleToggleBot = async (channel: ElevenLabsChannel, enabled: boolean) => {
    setTogglingChannelId(channel.id)
    try {
      await updateChannelMutation.mutateAsync({
        id: channel.id,
        input: { botEnabled: enabled },
      })
      message.success(enabled ? 'Bot replies enabled' : 'Bot replies paused')
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setTogglingChannelId(null)
    }
  }

  const handleDeleteChannel = async (channel: ElevenLabsChannel) => {
    try {
      await deleteChannelMutation.mutateAsync(channel.id)
      message.success('Channel mapping deleted')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<ElevenLabsChannel> = [
    {
      title: 'Channel',
      key: 'channel',
      width: 150,
      render: (_value, record) => (
        <Flex vertical gap={2} align="flex-start">
          <ChannelTag channel={record.channel} />
          {record.label ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {record.label}
            </Typography.Text>
          ) : null}
          {record.channel === 'whatsapp' && record.outreachEnabled ? (
            <Tag color="blue" style={{ marginInlineEnd: 0 }}>
              Auto outreach
            </Tag>
          ) : null}
        </Flex>
      ),
    },
    {
      title: 'Agent ID',
      dataIndex: 'agentId',
      key: 'agentId',
      render: (value: string) => (
        <Typography.Text
          copyable={{ text: value, tooltips: ['Copy agent ID', 'Copied'] }}
          style={{ fontSize: 12 }}
        >
          {value}
        </Typography.Text>
      ),
    },
    {
      title: 'Phone number ID',
      dataIndex: 'phoneNumberId',
      key: 'phoneNumberId',
      width: 190,
      render: (value: string | null) =>
        value ? (
          <Typography.Text
            copyable={{ text: value, tooltips: ['Copy phone number ID', 'Copied'] }}
            style={{ fontSize: 12 }}
          >
            {value}
          </Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Lead source',
      key: 'leadSource',
      width: 170,
      render: (_value, record) =>
        record.leadSourceName ? (
          <Tag style={{ marginInlineEnd: 0 }}>{record.leadSourceName}</Tag>
        ) : (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Auto · {record.channel === 'whatsapp' ? 'WhatsApp' : 'Website'}
          </Typography.Text>
        ),
    },
    {
      title: 'Bot replies',
      key: 'botEnabled',
      width: 120,
      render: (_value, record) =>
        record.channel === 'whatsapp' ? (
          <Switch
            size="small"
            checked={record.botEnabled}
            loading={togglingChannelId === record.id}
            onChange={(checked) => void handleToggleBot(record, checked)}
            aria-label="Toggle bot replies"
          />
        ) : (
          <Tooltip title="Website widget replies are managed in the bot dashboard">
            <Switch
              size="small"
              checked={false}
              disabled
              aria-label="Website bot replies are managed in the bot dashboard"
            />
          </Tooltip>
        ),
    },
    {
      title: 'Status',
      key: 'isActive',
      width: 100,
      render: (_value, record) => (
        <Tag
          color={record.isActive ? 'green' : 'default'}
          style={{ marginInlineEnd: 0 }}
        >
          {record.isActive ? 'Active' : 'Paused'}
        </Tag>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 190,
      align: 'right',
      render: (_value, record) => (
        <Space size={0}>
          <Button type="text" icon={<EditOutlined />} onClick={() => openEditChannel(record)}>
            Edit
          </Button>
          <ConfirmDelete
            title={`Delete "${record.label ?? record.agentId}"?`}
            description="Conversations already imported are kept."
            onConfirm={() => handleDeleteChannel(record)}
          >
            <Button type="text" danger icon={<DeleteOutlined />}>
              Delete
            </Button>
          </ConfirmDelete>
        </Space>
      ),
    },
  ]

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
          <Tooltip title={config.apiKeySet ? undefined : 'Save an API key first'}>
            <Button
              icon={<SafetyCertificateOutlined />}
              loading={verifyMutation.isPending}
              disabled={!config.apiKeySet}
              onClick={() => void handleVerify()}
            >
              Verify key
            </Button>
          </Tooltip>
        }
      >
        <Flex vertical gap={16}>
          <Flex gap={16} wrap>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>API key</Typography.Text>
              <Input.Password
                value={apiKeyInput}
                onChange={(event) => setApiKeyInput(event.target.value)}
                maxLength={512}
                autoComplete="off"
                placeholder={
                  config.apiKeySet
                    ? `Configured (${config.apiKeyHint ?? '••••'}) — enter a new key to replace`
                    : 'Paste the API key'
                }
              />
            </Flex>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>Webhook signing secret</Typography.Text>
              <Input.Password
                value={webhookSecretInput}
                onChange={(event) => setWebhookSecretInput(event.target.value)}
                maxLength={512}
                autoComplete="off"
                placeholder={
                  config.webhookSecretSet
                    ? `Configured (${config.webhookSecretHint ?? '••••'}) — enter a new secret to replace`
                    : 'Paste the HMAC signing secret'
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
                  aria-label="Toggle webhook ingestion"
                />
              </Flex>
              <Button
                type="primary"
                loading={updateConfigMutation.isPending && !togglingActive}
                disabled={!hasNewCredentials}
                onClick={() => void handleSaveCredentials()}
              >
                Save credentials
              </Button>
            </Flex>
          </Flex>

          <Flex align="center" gap={12} wrap>
            <Tag color={config.apiKeySet ? 'green' : 'default'} style={{ marginInlineEnd: 0 }}>
              API key {config.apiKeySet ? config.apiKeyHint ?? 'saved' : 'not set'}
            </Tag>
            <Tag
              color={config.webhookSecretSet ? 'green' : 'default'}
              style={{ marginInlineEnd: 0 }}
            >
              Webhook secret {config.webhookSecretSet ? config.webhookSecretHint ?? 'saved' : 'not set'}
            </Tag>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {config.lastVerifiedAt
                ? `Last verified ${formatDateTime(config.lastVerifiedAt)}`
                : 'API key not verified yet'}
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
                ? 'Webhook ingestion is enabled for this tenant'
                : 'Webhook ingestion is paused — incoming events are rejected'
            }
            description="Configure this URL in the bot (Post-call webhooks) and paste the signing secret above. Only post_call_transcription is ingested."
          />

          <Flex vertical gap={6}>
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

        </Flex>
      </Card>

      <Card
        title={
          <Flex align="center" gap={8}>
            <CloudSyncOutlined />
            <span>Template sync (Meta)</span>
            <Tag
              color={config.metaWabaId && config.metaTokenSet ? 'green' : 'default'}
              style={{ marginInlineStart: 4 }}
            >
              {config.metaWabaId && config.metaTokenSet ? 'Configured' : 'Not configured'}
            </Tag>
          </Flex>
        }
      >
        <Flex vertical gap={16}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Used to load your approved WhatsApp templates in the channel outreach picker.
            The token needs WhatsApp management access on your own WhatsApp Business
            account — the Facebook Leads page token does not qualify.
          </Typography.Text>
          <Flex gap={16} wrap>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>WhatsApp Business Account (WABA) ID</Typography.Text>
              <Input
                value={wabaIdInput}
                onChange={(event) => setWabaIdInput(event.target.value)}
                maxLength={120}
                autoComplete="off"
                placeholder={
                  config.metaWabaId
                    ? `Configured (${config.metaWabaId}) — enter a new ID to replace`
                    : 'Found in Meta Business Settings → WhatsApp Accounts'
                }
              />
            </Flex>
            <Flex vertical gap={6} style={{ flex: 1, minWidth: 280 }}>
              <Typography.Text strong>Meta access token</Typography.Text>
              <Input.Password
                value={metaTokenInput}
                onChange={(event) => setMetaTokenInput(event.target.value)}
                maxLength={512}
                autoComplete="off"
                placeholder={
                  config.metaTokenSet
                    ? `Configured (${config.metaTokenHint ?? '••••'}) — enter a new token to replace`
                    : 'System user token with whatsapp_business_management'
                }
              />
            </Flex>
          </Flex>
          <Flex justify="flex-end">
            <Button
              type="primary"
              loading={updateConfigMutation.isPending && hasNewMetaFields}
              disabled={!hasNewMetaFields}
              onClick={() => void handleSaveMetaSync()}
            >
              Save template sync
            </Button>
          </Flex>
        </Flex>
      </Card>

      <Card
        title={
          <Flex align="center" gap={8}>
            <span>Channels</span>
            <Tag style={{ marginInlineStart: 4 }}>{config.channels.length}</Tag>
          </Flex>
        }
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreateChannel}>
            New channel
          </Button>
        }
      >
        <DataTable<ElevenLabsChannel>
          columns={columns}
          data={config.channels}
          loading={configQuery.isFetching}
          rowKey="id"
          empty={
            <EmptyState
              title="No channel mappings yet"
              description="Map a bot agent (and WhatsApp number) to a CRM channel, or let auto-discovery register it on the first conversation."
              action={
                <Button type="primary" icon={<PlusOutlined />} onClick={openCreateChannel}>
                  New channel
                </Button>
              }
            />
          }
        />
      </Card>

      <ChannelFormDrawer
        open={drawerOpen}
        mode={editingChannel ? 'edit' : 'create'}
        channel={editingChannel}
        sources={sources}
        submitting={createChannelMutation.isPending || updateChannelMutation.isPending}
        onClose={closeDrawer}
        onSubmit={handleChannelSubmit}
      />
    </Flex>
  )
}
