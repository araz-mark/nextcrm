import {
  DeleteOutlined,
  FileImageOutlined,
  FileOutlined,
  FilePdfOutlined,
  FileTextOutlined,
  UploadOutlined,
  WhatsAppOutlined,
} from '@ant-design/icons'
import {
  App as AntApp,
  Button,
  Flex,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
  Upload,
  theme,
} from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import type { ReactNode } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { EmptyState } from '@/components/ui/EmptyState'
import { LEAD_DOCUMENT_TYPE_META, LEAD_DOCUMENT_TYPE_OPTIONS } from '@/features/leads/constants'
import { formatFileSize } from '@/features/leads/helpers'
import { useLeadDocumentLink } from '@/features/leads/hooks'
import type { LeadDocument, LeadDocumentType } from '@/features/leads/types'
import { getErrorMessage } from '@/lib/api/errors'
import { formatDateTime } from '@/lib/utils/format'

type Columns<T> = NonNullable<TableProps<T>['columns']>

interface LeadDocumentsTabProps {
  leadId: string | null
  leadName: string
  leadPhone: string | null
  documents: LeadDocument[]
  loading: boolean
  uploading: boolean
  deletingId: string | null
  onUpload: (file: File, documentType: LeadDocumentType) => void
  onDelete: (id: string) => void
}

function documentIcon(document: LeadDocument): ReactNode {
  const mime = (document.mimeType ?? '').toLowerCase()
  const name = document.fileName.toLowerCase()
  if (mime.startsWith('image/')) {
    return <FileImageOutlined />
  }
  if (mime.includes('pdf') || name.endsWith('.pdf')) {
    return <FilePdfOutlined />
  }
  if (mime.startsWith('text/') || /\.(docx?|xlsx?|csv|txt)$/.test(name)) {
    return <FileTextOutlined />
  }
  return <FileOutlined />
}

/** WhatsApp click-to-chat link; phone is digits only (country code included). */
function buildWhatsAppUrl(phoneDigits: string, text: string): string {
  return `https://wa.me/${phoneDigits}?text=${encodeURIComponent(text)}`
}

/** Message shared with the client: invoice gets a tidier phrasing. */
function buildShareMessage(leadName: string, document: LeadDocument, url: string): string {
  const title = (document.title ?? document.fileName).trim()
  const greeting = leadName.trim() ? `Hi ${leadName.trim()}` : 'Hi'
  if (document.documentType === 'invoice') {
    const subject = /^invoice\b/i.test(title) ? title : `invoice ${title}`
    return `${greeting}, here is your ${subject}: ${url}`
  }
  return `${greeting}, here is the document "${title}": ${url}`
}

