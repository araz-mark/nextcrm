import { createBrowserRouter, Navigate } from 'react-router-dom'
import { ProtectedRoute } from '@/app/router/ProtectedRoute'
import { ResultPage } from '@/components/feedback/ResultPage'
import { homePath } from '@/config/navigation'
import { accountsRoutes } from '@/features/accounts/routes'
import { analyticsRoutes } from '@/features/analytics/routes'
import { authRoutes } from '@/features/auth/routes'
import { dashboardRoutes } from '@/features/dashboard/routes'
import { eventSharingRoutes } from '@/features/event-sharing/routes'
import { inboxRoutes } from '@/features/inbox/routes'
import { invoicesRoutes } from '@/features/invoices/routes'
import { leadsRoutes } from '@/features/leads/routes'
import { profileRoutes } from '@/features/profile/routes'
import { settingsRoutes } from '@/features/settings/routes'
import { tenantsRoutes } from '@/features/tenants/routes'
import AppLayout from '@/layouts/AppLayout'
import AuthLayout from '@/layouts/AuthLayout'

export const router = createBrowserRouter([
  {
    element: <AuthLayout />,
    children: authRoutes,
  },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, element: <Navigate to={homePath} replace /> },
          ...dashboardRoutes,
          ...leadsRoutes,
          ...analyticsRoutes,
          ...inboxRoutes,
          ...eventSharingRoutes,
          ...settingsRoutes,
          ...invoicesRoutes,
          ...accountsRoutes,
          ...tenantsRoutes,
          ...profileRoutes,
          { path: '*', element: <ResultPage status={404} /> },
        ],
      },
    ],
  },
])
