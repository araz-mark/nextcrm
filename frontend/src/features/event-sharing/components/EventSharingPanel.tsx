import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  FacebookOutlined,
  GoogleOutlined,
  OpenAIOutlined,
} from '@ant-design/icons'
import { Flex, Tag, Typography } from 'antd'
import type { TableProps } from 'antd'
import type { ReactNode } from 'react'
import { DataTable } from '@/components/ui/DataTable'
import { MOCK_EVENT_SHARING_LEADS } from '@/features/event-sharing/mock'
import type {
  EventSharingDecision,
  EventSharingLead,
  EventSharingPlatform,
  EventSharingStatus,
} from '@/features/event-sharing/types'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const PLATFORM_META: Record<
  EventSharingPlatform,
  { label: string; color: string; icon: ReactNode }
> = {
  facebook: { label: 'Facebook', color: 'blue', icon: <FacebookOutlined /> },
  google: { label: 'Google', color: 'red', icon: <GoogleOutlined /> },
  chatgpt: { label: 'Chat GPT', color: 'purple', icon: <OpenAIOutlined /> },
}

const DECISION_META: Record<EventSharingDecision, { label: string; color: string }> = {
  qualified: { label: 'Qualified', color: 'green' },
  not_qualified: { label: 'Not Qualified', color: 'red' },
  sales: { label: 'Sales', color: 'gold' },
}

const STATUS_META: Record<EventSharingStatus, { label: string; color: string; icon: ReactNode }> = {
  shared: { label: 'Shared', color: 'green', icon: <CheckCircleOutlined /> },
  pending: { label: 'Pending', color: 'default', icon: <ClockCircleOutlined /> },
}

const columns: Columns<EventSharingLead> = [
  {
    title: 'Name',
    dataIndex: 'name',
    key: 'name',
    width: 190,
    render: (value: string) => <Typography.Text strong>{value}</Typography.Text>,
  },
  {
    title: 'Lead ID',
    dataIndex: 'leadId',
    key: 'leadId',
    width: 230,
    render: (value: string) => (
      <Typography.Text
        copyable={{ text: value, tooltips: ['Copy lead ID', 'Copied'] }}
        style={{ fontSize: 12 }}
      >
        {value}
      </Typography.Text>
    ),
  },
  {
    title: 'Event ID',
    dataIndex: 'eventId',
    key: 'eventId',
    width: 230,
    render: (value: string) => (
      <Typography.Text
        copyable={{ text: value, tooltips: ['Copy event ID', 'Copied'] }}
        style={{ fontSize: 12 }}
      >
        {value}
      </Typography.Text>
    ),
  },
  {
    title: 'Fbclid/gclid',
    dataIndex: 'clickId',
    key: 'clickId',
    width: 250,
    render: (value: string | null) =>
      value ? (
        <Typography.Text
          copyable={{ text: value, tooltips: ['Copy click ID', 'Copied'] }}
          style={{ fontSize: 12 }}
        >
          {value}
        </Typography.Text>
      ) : (
        <Typography.Text type="secondary">—</Typography.Text>
      ),
  },
  {
    title: 'Platform',
    dataIndex: 'platform',
    key: 'platform',
    width: 130,
    render: (value: EventSharingPlatform) => {
      const meta = PLATFORM_META[value]
      return (
        <Tag color={meta.color} icon={meta.icon} style={{ marginInlineEnd: 0 }}>
          {meta.label}
        </Tag>
      )
    },
  },
  {
    title: 'Decision',
    dataIndex: 'decision',
    key: 'decision',
    width: 140,
    render: (value: EventSharingDecision) => {
      const meta = DECISION_META[value]
      return (
        <Tag color={meta.color} style={{ marginInlineEnd: 0 }}>
          {meta.label}
        </Tag>
      )
    },
  },
  {
    title: 'Status',
    dataIndex: 'status',
    key: 'status',
    width: 120,
    render: (value: EventSharingStatus) => {
      const meta = STATUS_META[value]
      return (
        <Tag color={meta.color} icon={meta.icon} style={{ marginInlineEnd: 0 }}>
          {meta.label}
        </Tag>
      )
    },
  },
]

/** Demo table of paid-ads leads and their shared conversion events. */
export function EventSharingPanel() {
  const leads = MOCK_EVENT_SHARING_LEADS

  return (
    <Flex vertical gap={16}>
      <DataTable<EventSharingLead>
        columns={columns}
        data={leads}
        rowKey="id"
        toolbar={
          <Flex justify="space-between" align="center" gap={12} wrap="wrap">
            <Typography.Text type="secondary">
              {leads.length} paid ads {leads.length === 1 ? 'lead' : 'leads'}
            </Typography.Text>
          </Flex>
        }
      />
    </Flex>
  )
}
