import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createStage, deleteStage, listStages, updateStage } from '@/features/stages/api'
import type { CreateStageInput, UpdateStageInput } from '@/features/stages/types'

export const stageKeys = {
  all: ['stages'] as const,
  list: () => [...stageKeys.all, 'list'] as const,
}

/** The signed-in user's tenant pipeline, ordered by position. */
export function useStages() {
  return useQuery({
    queryKey: stageKeys.list(),
    queryFn: listStages,
  })
}

export function useCreateStage() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CreateStageInput) => createStage(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: stageKeys.all }),
  })
}

export function useUpdateStage() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateStageInput }) =>
      updateStage(id, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: stageKeys.all }),
  })
}

export function useDeleteStage() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => deleteStage(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: stageKeys.all }),
  })
}
