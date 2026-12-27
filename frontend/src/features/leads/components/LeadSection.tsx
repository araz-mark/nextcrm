import { Divider, Flex, Typography } from 'antd'
import type { ReactNode } from 'react'

interface LeadSectionProps {
  title: string
  subtitle?: ReactNode
  extra?: ReactNode
  children: ReactNode
  hideDivider?: boolean
}

/** Bold section heading + hairline divider used across the lead form. */
export function LeadSection({
  title,
  subtitle,
  extra,
  children,
  hideDivider = false,
}: LeadSectionProps) {
  return (
    <div>
      <Flex justify="space-between" align="flex-start" gap={8}>
        <Flex vertical gap={2}>
          <Typography.Text strong style={{ fontSize: 14 }}>
            {title}
          </Typography.Text>
          {subtitle ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {subtitle}
            </Typography.Text>
          ) : null}
        </Flex>
        {extra}
      </Flex>
      {hideDivider ? null : <Divider style={{ margin: '10px 0 14px' }} />}
      {children}
    </div>
  )
}
