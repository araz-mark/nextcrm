import { Tag } from 'antd'
import type { UserRole } from '@/features/users/types'

const roleMeta: Record<UserRole, { label: string; color: string }> = {
  superadmin: { label: 'Superadmin', color: 'gold' },
  admin: { label: 'Admin', color: 'geekblue' },
  manager: { label: 'Manager', color: 'purple' },
  user: { label: 'User', color: 'default' },
  accountant: { label: 'Accountant', color: 'cyan' },
}

interface RoleTagProps {
  role: UserRole | (string & {})
}

/** Single place where a staff role becomes a label and colour. */
export function RoleTag({ role }: RoleTagProps) {
  const meta = roleMeta[role as UserRole] ?? { label: role, color: 'default' }

  return <Tag color={meta.color}>{meta.label}</Tag>
}
