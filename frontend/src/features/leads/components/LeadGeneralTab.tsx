import { PhoneOutlined } from '@ant-design/icons'
import {
  Alert,
  Button,
  Col,
  DatePicker,
  Descriptions,
  Flex,
  Form,
  Input,
  Row,
  Select,
  Tooltip,
  Typography,
} from 'antd'
import type { FormInstance } from 'antd'
import { useMemo, useState } from 'react'
import { WhatsAppCallDialer } from '@/features/calls/components/WhatsAppCallDialer'
import { LeadSection } from '@/features/leads/components/LeadSection'
import { LeadTrackingSection } from '@/features/leads/components/LeadTrackingSection'
import { LEAD_ACTIVE_STATUS_OPTIONS, LEAD_PRIORITY_OPTIONS } from '@/features/leads/constants'
import { catalogOptionValue } from '@/features/leads/helpers'
import type {
  LeadAssigneeOption,
  LeadAttribution,
  LeadCatalogItemOption,
  LeadFormOptions,
  LeadFormSeed,
  LeadGeneralValues,
} from '@/features/leads/types'
import { formatDateTime } from '@/lib/utils/format'

interface LeadGeneralTabProps {
  form: FormInstance<LeadGeneralValues>
  initialValues: LeadGeneralValues
  seed: LeadFormSeed
  isEdit: boolean
  attribution: LeadAttribution | null
  /** Tenant-scoped dropdown data from `GET /leads/form-options`. */
  options: LeadFormOptions | undefined
  optionsLoading: boolean
  optionsError: string | null
}

function assigneeLabel(user: LeadAssigneeOption): string {
  return user.name.trim() || user.email
}

function catalogGroupOptions(
  items: LeadCatalogItemOption[],
  itemType: LeadCatalogItemOption['itemType'],
): { value: string; label: string }[] {
  const options: { value: string; label: string }[] = []
  for (const item of items) {
    if (item.itemType !== itemType) {
      continue
    }
    options.push({ value: catalogOptionValue(item.id), label: item.name })
    for (const variant of item.variants) {
      options.push({
        value: catalogOptionValue(item.id, variant.id),
        label: `${item.name} — ${variant.title}`,
      })
    }
  }
  return options
}

