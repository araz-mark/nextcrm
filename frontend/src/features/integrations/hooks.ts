import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createElevenLabsChannel,
  deleteElevenLabsChannel,
  getElevenLabsConfig,
  getFacebookConfig,
  listWhatsAppTemplates,
  updateElevenLabsChannel,
  updateElevenLabsConfig,
  updateFacebookConfig,
  verifyElevenLabsConfig,
  verifyFacebookConfig,
} from '@/features/integrations/api'
import type {
  CreateElevenLabsChannelInput,
  UpdateElevenLabsChannelInput,
  UpdateElevenLabsConfigInput,
  UpdateFacebookConfigInput,
} from '@/features/integrations/types'

export const integrationKeys = {
  all: ['integrations'] as const,
  elevenlabs: () => [...integrationKeys.all, 'elevenlabs'] as const,
  facebook: () => [...integrationKeys.all, 'facebook'] as const,
}

/** Tenant ElevenLabs summary (masked credentials + channel mappings). */
export function useElevenLabsConfig() {
  return useQuery({
    queryKey: integrationKeys.elevenlabs(),
    queryFn: getElevenLabsConfig,
  })
}

export function useUpdateElevenLabsConfig() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: UpdateElevenLabsConfigInput) => updateElevenLabsConfig(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

export function useVerifyElevenLabs() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: verifyElevenLabsConfig,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

/** Approved Meta templates, fetched on demand from the outreach picker. */
export function useWhatsAppTemplates() {
  return useMutation({
    mutationFn: listWhatsAppTemplates,
  })
}

export function useCreateElevenLabsChannel() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CreateElevenLabsChannelInput) => createElevenLabsChannel(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

export function useUpdateElevenLabsChannel() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateElevenLabsChannelInput }) =>
      updateElevenLabsChannel(id, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

export function useDeleteElevenLabsChannel() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => deleteElevenLabsChannel(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

/** Tenant Facebook Lead Ads summary (masked credentials + webhook token). */
export function useFacebookConfig() {
  return useQuery({
    queryKey: integrationKeys.facebook(),
    queryFn: getFacebookConfig,
  })
}

export function useUpdateFacebookConfig() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: UpdateFacebookConfigInput) => updateFacebookConfig(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}

export function useVerifyFacebook() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: verifyFacebookConfig,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: integrationKeys.all }),
  })
}
