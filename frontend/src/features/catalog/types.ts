/**
 * Domain types for the products & services catalog.
 *
 * Mirrors `backend/services/catalog/src/api/schemas.py` and the schema in
 * `docs/catalog-products-services.md`. Money values are plain numbers here;
 * `api.ts` converts the backend's Decimal strings at the boundary.
 */

export type CatalogItemType = 'product' | 'service'
export type CatalogItemStatus = 'draft' | 'active' | 'archived'
export type CatalogCurrency = 'PKR' | 'USD' | 'GBP' | 'SAR' | 'AED'
export type ServiceLocationType = 'on_site' | 'remote' | 'customer_location'
export type ModifierSelectionType = 'single' | 'multiple'

// ---------------------------------------------------------------------------
// Read models
// ---------------------------------------------------------------------------

export interface CatalogCategory {
  id: string
  parentId: string | null
  name: string
  slug: string
  description: string | null
  imageUrl: string | null
  position: number
  isActive: boolean
  createdAt: string
  updatedAt: string
}

export interface CatalogOption {
  id: string
  name: string
  position: number
}

export interface CatalogVariant {
  id: string
  title: string
  optionValues: Record<string, string>
  sku: string | null
  barcode: string | null
  price: number | null
  compareAtPrice: number | null
  costPrice: number | null
  stockQuantity: number | null
  weightGrams: number | null
  durationMinutes: number | null
  attributes: Record<string, unknown>
  isDefault: boolean
  isActive: boolean
  position: number
}

export interface CatalogImage {
  id: string
  variantId: string | null
  url: string
  storagePath: string | null
  altText: string | null
  mimeType: string | null
  width: number | null
  height: number | null
  sizeBytes: number | null
  checksumSha256: string | null
  position: number
  isPrimary: boolean
}

export interface CatalogModifierOption {
  id: string
  name: string
  priceDelta: number
  isDefault: boolean
  isActive: boolean
  position: number
}

export interface CatalogModifierGroup {
  id: string
  name: string
  selectionType: ModifierSelectionType
  isRequired: boolean
  minSelect: number
  maxSelect: number | null
  position: number
  options: CatalogModifierOption[]
}

/** Item columns plus server-derived price/discount fields (no nested rows). */
export interface CatalogItemSummary {
  id: string
  categoryId: string | null
  itemType: CatalogItemType
  name: string
  slug: string
  shortDescription: string | null
  description: string | null
  brand: string | null
  status: CatalogItemStatus
  currency: CatalogCurrency
  taxable: boolean
  taxRate: number | null
  trackInventory: boolean
  requiresShipping: boolean
  isDigital: boolean
  isBookable: boolean
  durationMinutes: number | null
  bufferMinutes: number | null
  locationType: ServiceLocationType | null
  depositRequired: boolean
  depositAmount: number | null
  cancellationPolicy: string | null
  isFeatured: boolean
  tags: string[]
  attributes: Record<string, unknown>
  priceMin: number | null
  priceMax: number | null
  variantCount: number
  hasDiscount: boolean
  createdAt: string
  updatedAt: string
}

/** Full aggregate returned by detail/create/update. */
export interface CatalogItem extends CatalogItemSummary {
  options: CatalogOption[]
  variants: CatalogVariant[]
  images: CatalogImage[]
  modifierGroups: CatalogModifierGroup[]
}

export interface CatalogItemListResult {
  items: CatalogItemSummary[]
  nextCursor: string | null
}

export interface CatalogItemListParams {
  itemType?: CatalogItemType
  status?: CatalogItemStatus
  categoryId?: string
  q?: string
  isFeatured?: boolean
  inStock?: boolean
  includeArchived?: boolean
  cursor?: string
  limit?: number
}

export interface ImageUploadResult {
  url: string
  storagePath: string
  mimeType: string
  sizeBytes: number
  width: number | null
  height: number | null
  checksumSha256: string
}

export interface UploadImageInput {
  file: File
  itemId?: string | null
  variantId?: string | null
}

