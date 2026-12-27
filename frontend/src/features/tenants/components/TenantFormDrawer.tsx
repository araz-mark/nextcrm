import { Alert, Col, DatePicker, Divider, Flex, Form, Input, Row, Select, Typography } from 'antd'
import type { Dayjs } from 'dayjs'
import { FormDrawer } from '@/components/ui/FormDrawer'
import {
  planOptions,
  subscriptionTypeOptions,
} from '@/features/tenants/planCatalog'
import type {
  SubscriptionPlan,
  SubscriptionType,
  TenantStatus,
} from '@/features/tenants/types'
import { passwordHint, passwordRules } from '@/features/users/passwordPolicy'

const statusOptions: { value: TenantStatus; label: string }[] = [
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
]

/** Form shape shared by the create and edit drawers. */
export interface TenantFormValues {
  name: string
  email: string
  phone?: string
  industry?: string
  subscriptionType: SubscriptionType
  subscriptionPlan: SubscriptionPlan
  subscriptionExpiresAt?: Dayjs
  status?: TenantStatus
  adminName?: string
  adminEmail?: string
  adminPassword?: string
}

interface TenantFormDrawerProps {
  open: boolean
  mode: 'create' | 'edit'
  initialValues?: Partial<TenantFormValues>
  submitting?: boolean
  onClose: () => void
  onSubmit: (values: TenantFormValues) => Promise<void> | void
}

export function TenantFormDrawer({
  open,
  mode,
  initialValues,
  submitting = false,
  onClose,
  onSubmit,
}: TenantFormDrawerProps) {
  const isCreate = mode === 'create'

  return (
    <FormDrawer<TenantFormValues>
      open={open}
      title={isCreate ? 'New tenant' : 'Edit tenant'}
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={onSubmit}
      submitText={isCreate ? 'Create tenant' : 'Save changes'}
      width={560}
    >
      <Row gutter={12}>
        <Col xs={24}>
          <Form.Item
            name="name"
            label="Tenant name"
            rules={[
              { required: true, message: 'Enter the company name' },
              { max: 255, message: 'Keep the name under 255 characters' },
            ]}
          >
            <Input placeholder="e.g. Acme Holdings Ltd" autoFocus />
          </Form.Item>
        </Col>
        <Col xs={24} md={12}>
          <Form.Item
            name="email"
            label="Tenant email"
            rules={[
              { required: true, message: 'Enter the company contact email' },
              { type: 'email', message: 'Enter a valid email address' },
            ]}
          >
            <Input placeholder="contact@company.com" autoComplete="off" />
          </Form.Item>
        </Col>
        <Col xs={24} md={12}>
          <Form.Item
            name="phone"
            label="Phone"
            rules={[{ max: 50, message: 'Keep the phone number under 50 characters' }]}
          >
            <Input placeholder="+44 20 0000 0000" />
          </Form.Item>
        </Col>
        <Col xs={24}>
          <Form.Item
            name="industry"
            label="Industry"
            rules={[{ max: 100, message: 'Keep the industry under 100 characters' }]}
          >
            <Input placeholder="e.g. Accounting, Retail, Healthcare" />
          </Form.Item>
        </Col>
      </Row>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="Plan limits"
        description={
          <Flex vertical gap={2}>
            <Typography.Text type="secondary">
              Basic — up to 1,000 leads, no chatbot or automation workflows.
            </Typography.Text>
            <Typography.Text type="secondary">
              Silver — up to 8,000 leads with chatbot, voice integrations and automation.
            </Typography.Text>
            <Typography.Text type="secondary">
              Premium — highest limits with all integrations and advanced automation.
            </Typography.Text>
          </Flex>
        }
      />

      <Row gutter={12}>
        <Col xs={24} md={12}>
          <Form.Item
            name="subscriptionType"
            label="Subscription type"
            rules={[{ required: true, message: 'Pick a billing cadence' }]}
          >
            <Select options={subscriptionTypeOptions} />
          </Form.Item>
        </Col>
        <Col xs={24} md={12}>
          <Form.Item
            name="subscriptionPlan"
            label="Subscription plan"
            rules={[{ required: true, message: 'Pick a plan' }]}
          >
            <Select options={planOptions} />
          </Form.Item>
        </Col>
        <Col xs={24} md={isCreate ? 24 : 12}>
          <Form.Item
            name="subscriptionExpiresAt"
            label="Subscription expiry"
            extra="Leave empty for an open-ended subscription."
          >
            <DatePicker format="DD MMM YYYY" style={{ width: '100%' }} />
          </Form.Item>
        </Col>
        {isCreate ? null : (
          <Col xs={24} md={12}>
            <Form.Item
              name="status"
              label="Status"
              rules={[{ required: true, message: 'Pick a status' }]}
            >
              <Select options={statusOptions} />
            </Form.Item>
          </Col>
        )}
      </Row>

      {isCreate ? (
        <>
          <Divider plain>Tenant admin account</Divider>
          <Row gutter={12}>
            <Col xs={24} md={12}>
              <Form.Item
                name="adminName"
                label="Admin full name"
                rules={[{ max: 150, message: 'Keep the name under 150 characters' }]}
              >
                <Input placeholder="e.g. Sana Malik" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="adminEmail"
                label="Admin email"
                extra="Defaults to the tenant email when left empty."
                rules={[{ type: 'email', message: 'Enter a valid email address' }]}
              >
                <Input placeholder="admin@company.com" autoComplete="off" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item
            name="adminPassword"
            label="Temporary password"
            extra={`${passwordHint} Share it with the tenant admin directly — they can change it from their profile after signing in.`}
            rules={passwordRules}
          >
            <Input.Password placeholder="At least 8 characters" autoComplete="new-password" />
          </Form.Item>
        </>
      ) : null}
    </FormDrawer>
  )
}
