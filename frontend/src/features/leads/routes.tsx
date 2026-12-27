import { lazy } from 'react'
import type { RouteObject } from 'react-router-dom'

const LeadsPage = lazy(() => import('@/features/leads/pages/LeadsPage'))

export const leadsRoutes: RouteObject[] = [
  {
    path: '/leads',
    element: <LeadsPage />,
  },
]
