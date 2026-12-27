import {
  DeleteOutlined,
  FileImageOutlined,
  FileOutlined,
  FilePdfOutlined,
  FileTextOutlined,
  UploadOutlined,
} from '@ant-design/icons'
import { Button, Flex, Select, Space, Table, Tag, Typography, Upload, theme } from 'antd'
import type { TableProps } from 'antd'
import { useState } from 'react'
import type { ReactNode } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { EmptyState } from '@/components/ui/EmptyState'
import { LEAD_DOCUMENT_TYPE_META, LEAD_DOCUMENT_TYPE_OPTIONS } from '@/features/leads/constants'
import { formatFileSize } from '@/features/leads/helpers'
import type { LeadDocument, LeadDocumentType } from '@/features/leads/types'
import { formatDateTime } from '@/lib/utils/format'

type Columns<T> = NonNullable<TableProps<T>['columns']>

interface LeadDocumentsTabProps {
  documents: LeadDocument[]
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

/** Lead documents (IDs, quotes, invoices) with mock upload + remove. */
export function LeadDocumentsTab({ documents, onUpload, onDelete }: LeadDocumentsTabProps) {
  const { token } = theme.useToken()
  const [documentType, setDocumentType] = useState<LeadDocumentType>('document')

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
      width: 56,
      align: 'right',
      render: (_value, record) => (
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
            aria-label="Remove document"
          />
        </ConfirmDelete>
      ),
    },
  ]

  return (
    <Flex vertical gap={14}>
      <Flex justify="space-between" align="center" gap={12} wrap="wrap">
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          Upload IDs, quotations, contracts and invoices against this lead.
        </Typography.Text>
        <Space size={8}>
          <Select
            value={documentType}
            onChange={(value: LeadDocumentType) => setDocumentType(value)}
            options={LEAD_DOCUMENT_TYPE_OPTIONS}
            style={{ width: 140 }}
          />
          <Upload
            showUploadList={false}
            beforeUpload={(file) => {
              onUpload(file, documentType)
              return false
            }}
          >
            <Button icon={<UploadOutlined />}>Upload document</Button>
          </Upload>
        </Space>
      </Flex>

      <Table<LeadDocument>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={documents}
        pagination={false}
        scroll={{ x: 720 }}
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
