import { Space, Tag } from 'antd'
import { PAYMENT_STATUS_LABELS } from '@/features/accounts/helpers'
import type { PaymentStatus } from '@/features/accounts/types'

const STATUS_COLORS: Record<PaymentStatus, string> = {
  unpaid: 'default',
  partial: 'processing',
  paid: 'success',
}

interface PaymentStatusTagProps {
  status: PaymentStatus
  isOverdue?: boolean
}

/** Settlement status for invoices and vendor bills, plus an overdue marker. */
export function PaymentStatusTag({ status, isOverdue = false }: PaymentStatusTagProps) {
  return (
    <Space size={4} wrap>
      <Tag color={STATUS_COLORS[status]}>{PAYMENT_STATUS_LABELS[status]}</Tag>
      {isOverdue ? <Tag color="error">Overdue</Tag> : null}
    </Space>
  )
}
