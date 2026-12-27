import { MinusCircleOutlined, PlusOutlined, SyncOutlined } from '@ant-design/icons'
import { App as AntApp, Button, Form, Input, Select, Space, Switch, Typography } from 'antd'
import { useState } from 'react'
import { FormDrawer } from '@/components/ui/FormDrawer'
import { useWhatsAppTemplates } from '@/features/integrations/hooks'
import type { LeadSource } from '@/features/sources/types'
import type {
  ElevenLabsChannel,
  ElevenLabsChannelType,
  OutreachParamField,
  WhatsAppTemplate,
} from '@/features/integrations/types'
import { getErrorMessage } from '@/lib/api/errors'

/** Form shape shared by the create and edit drawers. */
export interface ChannelFormValues {
  channel: ElevenLabsChannelType
  agentId: string
  phoneNumberId?: string
  label?: string
  leadSourceId?: string
  botEnabled?: boolean
  isActive?: boolean
  outreachEnabled?: boolean
  outreachTemplateName?: string
  outreachTemplateLanguage?: string
  outreachTemplateParams?: { field: OutreachParamField; parameterName?: string }[]
  outreachSourceIds?: string[]
}

const OUTREACH_FIELD_OPTIONS: { value: OutreachParamField; label: string }[] = [
  { value: 'name', label: 'Lead name' },
  { value: 'first_name', label: 'First name' },
  { value: 'phone', label: 'Phone' },
  { value: 'email', label: 'Email' },
  { value: 'city', label: 'City' },
  { value: 'source', label: 'Lead source' },
]

interface ChannelFormDrawerProps {
  open: boolean
  mode: 'create' | 'edit'
  channel?: ElevenLabsChannel | null
  sources: LeadSource[]
  submitting?: boolean
  onClose: () => void
  onSubmit: (values: ChannelFormValues) => Promise<void> | void
}

/**
 * Loads the WABA's approved templates and fills the outreach fields on pick:
 * name, language and one parameter row per body placeholder (named templates
 * keep their parameter names; positional templates get blank ones).
 */
