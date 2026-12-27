import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createTenant, listTenants, updateTenant } from '@/features/tenants/api'
import type {
  CreateTenantInput,
  TenantListParams,
  UpdateTenantInput,
} from '@/features/tenants/types'
import { userKeys } from '@/features/users/hooks'

export const tenantKeys = {
  all: ['tenants'] as const,
  list: (params: TenantListParams) => [...tenantKeys.all, 'list', params] as const,
}

export function useTenants(params: TenantListParams) {
  return useQuery({
    queryKey: tenantKeys.list(params),
    queryFn: () => listTenants(params),
    placeholderData: keepPreviousData,
  })
}

export function useCreateTenant() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CreateTenantInput) => createTenant(input),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: tenantKeys.all })
      // Creating a tenant also creates its admin account in the users roster.
      queryClient.invalidateQueries({ queryKey: userKeys.all })
    },
  })
}

export function useUpdateTenant() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateTenantInput }) =>
      updateTenant(id, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: tenantKeys.all }),
  })
}
