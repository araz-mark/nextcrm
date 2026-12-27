import { Flex, Typography } from 'antd'
import type { ReactNode } from 'react'

interface FieldProps {
  label: ReactNode
  children: ReactNode
  extra?: ReactNode
}

/** Small labelled control used by the controlled (non-Form) catalog editors. */
export function Field({ label, children, extra }: FieldProps) {
  return (
    <Flex vertical gap={4}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {label}
      </Typography.Text>
      {children}
      {extra ? (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {extra}
        </Typography.Text>
      ) : null}
    </Flex>
  )
}