// ---------------------------------------------------------------------------
// Write models (mirror CatalogItemCreateRequest / UpdateRequest)
// ---------------------------------------------------------------------------

export interface CatalogOptionInput {
  id?: string
  name: string
  position: number
}

export interface CatalogVariantInput {
  id?: string
  title: string
  optionValues: Record<string, string>
  sku: string | null
  barcode: string | null
  price: number | null
  compareAtPrice: number | null
  costPrice: number | null
  stockQuantity: number | null
  weightGrams: number | null
  durationMinutes: number | null
  attributes: Record<string, unknown>
  isDefault: boolean
  isActive: boolean
  position: number
}

export interface CatalogImageInput {
  id?: string
  variantId: string | null
  url: string
  storagePath: string | null
  altText: string | null
  mimeType: string | null
  width: number | null
  height: number | null
  sizeBytes: number | null
  checksumSha256: string | null
  position: number
  isPrimary: boolean
}

export interface CatalogModifierOptionInput {
  id?: string
  name: string
  priceDelta: number
  isDefault: boolean
  isActive: boolean
  position: number
}

export interface CatalogModifierGroupInput {
  id?: string
  name: string
  selectionType: ModifierSelectionType
  isRequired: boolean
  minSelect: number
  maxSelect: number | null
  position: number
  options: CatalogModifierOptionInput[]
}

/**
 * Full aggregate payload. Create drops nulls server-side; PATCH keeps explicit
 * nulls so nullable fields (category, descriptions, tax rate, prices) clear.
 */
export interface CatalogItemInput {
  itemType: CatalogItemType
  name: string
  categoryId: string | null
  shortDescription: string | null
  description: string | null
  brand: string | null
  status: CatalogItemStatus
  currency: CatalogCurrency
  taxable: boolean
  taxRate: number | null
  trackInventory: boolean
  requiresShipping: boolean
  isDigital: boolean
  isBookable: boolean
  durationMinutes: number | null
  bufferMinutes: number | null
  locationType: ServiceLocationType | null
  depositRequired: boolean
  depositAmount: number | null
  cancellationPolicy: string | null
  isFeatured: boolean
  tags: string[]
  attributes: Record<string, unknown>
  options: CatalogOptionInput[]
  variants: CatalogVariantInput[]
  images: CatalogImageInput[]
  modifierGroups: CatalogModifierGroupInput[]
}

export interface CategoryInput {
  name: string
  parentId: string | null
  description: string | null
  imageUrl: string | null
  position: number
  isActive: boolean
}

// ---------------------------------------------------------------------------
// Editor draft models (UI state; `id` is absent for unsaved rows)
// ---------------------------------------------------------------------------

export type CatalogAttributeType = 'text' | 'number' | 'boolean' | 'list'

export interface AttributeRow {
  uid: string
  key: string
  type: CatalogAttributeType
  value: string
}

export interface OptionDraft {
  uid: string
  id?: string
  name: string
  position: number
}

export interface VariantDraft {
  uid: string
  id?: string
  title: string
  optionValues: Record<string, string>
  sku: string
  barcode: string
  price: number | null
  compareAtPrice: number | null
  costPrice: number | null
  stockQuantity: number | null
  weightGrams: number | null
  durationMinutes: number | null
  attributes: AttributeRow[]
  isDefault: boolean
  isActive: boolean
}

export interface ImageDraft {
  uid: string
  id?: string
  variantId: string | null
  url: string
  storagePath: string | null
  altText: string
  mimeType: string | null
  width: number | null
  height: number | null
  sizeBytes: number | null
  checksumSha256: string | null
  isPrimary: boolean
}

export interface ModifierOptionDraft {
  uid: string
  id?: string
  name: string
  priceDelta: number | null
  isDefault: boolean
  isActive: boolean
}

export interface ModifierGroupDraft {
  uid: string
  id?: string
  name: string
  selectionType: ModifierSelectionType
  isRequired: boolean
  minSelect: number | null
  maxSelect: number | null
  options: ModifierOptionDraft[]
}
