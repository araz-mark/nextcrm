import { lazy } from 'react'
import type { RouteObject } from 'react-router-dom'

const EventSharingPage = lazy(() => import('@/features/event-sharing/pages/EventSharingPage'))

export const eventSharingRoutes: RouteObject[] = [
  {
    path: '/event-sharing',
    element: <EventSharingPage />,
  },
]
