import type {
  CatalogCategory,
  CatalogCurrency,
  CatalogImage,
  CatalogItem,
  CatalogItemInput,
  CatalogItemListParams,
  CatalogItemListResult,
  CatalogItemStatus,
  CatalogItemSummary,
  CatalogItemType,
  CatalogModifierGroup,
  CatalogModifierOption,
  CatalogOption,
  CatalogVariant,
  CategoryInput,
  ImageUploadResult,
  ModifierSelectionType,
  ServiceLocationType,
  UploadImageInput,
} from '@/features/catalog/types'
import { endpoints } from '@/lib/api/endpoints'
import { http } from '@/lib/api/http'

/**
 * Transport for `backend/services/catalog` (mounted at `/api/v1/catalog`).
 *
 * Reads are open to every tenant member; writes (item/category CRUD and image
 * upload) are admin-only. Payloads are camelCase and camelCase -> snake_case
 * conversion happens in `http.ts`; `attributes` and `option_values` maps are
 * treated as opaque so domain keys (option names, attribute keys) survive.
 */

// ---------------------------------------------------------------------------
// Wire shapes (backend payloads after the camelCase transform)
// ---------------------------------------------------------------------------

interface WireCategory {
  id: string
  parentId?: string | null
  name: string
  slug: string
  description?: string | null
  imageUrl?: string | null
  position?: unknown
  isActive?: boolean
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireOption {
  id: string
  name: string
  position?: unknown
}

interface WireVariant {
  id: string
  title: string
  optionValues?: unknown
  sku?: string | null
  barcode?: string | null
  price?: unknown
  compareAtPrice?: unknown
  costPrice?: unknown
  stockQuantity?: unknown
  weightGrams?: unknown
  durationMinutes?: unknown
  attributes?: unknown
  isDefault?: boolean
  isActive?: boolean
  position?: unknown
}

interface WireImage {
  id: string
  variantId?: string | null
  url: string
  storagePath?: string | null
  altText?: string | null
  mimeType?: string | null
  width?: unknown
  height?: unknown
  sizeBytes?: unknown
  checksumSha256?: string | null
  position?: unknown
  isPrimary?: boolean
}

interface WireModifierOption {
  id: string
  name: string
  priceDelta?: unknown
  isDefault?: boolean
  isActive?: boolean
  position?: unknown
}

interface WireModifierGroup {
  id: string
  name: string
  selectionType?: string
  isRequired?: boolean
  minSelect?: unknown
  maxSelect?: unknown
  position?: unknown
  options?: WireModifierOption[]
}

interface WireItem {
  id: string
  categoryId?: string | null
  itemType?: string
  name: string
  slug: string
  shortDescription?: string | null
  description?: string | null
  brand?: string | null
  status?: string
  currency?: string
  taxable?: boolean
  taxRate?: unknown
  trackInventory?: boolean
  requiresShipping?: boolean
  isDigital?: boolean
  isBookable?: boolean
  durationMinutes?: unknown
  bufferMinutes?: unknown
  locationType?: string | null
  depositRequired?: boolean
  depositAmount?: unknown
  cancellationPolicy?: string | null
  isFeatured?: boolean
  tags?: unknown
  attributes?: unknown
  priceMin?: unknown
  priceMax?: unknown
  variantCount?: unknown
  hasDiscount?: boolean
  createdAt?: string | null
  updatedAt?: string | null
}

interface WireItemDetail extends WireItem {
  options?: WireOption[]
  variants?: WireVariant[]
  images?: WireImage[]
  modifierGroups?: WireModifierGroup[]
}

interface WireItemList {
  items?: WireItem[]
  nextCursor?: string | null
}

interface WireUpload {
  url: string
  storagePath: string
  mimeType: string
  sizeBytes?: unknown
  width?: unknown
  height?: unknown
  checksumSha256: string
}

// ---------------------------------------------------------------------------
// Normalizers (Decimal columns can arrive as strings or numbers)
// ---------------------------------------------------------------------------

function toNumber(value: unknown): number | null {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null
  }
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

function toInt(value: unknown, fallback: number): number {
  return toNumber(value) ?? fallback
}

function toOptionalText(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null
}

function toStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return []
  }
  return value.filter((entry): entry is string => typeof entry === 'string')
}

function toStringRecord(value: unknown): Record<string, string> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    return {}
  }
  const result: Record<string, string> = {}
  for (const [key, entry] of Object.entries(value as Record<string, unknown>)) {
    result[key] = entry === null || entry === undefined ? '' : String(entry)
  }
  return result
}

