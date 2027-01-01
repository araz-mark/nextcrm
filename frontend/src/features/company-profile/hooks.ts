import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getCompanyProfile,
  updateCompanyProfile,
  uploadCompanyLogo,
} from '@/features/company-profile/api'
import type { UpdateCompanyProfileInput } from '@/features/company-profile/types'

export const companyProfileKeys = {
  all: ['company-profile'] as const,
  detail: () => [...companyProfileKeys.all, 'detail'] as const,
}

/** The signed-in user's tenant company profile. */
export function useCompanyProfile() {
  return useQuery({
    queryKey: companyProfileKeys.detail(),
    queryFn: getCompanyProfile,
  })
}

export function useUpdateCompanyProfile() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: UpdateCompanyProfileInput) => updateCompanyProfile(input),
    onSuccess: (profile) => {
      queryClient.setQueryData(companyProfileKeys.detail(), profile)
      void queryClient.invalidateQueries({ queryKey: companyProfileKeys.all })
    },
  })
}

export function useUploadCompanyLogo() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (file: File) => uploadCompanyLogo(file),
    onSuccess: (profile) => {
      queryClient.setQueryData(companyProfileKeys.detail(), profile)
      void queryClient.invalidateQueries({ queryKey: companyProfileKeys.all })
    },
  })
}
