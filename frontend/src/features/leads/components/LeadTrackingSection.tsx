import { DownOutlined, UpOutlined } from '@ant-design/icons'
import { Col, Divider, Flex, Row, Typography } from 'antd'
import { useState } from 'react'
import type { ReactNode } from 'react'
import { formatChangeValue, urlHostname, urlPathname } from '@/features/leads/helpers'
import type { LeadAttribution } from '@/features/leads/types'
import { formatDateTime, formatRelative } from '@/lib/utils/format'

interface LeadTrackingSectionProps {
  attribution: LeadAttribution | null
}

/** Collapsible, read-only summary of the UTM / click-id capture. */
export function LeadTrackingSection({ attribution }: LeadTrackingSectionProps) {
  const [expanded, setExpanded] = useState(true)

  return (
    <div>
      <Flex
        justify="space-between"
        align="flex-start"
        gap={12}
        role="button"
        tabIndex={0}
        aria-expanded={expanded}
        style={{ cursor: 'pointer' }}
        onClick={() => setExpanded((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault()
            setExpanded((value) => !value)
          }
        }}
      >
        <Flex vertical gap={2}>
          <Typography.Text strong style={{ fontSize: 14 }}>
            Tracking
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            How the enquiry arrived, captured at intake. Shown for reference only.
          </Typography.Text>
        </Flex>
        {expanded ? <UpOutlined /> : <DownOutlined />}
      </Flex>
      <Divider style={{ margin: '10px 0 14px' }} />
      {expanded ? (
        attribution ? (
          <TrackingDetails attribution={attribution} />
        ) : (
          <Typography.Text type="secondary">
            No tracking or UTM data captured for this lead yet.
          </Typography.Text>
        )
      ) : null}
    </div>
  )
}

function TrackingDetails({ attribution }: { attribution: LeadAttribution }) {
  const website = urlHostname(attribution.landingPageUrl)
  const sourcePage = urlPathname(attribution.landingPageUrl)

  const utmFields: { label: string; value: string | null }[] = [
    { label: 'utm_source', value: attribution.utmSource },
    { label: 'utm_medium', value: attribution.utmMedium },
    { label: 'utm_campaign', value: attribution.utmCampaign },
    { label: 'utm_term', value: attribution.utmTerm },
    { label: 'utm_content', value: attribution.utmContent },
    { label: 'utm_id', value: attribution.utmId },
  ]

  const identifierFields: { label: string; value: string | null }[] = [
    { label: 'gclid', value: attribution.gclid },
    { label: 'gbraid', value: attribution.gbraid },
    { label: 'wbraid', value: attribution.wbraid },
    { label: 'fbclid', value: attribution.fbclid },
    { label: 'msclkid', value: attribution.msclkid },
    { label: 'ttclid', value: attribution.ttclid },
    { label: 'li_fat_id', value: attribution.liFatId },
    { label: 'campaign_id', value: attribution.campaignId },
    { label: 'adset_id', value: attribution.adsetId },
    { label: 'ad_id', value: attribution.adId },
  ].filter((entry): entry is { label: string; value: string } => Boolean(entry.value))

  const extraEntries = Object.entries(attribution.extraParams).filter(
    ([, value]) => value !== null && value !== undefined && value !== '',
  )

  return (
    <Flex vertical gap={14}>
      <Row gutter={[16, 12]}>
        <Col xs={24} sm={12}>
          <TrackingField label="Website" value={website} />
        </Col>
        <Col xs={24} sm={12}>
          <TrackingField label="Campaign" value={attribution.utmCampaign} />
        </Col>
        <Col xs={24} sm={12}>
          <TrackingField label="Source page" value={sourcePage} />
        </Col>
        <Col xs={24} sm={12}>
          <Flex vertical gap={2}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              Received at
            </Typography.Text>
            <Typography.Text>
              {formatDateTime(attribution.capturedAt)}{' '}
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {formatRelative(attribution.capturedAt)}
              </Typography.Text>
            </Typography.Text>
          </Flex>
        </Col>
      </Row>

      <Row gutter={[16, 12]}>
        <Col span={24}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Page URL
          </Typography.Text>
          <div style={{ marginTop: 2 }}>
            <TrackingLink url={attribution.landingPageUrl} />
          </div>
        </Col>
        <Col span={24}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Referrer
          </Typography.Text>
          <div style={{ marginTop: 2 }}>
            <TrackingLink url={attribution.referrerUrl} />
          </div>
        </Col>
      </Row>

      <div>
        <Typography.Text strong style={{ fontSize: 12 }}>
          UTM parameters
        </Typography.Text>
        <Row gutter={[16, 10]} style={{ marginTop: 8 }}>
          {utmFields.map((entry) => (
            <Col key={entry.label} xs={24} sm={12}>
              <TrackingField label={entry.label} value={entry.value} />
            </Col>
          ))}
        </Row>
      </div>

      {identifierFields.length > 0 ? (
        <div>
          <Typography.Text strong style={{ fontSize: 12 }}>
            Click IDs &amp; ad identifiers
          </Typography.Text>
          <Row gutter={[16, 10]} style={{ marginTop: 8 }}>
            {identifierFields.map((entry) => (
              <Col key={entry.label} xs={24} md={12}>
                <TrackingField label={entry.label} value={entry.value} copyable />
              </Col>
            ))}
          </Row>
        </div>
      ) : null}

      {extraEntries.length > 0 ? (
        <div>
          <Typography.Text strong style={{ fontSize: 12 }}>
            Extra parameters
          </Typography.Text>
          <Row gutter={[16, 10]} style={{ marginTop: 8 }}>
            {extraEntries.map(([key, value]) => (
              <Col key={key} xs={24} md={12}>
                <TrackingField label={key} value={formatExtraValue(value)} copyable />
              </Col>
            ))}
          </Row>
        </div>
      ) : null}
    </Flex>
  )
}

function formatExtraValue(value: unknown): string {
  if (value === null || value === undefined) {
    return '—'
  }
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value)
  }
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

function TrackingField({
  label,
  value,
  copyable = false,
}: {
  label: string
  value: string | null | undefined
  copyable?: boolean
}) {
  const text = value ? formatChangeValue(value) : '—'
  return (
    <Flex vertical gap={2}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {label}
      </Typography.Text>
      {value ? (
        <Typography.Text
          copyable={copyable ? { text: value, tooltips: ['Copy', 'Copied'] } : false}
          style={{ fontSize: 12, wordBreak: 'break-all' }}
        >
          {text}
        </Typography.Text>
      ) : (
        <Typography.Text type="secondary">—</Typography.Text>
      )}
    </Flex>
  )
}

function TrackingLink({ url }: { url: string | null }): ReactNode {
  if (!url) {
    return <Typography.Text type="secondary">—</Typography.Text>
  }
  return (
    <Typography.Link
      href={url}
      target="_blank"
      rel="noreferrer"
      style={{ fontSize: 12, wordBreak: 'break-all' }}
    >
      {url}
    </Typography.Link>
  )
}
