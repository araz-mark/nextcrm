import type { CreateTagInput, LeadTag, UpdateTagInput } from '@/features/tags/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/tags` (mounted at `/api/v1/tags`).
 *
 * Reads return the caller's tenant tags alphabetically by name; writes are
 * admin-only.
 */

/** `TagResponse` (`backend/services/tags/src/api/schemas.py`) after camelCasing. */
interface WireTag {
  id: string
  tenantId?: string | null
  name: string
  slug: string
  createdAt?: string | null
  updatedAt?: string | null
}

/** `ListTagsResponse`: the tenant's tags, already sorted alphabetically. */
interface WireTagList {
  items: WireTag[]
}

function toTag(wire: WireTag): LeadTag {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? undefined,
    name: wire.name,
    slug: wire.slug,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

export async function listTags(): Promise<LeadTag[]> {
  const response = await http.get<WireTagList>(endpoints.tags.list)
  return response.items.map(toTag)
}

export async function createTag(input: CreateTagInput): Promise<LeadTag> {
  const created = await http.post<WireTag>(endpoints.tags.create, {
    name: input.name.trim(),
  })
  return toTag(created)
}

/** Renames a tag; its slug stays stable. */
export async function updateTag(id: string, input: UpdateTagInput): Promise<LeadTag> {
  const updated = await http.patch<WireTag>(endpoints.tags.update(id), {
    // Omitted fields are left untouched by the backend.
    name: input.name?.trim() || undefined,
  })
  return toTag(updated)
}

export async function deleteTag(id: string): Promise<void> {
  await http.delete<{ message: string; tagId: string }>(endpoints.tags.remove(id))
}
