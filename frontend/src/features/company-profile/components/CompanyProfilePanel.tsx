import { PictureOutlined, SaveOutlined } from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  Card,
  Col,
  Flex,
  Form,
  Input,
  Row,
  Select,
  Spin,
  Tag,
  Typography,
} from 'antd'
import { useEffect } from 'react'
import { useCompanyProfile, useUpdateCompanyProfile } from '@/features/company-profile/hooks'
import type { CompanyCurrency } from '@/features/company-profile/types'
import { PlanTag } from '@/features/tenants/components/PlanTag'
import { subscriptionTypeLabels } from '@/features/tenants/planCatalog'
import type { SubscriptionType } from '@/features/tenants/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useAuthStore } from '@/store/authStore'

const CURRENCY_OPTIONS: { value: CompanyCurrency; label: string }[] = [
  { value: 'PKR', label: 'PKR — Pakistani Rupee' },
  { value: 'USD', label: 'USD — US Dollar' },
  { value: 'GBP', label: 'GBP — British Pound' },
  { value: 'SAR', label: 'SAR — Saudi Riyal' },
  { value: 'AED', label: 'AED — UAE Dirham' },
]

interface CompanyProfileFormValues {
  name: string
  legalName?: string
  email: string
  phone?: string
  website?: string
  address?: string
  defaultCurrency: CompanyCurrency
  logoUrl?: string
  termsAndConditions?: string
}

function titleCase(value: string): string {
  return value ? value.charAt(0).toUpperCase() + value.slice(1) : value
}

function toNullable(value: string | undefined): string | null {
  const trimmed = (value ?? '').trim()
  return trimmed === '' ? null : trimmed
}

/**
 * Company Profile tab in Settings. Holds the tenant's identity block printed
 * on invoices and proposals; every tenant member can view it, only tenant
 * admins can save changes.
 */
