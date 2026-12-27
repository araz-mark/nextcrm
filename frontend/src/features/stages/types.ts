/** Mirrors `LeadStage` in `backend/libs/contracts/models/stage.py`. */
export interface LeadStage {
  id: string
  tenantId?: string
  name: string
  /** Stable identifier used by leads and integrations; generated on create. */
  slug: string
  /** 1-based order within the tenant's pipeline. */
  position: number
  /** True for the seeded New / Won stages — reorderable, never renamed or deleted. */
  isBuiltin: boolean
  createdAt: string
  updatedAt: string
}

export interface CreateStageInput {
  name: string
  /** Defaults to just before Won when it is last, otherwise the end. */
  position?: number
}

export interface UpdateStageInput {
  name?: string
  position?: number
}
