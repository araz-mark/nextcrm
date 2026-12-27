import { lazy } from 'react'
import type { ReactNode } from 'react'
import type { RouteObject } from 'react-router-dom'
import { ResultPage } from '@/components/feedback/ResultPage'
import { useAuthStore } from '@/store/authStore'

const TenantsPage = lazy(() => import('@/features/tenants/pages/TenantsPage'))

/** Tenant management is reserved for the platform owner. */
function SuperadminOnly({ children }: { children: ReactNode }) {
  const role = useAuthStore((state) => state.user?.role)
  if (role !== 'superadmin') {
    return (
      <ResultPage
        status={403}
        subTitle="Only the platform superadmin can manage tenants."
      />
    )
  }
  return <>{children}</>
}

export const tenantsRoutes: RouteObject[] = [
  {
    path: '/tenants',
    element: (
      <SuperadminOnly>
        <TenantsPage />
      </SuperadminOnly>
    ),
  },
]
