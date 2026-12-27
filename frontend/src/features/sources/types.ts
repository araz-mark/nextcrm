/** Mirrors `LeadSource` in `backend/libs/contracts/models/source.py`. */
export interface LeadSource {
  id: string
  tenantId?: string
  name: string
  /** Stable identifier used by leads and integrations; generated on create. */
  slug: string
  createdAt: string
  updatedAt: string
}

export interface CreateSourceInput {
  name: string
}

export interface UpdateSourceInput {
  name?: string
}