function OutreachTemplatePicker() {
  const { message } = AntApp.useApp()
  const form = Form.useFormInstance<ChannelFormValues>()
  const templatesMutation = useWhatsAppTemplates()
  const [templates, setTemplates] = useState<WhatsAppTemplate[]>([])
  const [selectedKey, setSelectedKey] = useState<string | undefined>()

  const handleLoad = async () => {
    try {
      const loaded = await templatesMutation.mutateAsync()
      setTemplates(loaded)
      if (loaded.length === 0) {
        message.info('No approved templates found in this WhatsApp account yet')
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handlePick = (key: string) => {
    setSelectedKey(key)
    const template = templates.find((item) => `${item.name}::${item.language}` === key)
    if (!template) {
      return
    }
    const params =
      template.parameterNames.length > 0
        ? template.parameterNames.map((parameterName) => ({
            field: 'name' as OutreachParamField,
            parameterName,
          }))
        : Array.from({ length: template.parameterCount }, () => ({
            field: 'name' as OutreachParamField,
          }))
    form.setFieldsValue({
      outreachTemplateName: template.name,
      outreachTemplateLanguage: template.language,
      outreachTemplateParams: params,
    })
  }

  const selected = templates.find(
    (item) => `${item.name}::${item.language}` === selectedKey,
  )

  return (
    <Form.Item
      label="Pick from Meta"
      extra="Loads approved templates from your WhatsApp Business account (configure template sync in Settings → Bot)."
    >
      <Space direction="vertical" size={8} style={{ width: '100%' }}>
        <Space.Compact style={{ width: '100%' }}>
          <Select
            style={{ flex: 1 }}
            placeholder={
              templates.length > 0 ? 'Select an approved template' : 'Load templates first'
            }
            value={selectedKey}
            onChange={handlePick}
            disabled={templates.length === 0}
            showSearch
            optionFilterProp="label"
            options={templates.map((template) => ({
              value: `${template.name}::${template.language}`,
              label: `${template.name} (${template.language})`,
            }))}
          />
          <Button
            icon={<SyncOutlined />}
            loading={templatesMutation.isPending}
            onClick={() => void handleLoad()}
          >
            Load
          </Button>
        </Space.Compact>
        {selected?.bodyText ? (
          <Typography.Text
            type="secondary"
            style={{ fontSize: 12, whiteSpace: 'pre-wrap' }}
          >
            {selected.bodyText}
          </Typography.Text>
        ) : null}
      </Space>
    </Form.Item>
  )
}

/** Create/edit drawer for a bot agent → CRM channel mapping. */
export function ChannelFormDrawer({
  open,
  mode,
  channel,
  sources,
  submitting = false,
  onClose,
  onSubmit,
}: ChannelFormDrawerProps) {
  const isCreate = mode === 'create'

  const initialValues: Partial<ChannelFormValues> = channel
    ? {
        channel: channel.channel,
        agentId: channel.agentId,
        phoneNumberId: channel.phoneNumberId ?? undefined,
        label: channel.label ?? undefined,
        leadSourceId: channel.leadSourceId ?? undefined,
        botEnabled: channel.botEnabled,
        isActive: channel.isActive,
        outreachEnabled: channel.outreachEnabled,
        outreachTemplateName: channel.outreachTemplateName ?? undefined,
        outreachTemplateLanguage: channel.outreachTemplateLanguage ?? undefined,
        outreachTemplateParams: channel.outreachTemplateParams.map((param) => ({
          field: param.field,
          parameterName: param.parameterName ?? undefined,
        })),
        outreachSourceIds: channel.outreachSourceIds,
      }
    : {
        channel: 'whatsapp',
        botEnabled: true,
        isActive: true,
        outreachEnabled: false,
        outreachTemplateLanguage: 'en',
        outreachTemplateParams: [],
        outreachSourceIds: [],
      }

  return (
    <FormDrawer<ChannelFormValues>
      open={open}
      title={isCreate ? 'New channel' : 'Edit channel'}
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={onSubmit}
      submitText={isCreate ? 'Add channel' : 'Save changes'}
      width={480}
    >
      <Form.Item
        name="channel"
        label="Channel"
        rules={[{ required: true, message: 'Choose a channel' }]}
        extra={
          isCreate
            ? 'WhatsApp chats are logged as WhatsApp leads; widget chats as Website leads.'
            : 'The channel type cannot be changed after creation.'
        }
      >
        <Select
          disabled={!isCreate}
          options={[
            { value: 'whatsapp', label: 'WhatsApp' },
            { value: 'website', label: 'Website widget' },
          ]}
        />
      </Form.Item>

      <Form.Item
        name="agentId"
        label="Agent ID"
        rules={[
          { required: true, whitespace: true, message: 'Enter the agent ID' },
          { max: 120, message: 'Keep the agent ID under 120 characters' },
        ]}
      >
        <Input placeholder="agent_01…" autoComplete="off" />
      </Form.Item>

      <Form.Item noStyle shouldUpdate={(prev, cur) => prev.channel !== cur.channel}>
        {({ getFieldValue }) => {
          const channelType = getFieldValue('channel') as ElevenLabsChannelType
          if (channelType !== 'whatsapp') {
            return (
              <Form.Item
                name="botEnabled"
                label="Bot replies"
                valuePropName="checked"
                extra="Website widget replies are managed in the bot dashboard and cannot be toggled from the CRM."
              >
                <Switch disabled checked={false} />
              </Form.Item>
            )
          }
          return (
            <>
              <Form.Item
                name="phoneNumberId"
                label="WhatsApp phone number ID"
                dependencies={['channel']}
                rules={[
                  ({ getFieldValue: readField }) => ({
                    validator(_rule, value?: string) {
                      if (readField('channel') !== 'whatsapp') {
                        return Promise.resolve()
                      }
                      if (typeof value !== 'string' || value.trim() === '') {
                        return Promise.reject(
                          new Error('Phone number ID is required for WhatsApp'),
                        )
                      }
                      if (value.trim().length > 120) {
                        return Promise.reject(
                          new Error('Keep the phone number ID under 120 characters'),
                        )
                      }
                      return Promise.resolve()
                    },
                  }),
                ]}
                extra="Found under the connected WhatsApp Business number."
              >
                <Input placeholder="WhatsApp phone number ID" autoComplete="off" />
              </Form.Item>

              <Form.Item
                name="botEnabled"
                label="Bot replies"
                valuePropName="checked"
                extra="Turn off to pause the bot's replies on this WhatsApp number."
              >
                <Switch />
              </Form.Item>

              <Form.Item
                name="outreachEnabled"
                label="Auto outreach"
                valuePropName="checked"
                extra="Send the approved WhatsApp template to new leads created outside chat (Facebook form, website form, manual entry). The bot takes over when the lead replies."
              >
                <Switch />
              </Form.Item>

              <Form.Item
                noStyle
                shouldUpdate={(prev, cur) => prev.outreachEnabled !== cur.outreachEnabled}
              >
                {({ getFieldValue: readField }) =>
                  readField('outreachEnabled') ? (
                    <>
                      <OutreachTemplatePicker />

                      <Form.Item
                        name="outreachTemplateName"
                        label="Approved template name"
                        rules={[
                          { required: true, whitespace: true, message: 'Enter the approved template name' },
                          { max: 200, message: 'Keep the template name under 200 characters' },
                        ]}
                        extra="Exactly as approved in Meta WhatsApp Manager."
                      >
                        <Input placeholder="e.g. lead_welcome" autoComplete="off" />
                      </Form.Item>

                      <Form.Item
                        name="outreachTemplateLanguage"
                        label="Template language"
                        rules={[
                          { required: true, whitespace: true, message: 'Enter the approved language code' },
                          { max: 20, message: 'Keep the language code under 20 characters' },
                        ]}
                        extra="Approved language version, e.g. en or en_US."
                      >
                        <Input placeholder="en" autoComplete="off" />
                      </Form.Item>

                      <Form.Item
                        label="Template parameters"
                        extra="One row per body placeholder, in template order. Leave the parameter name blank for positional {{1}}, {{2}} templates."
                      >
                        <Form.List name="outreachTemplateParams">
                          {(fields, { add, remove }) => (
                            <Space direction="vertical" size={8} style={{ width: '100%' }}>
                              {fields.map(({ key, name, ...restField }) => (
                                <Space key={key} align="baseline" style={{ width: '100%' }}>
                                  <Form.Item
                                    {...restField}
                                    name={[name, 'parameterName']}
                                    style={{ marginBottom: 0 }}
                                    rules={[
                                      { max: 120, message: 'Keep the parameter name under 120 characters' },
                                    ]}
                                  >
                                    <Input
                                      placeholder="Parameter name (optional)"
                                      style={{ width: 170 }}
                                      autoComplete="off"
                                    />
                                  </Form.Item>
                                  <Form.Item
                                    {...restField}
                                    name={[name, 'field']}
                                    style={{ marginBottom: 0 }}
                                    rules={[{ required: true, message: 'Pick a lead field' }]}
                                  >
                                    <Select
                                      placeholder="Lead field"
                                      style={{ width: 150 }}
                                      options={OUTREACH_FIELD_OPTIONS}
                                    />
                                  </Form.Item>
                                  <Button
                                    type="text"
                                    danger
                                    icon={<MinusCircleOutlined />}
                                    onClick={() => remove(name)}
                                    aria-label="Remove parameter"
                                  />
                                </Space>
                              ))}
                              <Button
                                type="dashed"
                                icon={<PlusOutlined />}
                                onClick={() => add({ field: 'name' })}
                                block
                              >
                                Add parameter
                              </Button>
                              {fields.length === 0 ? (
                                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                  No parameters — the template is sent as-is.
                                </Typography.Text>
                              ) : null}
                            </Space>
                          )}
                        </Form.List>
                      </Form.Item>

                      <Form.Item
                        name="outreachSourceIds"
                        label="Outreach sources"
                        extra="Leave empty to message every non-chat lead source. WhatsApp and web widget sources are always excluded."
                      >
                        <Select
                          mode="multiple"
                          allowClear
                          placeholder="All non-chat sources"
                          optionFilterProp="label"
                          options={sources.map((source) => ({
                            value: source.id,
                            label: source.name,
                          }))}
                        />
                      </Form.Item>
                    </>
                  ) : null
                }
              </Form.Item>
            </>
          )
        }}
      </Form.Item>

      <Form.Item
        name="label"
        label="Label"
        rules={[{ max: 120, message: 'Keep the label under 120 characters' }]}
      >
        <Input placeholder="e.g. Sales WhatsApp number" />
      </Form.Item>

      <Form.Item
        name="leadSourceId"
        label="Lead source"
        extra="Leave empty to use the automatic WhatsApp / Website source."
      >
        <Select
          allowClear
          placeholder="Automatic (WhatsApp / Website)"
          options={sources.map((source) => ({ value: source.id, label: source.name }))}
        />
      </Form.Item>

      <Form.Item name="isActive" label="Mapping active" valuePropName="checked">
        <Switch />
      </Form.Item>
    </FormDrawer>
  )
}
