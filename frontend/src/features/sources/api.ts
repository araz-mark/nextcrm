import type { CreateSourceInput, LeadSource, UpdateSourceInput } from '@/features/sources/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/sources` (mounted at `/api/v1/sources`).
 *
 * Reads return the caller's tenant sources alphabetically by name; writes are
 * admin-only.
 */

/** `SourceResponse` (`backend/services/sources/src/api/schemas.py`) after camelCasing. */
interface WireSource {
  id: string
  tenantId?: string | null
  name: string
  slug: string
  createdAt?: string | null
  updatedAt?: string | null
}

/** `ListSourcesResponse`: the tenant's sources, already sorted alphabetically. */
interface WireSourceList {
  items: WireSource[]
}

function toSource(wire: WireSource): LeadSource {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? undefined,
    name: wire.name,
    slug: wire.slug,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

export async function listSources(): Promise<LeadSource[]> {
  const response = await http.get<WireSourceList>(endpoints.sources.list)
  return response.items.map(toSource)
}

export async function createSource(input: CreateSourceInput): Promise<LeadSource> {
  const created = await http.post<WireSource>(endpoints.sources.create, {
    name: input.name.trim(),
  })
  return toSource(created)
}

/** Renames a source; its slug stays stable. */
export async function updateSource(id: string, input: UpdateSourceInput): Promise<LeadSource> {
  const updated = await http.patch<WireSource>(endpoints.sources.update(id), {
    // Omitted fields are left untouched by the backend.
    name: input.name?.trim() || undefined,
  })
  return toSource(updated)
}

export async function deleteSource(id: string): Promise<void> {
  await http.delete<{ message: string; sourceId: string }>(endpoints.sources.remove(id))
}
