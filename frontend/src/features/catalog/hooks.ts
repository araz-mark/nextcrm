import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createCatalogCategory,
  createCatalogItem,
  deleteCatalogCategory,
  deleteCatalogItem,
  getCatalogItem,
  listCatalogCategories,
  listCatalogItems,
  updateCatalogCategory,
  updateCatalogItem,
  uploadCatalogImage,
} from '@/features/catalog/api'
import type {
  CatalogItemInput,
  CatalogItemListParams,
  CategoryInput,
  UploadImageInput,
} from '@/features/catalog/types'

export const catalogKeys = {
  all: ['catalog'] as const,
  items: (params: CatalogItemListParams) => [...catalogKeys.all, 'items', params] as const,
  item: (id: string) => [...catalogKeys.all, 'item', id] as const,
  categories: () => [...catalogKeys.all, 'categories'] as const,
}

/** Cursor-paginated item list; keeps the previous page visible while loading. */
export function useCatalogItems(params: CatalogItemListParams) {
  return useQuery({
    queryKey: catalogKeys.items(params),
    queryFn: () => listCatalogItems(params),
    placeholderData: keepPreviousData,
  })
}

/** Full aggregate for the edit drawer; disabled until an id is supplied. */
export function useCatalogItem(id: string | null) {
  return useQuery({
    queryKey: catalogKeys.item(id ?? 'none'),
    queryFn: () => getCatalogItem(id ?? ''),
    enabled: Boolean(id),
  })
}

export function useCatalogCategories() {
  return useQuery({
    queryKey: catalogKeys.categories(),
    queryFn: listCatalogCategories,
  })
}

export function useCreateCatalogItem() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CatalogItemInput) => createCatalogItem(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catalogKeys.all }),
  })
}

export function useUpdateCatalogItem() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: CatalogItemInput }) =>
      updateCatalogItem(id, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catalogKeys.all }),
  })
}

export function useDeleteCatalogItem() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => deleteCatalogItem(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catalogKeys.all }),
  })
}

/** Uploads an image and returns its metadata; attaching happens on item save. */
export function useUploadCatalogImage() {
  return useMutation({
    mutationFn: (input: UploadImageInput) => uploadCatalogImage(input),
  })
}

export function useCreateCatalogCategory() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (input: CategoryInput) => createCatalogCategory(input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catalogKeys.all }),
  })
}

export function useUpdateCatalogCategory() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: CategoryInput }) =>
      updateCatalogCategory(id, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catalogKeys.all }),
  })
}

export function useDeleteCatalogCategory() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => deleteCatalogCategory(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catalogKeys.all }),
  })
}

