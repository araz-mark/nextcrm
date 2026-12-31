import { createElement } from 'react'
import type { ReactNode } from 'react'
import {
  ApartmentOutlined,
  BankOutlined,
  BarChartOutlined,
  ContactsOutlined,
  DashboardOutlined,
  FileTextOutlined,
  InboxOutlined,
  SettingOutlined,
  ShareAltOutlined,
  UserOutlined,
} from '@ant-design/icons'
import { brand } from '@/theme/brand'

export interface NavItem {
  key: string
  label: string
  path: string
  /** Top-level items only — submenu entries are text-only. */
  icon?: ReactNode
  children?: NavItem[]
  hidden?: boolean
  /** When set, only users whose role is listed see this entry. */
  roles?: string[]
}

export const navigation: NavItem[] = [
  {
    key: 'dashboard',
    label: 'Dashboard',
    path: '/dashboard',
    icon: createElement(DashboardOutlined),
  },
  {
    key: 'leads',
    label: 'Leads',
    path: '/leads',
    icon: createElement(ContactsOutlined),
  },
  {
    // Deep lead reporting is admin-only, matching the backend guard.
    key: 'analytics',
    label: 'Analytics',
    path: '/analytics',
    icon: createElement(BarChartOutlined),
    roles: ['admin'],
  },
  {
    key: 'inbox',
    label: 'Inbox',
    path: '/inbox',
    icon: createElement(InboxOutlined),
  },
  {
    key: 'event-sharing',
    label: 'Event Sharing',
    path: '/event-sharing',
    icon: createElement(ShareAltOutlined),
  },
  {
    key: 'settings',
    label: 'Settings',
    path: '/settings',
    icon: createElement(SettingOutlined),
  },
  {
    key: 'invoices',
    label: 'Invoices',
    path: '/invoices',
    icon: createElement(FileTextOutlined),
  },
  {
    key: 'accounts',
    label: 'Accounts',
    path: '/accounts',
    icon: createElement(BankOutlined),
  },
  {
    key: 'tenants',
    label: 'Tenants',
    path: '/tenants',
    icon: createElement(ApartmentOutlined),
    roles: ['superadmin'],
  },
  {
    // Reached from the profile menu, so it is not part of the sidebar itself.
    key: 'profile',
    label: 'My profile',
    path: '/profile',
    icon: createElement(UserOutlined),
    hidden: true,
  },
]

/** Breadcrumb trail for a path, based on the navigation tree. */
export function getNavTrail(pathname: string): NavItem[] {
  const matches = (candidate: string) =>
    pathname === candidate || pathname.startsWith(`${candidate}/`)

  for (const item of navigation) {
    if (matches(item.path)) {
      return [item]
    }
    const child = item.children?.find((candidate) => matches(candidate.path))
    if (child) {
      return [item, child]
    }
  }
  return []
}

export function getPageTitle(pathname: string): string {
  const trail = getNavTrail(pathname)
  return trail.length > 0 ? (trail[trail.length - 1]?.label ?? brand.appName) : brand.appName
}

export const homePath = navigation[0]?.path ?? '/'