function toAttributeRecord(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    return {}
  }
  return { ...(value as Record<string, unknown>) }
}

function asItemType(value: unknown): CatalogItemType {
  return value === 'service' ? 'service' : 'product'
}

function asStatus(value: unknown): CatalogItemStatus {
  return value === 'active' || value === 'archived' ? value : 'draft'
}

function asCurrency(value: unknown): CatalogCurrency {
  return value === 'USD' || value === 'GBP' || value === 'SAR' || value === 'AED' ? value : 'PKR'
}

function asLocationType(value: unknown): ServiceLocationType | null {
  return value === 'on_site' || value === 'remote' || value === 'customer_location' ? value : null
}

function asSelectionType(value: unknown): ModifierSelectionType {
  return value === 'multiple' ? 'multiple' : 'single'
}

function toCategory(wire: WireCategory): CatalogCategory {
  return {
    id: wire.id,
    parentId: wire.parentId ?? null,
    name: wire.name,
    slug: wire.slug,
    description: toOptionalText(wire.description),
    imageUrl: toOptionalText(wire.imageUrl),
    position: toInt(wire.position, 0),
    isActive: wire.isActive !== false,
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toOption(wire: WireOption): CatalogOption {
  return { id: wire.id, name: wire.name, position: toInt(wire.position, 0) }
}

function toVariant(wire: WireVariant): CatalogVariant {
  return {
    id: wire.id,
    title: wire.title,
    optionValues: toStringRecord(wire.optionValues),
    sku: toOptionalText(wire.sku),
    barcode: toOptionalText(wire.barcode),
    price: toNumber(wire.price),
    compareAtPrice: toNumber(wire.compareAtPrice),
    costPrice: toNumber(wire.costPrice),
    stockQuantity: toNumber(wire.stockQuantity),
    weightGrams: toNumber(wire.weightGrams),
    durationMinutes: toNumber(wire.durationMinutes),
    attributes: toAttributeRecord(wire.attributes),
    isDefault: Boolean(wire.isDefault),
    isActive: wire.isActive !== false,
    position: toInt(wire.position, 0),
  }
}

function toImage(wire: WireImage): CatalogImage {
  return {
    id: wire.id,
    variantId: wire.variantId ?? null,
    url: wire.url,
    storagePath: toOptionalText(wire.storagePath),
    altText: toOptionalText(wire.altText),
    mimeType: toOptionalText(wire.mimeType),
    width: toNumber(wire.width),
    height: toNumber(wire.height),
    sizeBytes: toNumber(wire.sizeBytes),
    checksumSha256: toOptionalText(wire.checksumSha256),
    position: toInt(wire.position, 0),
    isPrimary: Boolean(wire.isPrimary),
  }
}

function toModifierOption(wire: WireModifierOption): CatalogModifierOption {
  return {
    id: wire.id,
    name: wire.name,
    priceDelta: toNumber(wire.priceDelta) ?? 0,
    isDefault: Boolean(wire.isDefault),
    isActive: wire.isActive !== false,
    position: toInt(wire.position, 0),
  }
}

function toModifierGroup(wire: WireModifierGroup): CatalogModifierGroup {
  return {
    id: wire.id,
    name: wire.name,
    selectionType: asSelectionType(wire.selectionType),
    isRequired: Boolean(wire.isRequired),
    minSelect: toInt(wire.minSelect, 0),
    maxSelect: toNumber(wire.maxSelect),
    position: toInt(wire.position, 0),
    options: (wire.options ?? []).map(toModifierOption),
  }
}

function toSummary(wire: WireItem): CatalogItemSummary {
  return {
    id: wire.id,
    categoryId: wire.categoryId ?? null,
    itemType: asItemType(wire.itemType),
    name: wire.name,
    slug: wire.slug,
    shortDescription: toOptionalText(wire.shortDescription),
    description: toOptionalText(wire.description),
    brand: toOptionalText(wire.brand),
    status: asStatus(wire.status),
    currency: asCurrency(wire.currency),
    taxable: wire.taxable !== false,
    taxRate: toNumber(wire.taxRate),
    trackInventory: Boolean(wire.trackInventory),
    requiresShipping: Boolean(wire.requiresShipping),
    isDigital: Boolean(wire.isDigital),
    isBookable: Boolean(wire.isBookable),
    durationMinutes: toNumber(wire.durationMinutes),
    bufferMinutes: toNumber(wire.bufferMinutes),
    locationType: asLocationType(wire.locationType),
    depositRequired: Boolean(wire.depositRequired),
    depositAmount: toNumber(wire.depositAmount),
    cancellationPolicy: toOptionalText(wire.cancellationPolicy),
    isFeatured: Boolean(wire.isFeatured),
    tags: toStringList(wire.tags),
    attributes: toAttributeRecord(wire.attributes),
    priceMin: toNumber(wire.priceMin),
    priceMax: toNumber(wire.priceMax),
    variantCount: toInt(wire.variantCount, 0),
    hasDiscount: Boolean(wire.hasDiscount),
    createdAt: wire.createdAt ?? '',
    updatedAt: wire.updatedAt ?? '',
  }
}

function toItem(wire: WireItemDetail): CatalogItem {
  return {
    ...toSummary(wire),
    options: (wire.options ?? []).map(toOption),
    variants: (wire.variants ?? []).map(toVariant),
    images: (wire.images ?? []).map(toImage),
    modifierGroups: (wire.modifierGroups ?? []).map(toModifierGroup),
  }
}

// ---------------------------------------------------------------------------
// Items
// ---------------------------------------------------------------------------

export async function listCatalogItems(
  params: CatalogItemListParams,
): Promise<CatalogItemListResult> {
  const response = await http.get<WireItemList>(endpoints.catalog.items, {
    params: {
      itemType: params.itemType,
      status: params.status,
      categoryId: params.categoryId,
      q: params.q,
      isFeatured: params.isFeatured,
      inStock: params.inStock,
      includeArchived: params.includeArchived,
      cursor: params.cursor,
      limit: params.limit,
    },
  })
  return {
    items: (response.items ?? []).map(toSummary),
    nextCursor: response.nextCursor ?? null,
  }
}

export async function getCatalogItem(id: string): Promise<CatalogItem> {
  const item = await http.get<WireItemDetail>(endpoints.catalog.item(id))
  return toItem(item)
}

export async function createCatalogItem(input: CatalogItemInput): Promise<CatalogItem> {
  const created = await http.post<WireItemDetail>(endpoints.catalog.items, input)
  return toItem(created)
}

export async function updateCatalogItem(
  id: string,
  input: CatalogItemInput,
): Promise<CatalogItem> {
  const updated = await http.patch<WireItemDetail>(endpoints.catalog.item(id), input)
  return toItem(updated)
}

export async function deleteCatalogItem(id: string): Promise<void> {
  await http.delete<{ message: string; itemId: string }>(endpoints.catalog.item(id))
}

// ---------------------------------------------------------------------------
// Images
// ---------------------------------------------------------------------------

export async function uploadCatalogImage(input: UploadImageInput): Promise<ImageUploadResult> {
  const formData = new FormData()
  formData.append('file', input.file)
  // Form field names are already snake_case; `http.upload` sends FormData as-is.
  if (input.itemId) {
    formData.append('item_id', input.itemId)
  }
  if (input.variantId) {
    formData.append('variant_id', input.variantId)
  }
  const uploaded = await http.upload<WireUpload>(endpoints.catalog.images, formData)
  return {
    url: uploaded.url,
    storagePath: uploaded.storagePath,
    mimeType: uploaded.mimeType,
    sizeBytes: toInt(uploaded.sizeBytes, 0),
    width: toNumber(uploaded.width),
    height: toNumber(uploaded.height),
    checksumSha256: uploaded.checksumSha256,
  }
}

// ---------------------------------------------------------------------------
// Categories
// ---------------------------------------------------------------------------

export async function listCatalogCategories(): Promise<CatalogCategory[]> {
  const response = await http.get<{ items?: WireCategory[] }>(endpoints.catalog.categories)
  return (response.items ?? []).map(toCategory)
}

export async function createCatalogCategory(input: CategoryInput): Promise<CatalogCategory> {
  const created = await http.post<WireCategory>(endpoints.catalog.categories, {
    name: input.name.trim(),
    parentId: input.parentId,
    description: input.description,
    imageUrl: input.imageUrl,
    position: input.position,
    isActive: input.isActive,
  })
  return toCategory(created)
}

export async function updateCatalogCategory(
  id: string,
  input: CategoryInput,
): Promise<CatalogCategory> {
  // Explicit nulls clear parent/description/image; omitted fields stay untouched.
  const updated = await http.patch<WireCategory>(endpoints.catalog.category(id), {
    name: input.name.trim(),
    parentId: input.parentId,
    description: input.description,
    imageUrl: input.imageUrl,
    position: input.position,
    isActive: input.isActive,
  })
  return toCategory(updated)
}

export async function deleteCatalogCategory(id: string): Promise<void> {
  await http.delete<{ message: string; categoryId: string }>(endpoints.catalog.category(id))
}