/** Lead documents (IDs, quotes, invoices) with upload, remove and WhatsApp share. */
export function LeadDocumentsTab({
  leadId,
  leadName,
  leadPhone,
  documents,
  loading,
  uploading,
  deletingId,
  onUpload,
  onDelete,
}: LeadDocumentsTabProps) {
  const { token } = theme.useToken()
  const { message } = AntApp.useApp()
  const linkMutation = useLeadDocumentLink()
  const [documentType, setDocumentType] = useState<LeadDocumentType>('document')
  const [sharingId, setSharingId] = useState<string | null>(null)

  const sharePhone = (leadPhone ?? '').replace(/\D/g, '')

  const handleShareWhatsApp = async (record: LeadDocument) => {
    if (!leadId) {
      return
    }
    if (!sharePhone) {
      message.warning('Add a phone number to this lead before sharing on WhatsApp')
      return
    }
    // Open the tab while the click is still synchronous so popup blockers allow it.
    const popup = window.open('', '_blank')
    if (popup) {
      popup.opener = null
    }
    setSharingId(record.id)
    try {
      const link = await linkMutation.mutateAsync({ leadId, documentId: record.id })
      const waUrl = buildWhatsAppUrl(sharePhone, buildShareMessage(leadName, record, link.url))
      if (popup && !popup.closed) {
        popup.location.href = waUrl
      } else {
        window.open(waUrl, '_blank', 'noopener,noreferrer')
      }
    } catch (error) {
      popup?.close()
      message.error(getErrorMessage(error))
    } finally {
      setSharingId(null)
    }
  }

  const columns: Columns<LeadDocument> = [
    {
      title: 'Document',
      key: 'document',
      render: (_value, record) => (
        <Flex align="center" gap={10} style={{ minWidth: 220 }}>
          <span style={{ fontSize: 18, color: token.colorTextSecondary }}>
            {documentIcon(record)}
          </span>
          <Flex vertical gap={0}>
            <Typography.Text strong style={{ fontSize: 13 }}>
              {record.title ?? record.fileName}
            </Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {record.fileName}
            </Typography.Text>
          </Flex>
        </Flex>
      ),
    },
    {
      title: 'Type',
      dataIndex: 'documentType',
      key: 'documentType',
      width: 120,
      render: (value: LeadDocumentType) => {
        const meta = LEAD_DOCUMENT_TYPE_META[value]
        return <Tag color={meta.color}>{meta.label}</Tag>
      },
    },
    {
      title: 'Size',
      dataIndex: 'sizeBytes',
      key: 'sizeBytes',
      width: 100,
      render: (value: number | null) => (
        <Typography.Text style={{ fontSize: 12 }}>{formatFileSize(value)}</Typography.Text>
      ),
    },
    {
      title: 'Uploaded by',
      dataIndex: 'uploadedByName',
      key: 'uploadedByName',
      width: 150,
      render: (value: string | null) => (
        <Typography.Text type={value ? undefined : 'secondary'} style={{ fontSize: 12 }}>
          {value ?? '—'}
        </Typography.Text>
      ),
    },
    {
      title: 'Uploaded',
      dataIndex: 'createdAt',
      key: 'createdAt',
      width: 160,
      render: (value: string) => (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {formatDateTime(value)}
        </Typography.Text>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 88,
      align: 'right',
      render: (_value, record) => {
        const label = record.title ?? record.fileName
        const sharing = sharingId === record.id
        return (
          <Space size={2}>
            <Tooltip
              title={
                sharePhone
                  ? `Share "${label}" on WhatsApp`
                  : 'Add a phone number to this lead to share on WhatsApp'
              }
            >
              <Button
                type="text"
                size="small"
                icon={<WhatsAppOutlined />}
                loading={sharing}
                disabled={!leadId || loading || (sharingId !== null && !sharing)}
                onClick={() => void handleShareWhatsApp(record)}
                aria-label={`Share ${label} on WhatsApp`}
                style={{ color: sharePhone ? '#25d366' : undefined }}
              />
            </Tooltip>
            <ConfirmDelete
              title={`Remove "${record.fileName}"?`}
              description="The document will be detached from this lead."
              onConfirm={() => onDelete(record.id)}
            >
              <Button
                type="text"
                danger
                size="small"
                icon={<DeleteOutlined />}
                loading={deletingId === record.id}
                disabled={deletingId !== null && deletingId !== record.id}
                aria-label="Remove document"
              />
            </ConfirmDelete>
          </Space>
        )
      },
    },
  ]

  return (
    <Flex vertical gap={14}>
      <Flex justify="space-between" align="center" gap={12} wrap="wrap">
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          {leadId
            ? 'Upload IDs, quotations, contracts and invoices against this lead. Invoice PDFs are saved here automatically.'
            : 'Save this lead first to upload and share documents.'}
        </Typography.Text>
        <Space size={8}>
          <Select
            value={documentType}
            onChange={(value: LeadDocumentType) => setDocumentType(value)}
            options={LEAD_DOCUMENT_TYPE_OPTIONS}
            style={{ width: 140 }}
            disabled={!leadId || uploading}
          />
          <Upload
            showUploadList={false}
            disabled={!leadId || uploading}
            beforeUpload={(file) => {
              onUpload(file, documentType)
              return false
            }}
          >
            <Button icon={<UploadOutlined />} loading={uploading} disabled={!leadId}>
              Upload document
            </Button>
          </Upload>
        </Space>
      </Flex>

      <Table<LeadDocument>
        rowKey="id"
        size="small"
        loading={loading}
        columns={columns}
        dataSource={documents}
        pagination={false}
        scroll={{ x: 760 }}
        locale={{
          emptyText: (
            <EmptyState
              title="No documents yet"
              description="Uploaded files and generated invoices will appear here."
            />
          ),
        }}
      />
    </Flex>
  )
}