/** First tab of the lead drawer: pipeline controls plus the General/Ownership/Lead info/Tracking sections. */
export function LeadGeneralTab({
  form,
  initialValues,
  seed,
  isEdit,
  attribution,
  options,
  optionsLoading,
  optionsError,
}: LeadGeneralTabProps) {
  const watchedOwnerId = Form.useWatch('ownerId', form)
  const watchedStatus = Form.useWatch('activeStatus', form)
  const watchedName = Form.useWatch('name', form)
  const watchedPhone = Form.useWatch('phone', form)
  const ownerId = watchedOwnerId ?? initialValues.ownerId
  const activeStatus = watchedStatus ?? initialValues.activeStatus
  const [dialerOpen, setDialerOpen] = useState(false)
  const callPhone = (watchedPhone ?? '').trim()
  const callContactName = (watchedName ?? initialValues.name ?? '').trim()

  const stageOptions = useMemo(
    () => (options?.stages ?? []).map((stage) => ({ value: stage.id, label: stage.name })),
    [options],
  )
  const sourceOptions = useMemo(
    () => (options?.sources ?? []).map((source) => ({ value: source.id, label: source.name })),
    [options],
  )
  const tagOptions = useMemo(
    () => (options?.tags ?? []).map((tag) => ({ value: tag.id, label: tag.name })),
    [options],
  )
  const assigneeOptions = useMemo(
    () => (options?.users ?? []).map((user) => ({ value: user.id, label: assigneeLabel(user) })),
    [options],
  )
  const followerOptions = useMemo(
    () => assigneeOptions.filter((option) => option.value !== ownerId),
    [assigneeOptions, ownerId],
  )
  const catalogOptions = useMemo(() => {
    const items = options?.catalogItems ?? []
    return [
      { label: 'Services', options: catalogGroupOptions(items, 'service') },
      { label: 'Products', options: catalogGroupOptions(items, 'product') },
    ].filter((group) => group.options.length > 0)
  }, [options])

  const metaItems = [
    {
      key: 'createdAt',
      label: 'Created at',
      children: seed.createdAt ? formatDateTime(seed.createdAt) : '—',
    },
    {
      key: 'updatedAt',
      label: 'Last updated',
      children: seed.updatedAt ? formatDateTime(seed.updatedAt) : '—',
    },
    ...(seed.wonAt
      ? [{ key: 'wonAt', label: 'Won at', children: formatDateTime(seed.wonAt) }]
      : []),
    ...(seed.closedAt
      ? [{ key: 'closedAt', label: 'Closed at', children: formatDateTime(seed.closedAt) }]
      : []),
  ]

  return (
    <>
      <Flex vertical gap={20}>
        {optionsError ? <Alert type="error" showIcon message={optionsError} /> : null}

        <div>
          <Row gutter={[16, 0]}>
            <Col xs={24} sm={12} md={6}>
              <Form.Item name="stageId" label="Stage">
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="Select stage"
                  loading={optionsLoading}
                  options={stageOptions}
                />
              </Form.Item>
            </Col>
            <Col xs={24} sm={12} md={6}>
              <Form.Item name="sourceId" label="Source">
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="Select source"
                  loading={optionsLoading}
                  options={sourceOptions}
                />
              </Form.Item>
            </Col>
            <Col xs={24} sm={12} md={6}>
              <Form.Item
                name="priority"
                label="Priority"
                rules={[{ required: true, message: 'Priority is required' }]}
              >
                <Select options={LEAD_PRIORITY_OPTIONS} />
              </Form.Item>
            </Col>
            <Col xs={24} sm={12} md={6}>
              <Form.Item
                name="activeStatus"
                label="Open status"
                rules={[{ required: true, message: 'Status is required' }]}
              >
                <Select options={LEAD_ACTIVE_STATUS_OPTIONS} />
              </Form.Item>
            </Col>
          </Row>

          {activeStatus === 'closed' ? (
            <Typography.Text
              type="secondary"
              style={{ display: 'block', fontSize: 12, marginTop: -12, marginBottom: 16 }}
            >
              Moving the status back to Open reopens this lead and clears its closed timestamp.
            </Typography.Text>
          ) : null}

          <Row gutter={[16, 0]}>
            <Col xs={24} sm={10}>
              <Form.Item name="followupAt" label="Follow-up">
                <DatePicker
                  showTime={{ format: 'HH:mm' }}
                  format="DD MMM YYYY, HH:mm"
                  placeholder="Select date & time"
                  style={{ width: '100%' }}
                />
              </Form.Item>
            </Col>
            <Col xs={24} sm={14}>
              <Form.Item name="tagIds" label="Tags">
                <Select
                  mode="multiple"
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="Add a tag and press enter"
                  loading={optionsLoading}
                  options={tagOptions}
                />
              </Form.Item>
            </Col>
          </Row>
        </div>

        <LeadSection title="Meeting">
          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
            No meeting booked through the website yet.
          </Typography.Text>
        </LeadSection>

        <LeadSection title="General">
          <Row gutter={[16, 0]}>
            <Col xs={24} sm={12}>
              <Form.Item
                name="name"
                label="Name"
                rules={[
                  { required: true, whitespace: true, message: 'Lead name is required' },
                  { max: 200, message: 'Name must be 200 characters or fewer' },
                ]}
              >
                <Input maxLength={200} placeholder="e.g. Jonathan Hollow" />
              </Form.Item>
            </Col>
            <Col xs={24} sm={12}>
              <Form.Item
                name="email"
                label="Email"
                rules={[
                  { type: 'email', message: 'Enter a valid email address' },
                  { max: 255, message: 'Email must be 255 characters or fewer' },
                ]}
              >
                <Input maxLength={255} placeholder="name@example.com" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={[16, 0]}>
            <Col xs={24} sm={12}>
              <Form.Item
                name="phone"
                label="Phone"
                rules={[{ max: 50, message: 'Phone must be 50 characters or fewer' }]}
              >
                <Input
                  maxLength={50}
                  placeholder="+44 7700 900123"
                  suffix={
                    <Tooltip
                      title={callPhone ? 'Start WhatsApp call' : 'Add a phone number to call'}
                    >
                      <Button
                        type="text"
                        size="small"
                        icon={<PhoneOutlined />}
                        disabled={!callPhone}
                        onClick={() => setDialerOpen(true)}
                        aria-label="Call lead via WhatsApp"
                        style={{ marginInlineEnd: -7 }}
                      />
                    </Tooltip>
                  }
                />
              </Form.Item>
            </Col>
            <Col xs={24} sm={12}>
              <Form.Item
                name="city"
                label="City"
                rules={[{ max: 120, message: 'City must be 120 characters or fewer' }]}
              >
                <Input maxLength={120} placeholder="e.g. Axminster" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="address" label="Address">
            <Input placeholder="Street, town, postcode" />
          </Form.Item>
          <Form.Item name="initialNotes" label="Initial notes">
            <Input.TextArea
              rows={3}
              placeholder="Message from the enquiry or anything worth noting at intake"
            />
          </Form.Item>
        </LeadSection>

        <LeadSection title="Ownership">
          <Row gutter={[16, 0]}>
            <Col xs={24} sm={12}>
              <Form.Item name="ownerId" label="Owner">
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="Unassigned"
                  loading={optionsLoading}
                  options={assigneeOptions}
                />
              </Form.Item>
            </Col>
            <Col xs={24} sm={12}>
              <Form.Item name="followerIds" label="Followers">
                <Select
                  mode="multiple"
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="No followers"
                  loading={optionsLoading}
                  options={followerOptions}
                />
              </Form.Item>
            </Col>
          </Row>
        </LeadSection>

        <LeadSection title="Lead info">
          <Form.Item name="catalogSelections" label="Products & services">
            <Select
              mode="multiple"
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder="Select products or services"
              loading={optionsLoading}
              options={catalogOptions}
            />
          </Form.Item>
          {isEdit ? (
            <Descriptions size="small" column={{ xs: 1, sm: 2 }} colon={false} items={metaItems} />
          ) : null}
        </LeadSection>

        <LeadTrackingSection attribution={attribution} />
      </Flex>
      <WhatsAppCallDialer
        open={dialerOpen}
        contactName={callContactName}
        phone={callPhone}
        onClose={() => setDialerOpen(false)}
      />
    </>
  )
}
