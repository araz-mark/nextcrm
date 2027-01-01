import { DeleteOutlined, PictureOutlined, SaveOutlined, UploadOutlined } from '@ant-design/icons'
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
  Upload,
} from 'antd'
import { useEffect, useState } from 'react'
import {
  useCompanyProfile,
  useUpdateCompanyProfile,
  useUploadCompanyLogo,
} from '@/features/company-profile/hooks'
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

const LOGO_ACCEPT = '.jpg,.jpeg,.png,.gif,.webp'
const ALLOWED_LOGO_EXTENSIONS = ['jpg', 'jpeg', 'png', 'gif', 'webp']
const MAX_LOGO_SIZE_BYTES = 10 * 1024 * 1024

interface CompanyProfileFormValues {
  name: string
  legalName?: string
  email: string
  phone?: string
  website?: string
  address?: string
  defaultCurrency: CompanyCurrency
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
  const uploadLogoMutation = useUploadCompanyLogo()

  const [uploadingLogo, setUploadingLogo] = useState(false)
  const [removingLogo, setRemovingLogo] = useState(false)

  const profile = profileQuery.data
  const logoPreview = profile?.logoUrl ?? ''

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
      termsAndConditions: profile.termsAndConditions ?? '',
    })
  }, [profile, form])

  const handleLogoUpload = async (file: File) => {
    const extension = file.name.includes('.')
      ? (file.name.split('.').pop() ?? '').toLowerCase()
      : ''
    if (!ALLOWED_LOGO_EXTENSIONS.includes(extension)) {
      message.error('Unsupported image type. Use JPG, PNG, GIF or WebP.')
      return
    }
    if (file.size > MAX_LOGO_SIZE_BYTES) {
      message.error('Logo must be 10 MB or smaller.')
      return
    }
    setUploadingLogo(true)
    try {
      await uploadLogoMutation.mutateAsync(file)
      message.success('Company logo uploaded')
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setUploadingLogo(false)
    }
  }

  const handleRemoveLogo = async () => {
    setRemovingLogo(true)
    try {
      await updateMutation.mutateAsync({ logoUrl: null })
      message.success('Company logo removed')
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setRemovingLogo(false)
    }
  }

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
                extra="PNG, JPG, GIF or WebP up to 10 MB. Uploaded once and shown on every invoice and proposal."
              >
                <Flex gap={16} align="center" wrap>
                  <Flex
                    align="center"
                    justify="center"
                    style={{
                      width: 180,
                      height: 80,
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
                  {canManage ? (
                    <Flex vertical gap={8} align="flex-start">
                      <Flex gap={8} wrap>
                        <Upload
                          accept={LOGO_ACCEPT}
                          showUploadList={false}
                          disabled={uploadingLogo || removingLogo}
                          beforeUpload={(file) => {
                            void handleLogoUpload(file)
                            return false
                          }}
                        >
                          <Button icon={<UploadOutlined />} loading={uploadingLogo}>
                            {logoPreview ? 'Replace logo' : 'Upload logo'}
                          </Button>
                        </Upload>
                        {logoPreview ? (
                          <Button
                            danger
                            icon={<DeleteOutlined />}
                            loading={removingLogo}
                            disabled={uploadingLogo}
                            onClick={() => void handleRemoveLogo()}
                          >
                            Remove
                          </Button>
                        ) : null}
                      </Flex>
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                        Changes to the logo are saved immediately.
                      </Typography.Text>
                    </Flex>
                  ) : null}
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
