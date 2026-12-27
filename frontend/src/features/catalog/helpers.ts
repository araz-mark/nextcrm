import type {
  AttributeRow,
  CatalogCategory,
  CatalogItemType,
} from '@/features/catalog/types'

let draftSequence = 0

/** Stable client-side key for draft rows that have no server id yet. */
export function newDraftKey(): string {
  draftSequence += 1
  return `catalog-draft-${draftSequence}`
}

export function itemTypeLabel(type: CatalogItemType): string {
  return type === 'service' ? 'Service' : 'Product'
}

export function formatMoney(value: number | null | undefined, currency: string): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—'
  }
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  } catch {
    return `${currency} ${value.toFixed(2)}`
  }
}

/** List-table price label derived from the variant price range. */
export function formatPriceRange(
  min: number | null | undefined,
  max: number | null | undefined,
  currency: string,
): string {
  const low = min ?? null
  const high = max ?? null
  if (low === null && high === null) {
    return 'Price on request'
  }
  if (low !== null && high !== null) {
    return low === high
      ? formatMoney(low, currency)
      : `${formatMoney(low, currency)} – ${formatMoney(high, currency)}`
  }
  return low !== null
    ? `From ${formatMoney(low, currency)}`
    : `Up to ${formatMoney(high, currency)}`
}

// ---------------------------------------------------------------------------
// Industry attributes (jsonb key/value map <-> editor rows)
// ---------------------------------------------------------------------------

export function createAttributeRow(): AttributeRow {
  return { uid: newDraftKey(), key: '', type: 'text', value: '' }
}

export function attributesToRows(attributes: Record<string, unknown>): AttributeRow[] {
  return Object.entries(attributes).map(([key, raw]) => {
    if (typeof raw === 'boolean') {
      return { uid: newDraftKey(), key, type: 'boolean', value: raw ? 'true' : 'false' }
    }
    if (typeof raw === 'number') {
      return { uid: newDraftKey(), key, type: 'number', value: String(raw) }
    }
    if (Array.isArray(raw)) {
      return {
        uid: newDraftKey(),
        key,
        type: 'list',
        value: raw.map((item) => String(item)).join(', '),
      }
    }
    if (typeof raw === 'string') {
      return { uid: newDraftKey(), key, type: 'text', value: raw }
    }
    return { uid: newDraftKey(), key, type: 'text', value: JSON.stringify(raw) }
  })
}

export function rowsToAttributes(rows: AttributeRow[]): Record<string, unknown> {
  const result: Record<string, unknown> = {}
  for (const row of rows) {
    const key = row.key.trim()
    if (!key) {
      continue
    }
    if (row.type === 'boolean') {
      result[key] = row.value === 'true'
    } else if (row.type === 'number') {
      const parsed = Number(row.value)
      result[key] = Number.isFinite(parsed) && row.value.trim() !== '' ? parsed : 0
    } else if (row.type === 'list') {
      result[key] = row.value
        .split(',')
        .map((item) => item.trim())
        .filter((item) => item.length > 0)
    } else {
      result[key] = row.value.trim()
    }
  }
  return result
}

/** Returns a message when the rows cannot be converted to a JSON object. */
export function validateAttributeRows(rows: AttributeRow[]): string | null {
  const seen = new Set<string>()
  for (const row of rows) {
    const key = row.key.trim()
    if (!key) {
      if (row.value.trim()) {
        return 'Every attribute value needs a key'
      }
      continue
    }
    const folded = key.toLowerCase()
    if (seen.has(folded)) {
      return `Duplicate attribute key "${key}"`
    }
    seen.add(folded)
    if (row.type === 'number' && (row.value.trim() === '' || !Number.isFinite(Number(row.value)))) {
      return `Attribute "${key}" needs a numeric value`
    }
  }
  return null
}

// ---------------------------------------------------------------------------
// Category tree helpers
// ---------------------------------------------------------------------------

export interface CategoryRow {
  category: CatalogCategory
  depth: number
  pathLabel: string
}

/** Depth-first rows ordered by position then name; orphan/cycle safe. */
export function buildCategoryRows(categories: CatalogCategory[]): CategoryRow[] {
  const byId = new Map(categories.map((category) => [category.id, category]))
  const childrenByParent = new Map<string | null, CatalogCategory[]>()

  for (const category of categories) {
    const parentKey =
      category.parentId !== null && byId.has(category.parentId) ? category.parentId : null
    const siblings = childrenByParent.get(parentKey) ?? []
    siblings.push(category)
    childrenByParent.set(parentKey, siblings)
  }

  const sortSiblings = (items: CatalogCategory[]) =>
    [...items].sort((a, b) => a.position - b.position || a.name.localeCompare(b.name))

  const rows: CategoryRow[] = []
  const visited = new Set<string>()

  const walk = (parentId: string | null, depth: number, trail: string[]) => {
    for (const category of sortSiblings(childrenByParent.get(parentId) ?? [])) {
      if (visited.has(category.id)) {
        continue
      }
      visited.add(category.id)
      const path = [...trail, category.name]
      rows.push({ category, depth, pathLabel: path.join(' > ') })
      walk(category.id, depth + 1, path)
    }
  }

  walk(null, 0, [])

  // Categories trapped in a parent cycle never reach a root; surface them too.
  for (const category of sortSiblings(categories.filter((entry) => !visited.has(entry.id)))) {
    if (visited.has(category.id)) {
      continue
    }
    visited.add(category.id)
    rows.push({ category, depth: 0, pathLabel: category.name })
    walk(category.id, 1, [category.name])
  }

  return rows
}

export interface CategorySelectOption {
  value: string
  label: string
}

/** Category picker options (`value: ''` means no category / top level). */
export function categorySelectOptions(
  categories: CatalogCategory[],
  options: { includeUnassigned?: boolean; includeTopLevel?: boolean; excludeId?: string } = {},
): CategorySelectOption[] {
  const excluded = new Set<string>()
  if (options.excludeId) {
    const queue = [options.excludeId]
    while (queue.length > 0) {
      const current = queue.pop()
      if (!current || excluded.has(current)) {
        continue
      }
      excluded.add(current)
      for (const category of categories) {
        if (category.parentId === current && !excluded.has(category.id)) {
          queue.push(category.id)
        }
      }
    }
  }

  const result: CategorySelectOption[] = []
  if (options.includeUnassigned) {
    result.push({ value: '', label: 'All categories' })
  }
  if (options.includeTopLevel) {
    result.push({ value: '', label: 'Top level (no parent)' })
  }
  for (const row of buildCategoryRows(categories)) {
    if (excluded.has(row.category.id)) {
      continue
    }
    result.push({ value: row.category.id, label: row.pathLabel })
  }
  return result
}