export function CompanyProfilePanel() {
  const { message } = AntApp.useApp()
  const currentUser = useAuthStore((state) => state.user)
  const canManage = currentUser?.role === 'admin'

  const [form] = Form.useForm<CompanyProfileFormValues>()
  const profileQuery = useCompanyProfile()
  const updateMutation = useUpdateCompanyProfile()

  const profile = profileQuery.data
  const logoPreview = (Form.useWatch('logoUrl', form) ?? '').trim()

  useEffect(() => {
    if (!profile) {
      return
    }
    form.setFieldsValue({
      name: profile.name,
      legalName: profile.legalName ?? '',
      email: profile.email,
      phone: profile.phone ?? '',
      website: profile.website ?? '',
      address: profile.address ?? '',
      defaultCurrency: profile.defaultCurrency,
      logoUrl: profile.logoUrl ?? '',
      termsAndConditions: profile.termsAndConditions ?? '',
    })
  }, [profile, form])

  const handleFinish = async (values: CompanyProfileFormValues) => {
    try {
      await updateMutation.mutateAsync({
        name: values.name.trim(),
        email: values.email.trim().toLowerCase(),
        phone: toNullable(values.phone),
        legalName: toNullable(values.legalName),
        address: toNullable(values.address),
        website: toNullable(values.website),
        defaultCurrency: values.defaultCurrency,
        logoUrl: toNullable(values.logoUrl),
        termsAndConditions: toNullable(values.termsAndConditions),
      })
      message.success('Company profile saved')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  if (profileQuery.isError && !profile) {
    return (
      <Alert
        type="error"
        showIcon
        message="Could not load the company profile"
        description={getErrorMessage(profileQuery.error)}
        action={
          <Button size="small" onClick={() => void profileQuery.refetch()}>
            Retry
          </Button>
        }
      />
    )
  }

  if (!profile) {
    return (
      <Flex align="center" justify="center" style={{ minHeight: 240 }}>
        <Spin tip="Loading company profile…" />
      </Flex>
    )
  }

  return (
    <Flex vertical gap={16}>
      <Alert
        type="info"
        showIcon
        message="Company details for invoices and proposals"
        description="These details appear at the top of every invoice and proposal — logo, company name, contact details, address and terms & conditions."
      />

      {profileQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(profileQuery.error)} />
      ) : null}

      <Flex gap={8} wrap align="center">
        <Typography.Text type="secondary">Subscription</Typography.Text>
        <PlanTag plan={profile.subscriptionPlan} />
        <Tag>
          {subscriptionTypeLabels[profile.subscriptionType as SubscriptionType] ??
            titleCase(profile.subscriptionType)}
        </Tag>
        <Tag color={profile.status === 'active' ? 'green' : 'default'}>
          {titleCase(profile.status)}
        </Tag>
      </Flex>

      <Form<CompanyProfileFormValues>
        form={form}
        layout="vertical"
        disabled={!canManage}
        requiredMark={false}
        onFinish={(values) => void handleFinish(values)}
      >
        <Card title="Company details">
          <Row gutter={16}>
            <Col xs={24}>
              <Form.Item
                label="Company logo"
                extra="Public image URL (PNG, JPG or SVG). Shown at the top of invoices and proposals."
              >
                <Flex gap={16} align="center" wrap>
                  <Flex
                    align="center"
                    justify="center"
                    style={{
                      width: 160,
                      height: 72,
                      padding: 8,
                      border: '1px solid var(--sial-border)',
                      borderRadius: 8,
                      background: 'var(--sial-canvas)',
                      overflow: 'hidden',
                      flexShrink: 0,
                    }}
                  >
                    {logoPreview ? (
                      <img
                        src={logoPreview}
                        alt="Company logo preview"
                        style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain' }}
                      />
                    ) : (
                      <PictureOutlined style={{ fontSize: 24, color: 'var(--sial-text-muted)' }} />
                    )}
                  </Flex>
                  <Form.Item
                    name="logoUrl"
                    noStyle
                    rules={[{ max: 4096, message: 'Keep the logo URL under 4096 characters' }]}
                  >
                    <Input
                      placeholder="https://example.com/logo.png"
                      style={{ minWidth: 280, flex: 1 }}
                      autoComplete="off"
                    />
                  </Form.Item>
                </Flex>
              </Form.Item>
            </Col>

            <Col xs={24} md={12}>
              <Form.Item
                name="name"
                label="Company name"
                rules={[
                  { required: true, whitespace: true, message: 'Enter the company name' },
                  { max: 255, message: 'Keep the name under 255 characters' },
                ]}
              >
                <Input placeholder="e.g. Cool Line Energy" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="legalName"
                label="Legal name"
                rules={[{ max: 255, message: 'Keep the legal name under 255 characters' }]}
              >
                <Input placeholder="e.g. Cool Line Energy LLC" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="email"
                label="Email"
                rules={[
                  { required: true, message: 'Enter the company email' },
                  { type: 'email', message: 'Enter a valid email address' },
                ]}
              >
                <Input placeholder="billing@company.com" autoComplete="off" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="phone"
                label="Phone"
                rules={[{ max: 50, message: 'Keep the phone number under 50 characters' }]}
              >
                <Input placeholder="+92 300 0000000" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="website"
                label="Website"
                rules={[{ max: 2048, message: 'Keep the website under 2048 characters' }]}
              >
                <Input placeholder="https://company.com" autoComplete="off" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="defaultCurrency"
                label="Default currency"
                rules={[{ required: true, message: 'Pick the default currency' }]}
              >
                <Select options={CURRENCY_OPTIONS} />
              </Form.Item>
            </Col>
            <Col xs={24}>
              <Form.Item
                name="address"
                label="Address"
                rules={[{ max: 512, message: 'Keep the address under 512 characters' }]}
              >
                <Input placeholder="Street, area, city, postal code" />
              </Form.Item>
            </Col>
            <Col xs={24}>
              <Form.Item
                name="termsAndConditions"
                label="Terms and conditions"
                extra="Printed in the notes section of invoices and proposals."
                rules={[{ max: 5000, message: 'Keep the terms under 5000 characters' }]}
              >
                <Input.TextArea
                  rows={5}
                  showCount
                  maxLength={5000}
                  placeholder="Payment terms, delivery time, how long the offer stands…"
                />
              </Form.Item>
            </Col>
          </Row>
        </Card>

        {canManage ? (
          <Flex justify="flex-end" style={{ marginTop: 16 }}>
            <Button
              type="primary"
              htmlType="submit"
              icon={<SaveOutlined />}
              loading={updateMutation.isPending}
            >
              Save company profile
            </Button>
          </Flex>
        ) : (
          <Alert
            type="info"
            showIcon
            style={{ marginTop: 16 }}
            message="Only tenant admins can update the company profile."
          />
        )}
      </Form>
    </Flex>
  )
}
