/** Mirrors `LeadTag` in `backend/libs/contracts/models/tag.py`. */
export interface LeadTag {
  id: string
  tenantId?: string
  name: string
  /** Stable identifier used by leads and integrations; generated on create. */
  slug: string
  createdAt: string
  updatedAt: string
}

export interface CreateTagInput {
  name: string
}

export interface UpdateTagInput {
  name?: string
}
