import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createSource, deleteSource, listSources, updateSource } from '@/features/sources/api'
import type { CreateSourceInput, UpdateSourceInput } from '@/features/sources/types'

export const sourceKeys = {
  all: ['sources'] as const,
  list: () => [...sourceKeys.all, 'list'] as const,
}

/** The signed-in user's tenant sources, sorted alphabetically by name. */
export function useSources() {
  return useQuery({
    queryKey: sourceKeys.list(),
    queryFn: listSources,
  })
}

export function useCreateSource() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CreateSourceInput) => createSource(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: sourceKeys.all }),
  })
}

export function useUpdateSource() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateSourceInput }) =>
      updateSource(id, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: sourceKeys.all }),
  })
}

export function useDeleteSource() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => deleteSource(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: sourceKeys.all }),
  })
}
