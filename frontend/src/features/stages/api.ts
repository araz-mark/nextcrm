import type { CreateStageInput, LeadStage, UpdateStageInput } from '@/features/stages/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Real transport for `backend/services/stages` (mounted at `/api/v1/stages`).
 *
 * Reads return the caller's tenant pipeline ordered by position; writes are
 * admin-only and reject renaming or deleting the built-in New / Won stages.
 */

/** `StageResponse` (`backend/services/stages/src/api/schemas.py`) after camelCasing. */
interface WireStage {
  id: string
  tenantId?: string | null
  name: string
  slug: string
  position: number
  isBuiltin: boolean
  createdAt?: string | null
  updatedAt?: string | null
}

/** `ListStagesResponse`: the tenant's stages, already ordered by position. */
interface WireStageList {
  items: WireStage[]
}

function toStage(wire: WireStage): LeadStage {
  return {
    id: wire.id,
    tenantId: wire.tenantId ?? undefined,
    name: wire.name,
    slug: wire.slug,
    position: wire.position,
    isBuiltin: wire.isBuiltin,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

export async function listStages(): Promise<LeadStage[]> {
  const response = await http.get<WireStageList>(endpoints.stages.list)
  return response.items.map(toStage)
}

export async function createStage(input: CreateStageInput): Promise<LeadStage> {
  const created = await http.post<WireStage>(endpoints.stages.create, {
    name: input.name.trim(),
    position: input.position,
  })
  return toStage(created)
}

/** Renames a custom stage and/or moves any stage (built-ins included) to a new order. */
export async function updateStage(id: string, input: UpdateStageInput): Promise<LeadStage> {
  const updated = await http.patch<WireStage>(endpoints.stages.update(id), {
    // Omitted fields are left untouched by the backend.
    name: input.name?.trim() || undefined,
    position: input.position,
  })
  return toStage(updated)
}

export async function deleteStage(id: string): Promise<void> {
  await http.delete<{ message: string; stageId: string }>(endpoints.stages.remove(id))
}
