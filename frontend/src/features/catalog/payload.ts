import { rowsToAttributes, validateAttributeRows } from '@/features/catalog/helpers'
import type {
  AttributeRow,
  CatalogCurrency,
  CatalogImageInput,
  CatalogItem,
  CatalogItemInput,
  CatalogItemStatus,
  CatalogItemType,
  CatalogModifierGroupInput,
  CatalogModifierOptionInput,
  CatalogOptionInput,
  CatalogVariantInput,
  ImageDraft,
  ModifierGroupDraft,
  OptionDraft,
  ServiceLocationType,
  VariantDraft,
} from '@/features/catalog/types'

/** Scalar form values; nested rows (options/variants/...) live in drafts. */
export interface ItemFormValues {
  itemType: CatalogItemType
  name: string
  categoryId: string | null
  status: CatalogItemStatus
  brand: string
  currency: CatalogCurrency
  tags: string[]
  shortDescription: string
  description: string
  isFeatured: boolean
  taxable: boolean
  taxPercent: number | null
  trackInventory: boolean
  requiresShipping: boolean
  isDigital: boolean
  isBookable: boolean
  durationMinutes: number | null
  bufferMinutes: number | null
  locationType: ServiceLocationType | null
  depositRequired: boolean
  depositAmount: number | null
  cancellationPolicy: string
}

export interface ItemPayloadDrafts {
  attributes: AttributeRow[]
  options: OptionDraft[]
  variants: VariantDraft[]
  images: ImageDraft[]
  modifierGroups: ModifierGroupDraft[]
}

const IMAGE_URL_PREFIXES = ['http://', 'https://', '/']

class PayloadValidationError extends Error {}

function fail(message: string): never {
  throw new PayloadValidationError(message)
}

function trimmedOrNull(value: string | null | undefined): string | null {
  const trimmed = (value ?? '').trim()
  return trimmed.length > 0 ? trimmed : null
}

function toMoney(value: number | null, label: string, allowNegative = false): number | null {
  if (value === null || value === undefined) {
    return null
  }
  if (!Number.isFinite(value)) {
    fail(`${label} must be a valid amount`)
  }
  if (!allowNegative && value < 0) {
    fail(`${label} cannot be negative`)
  }
  // The API money columns allow at most two decimal places.
  return Math.round(value * 100) / 100
}

function toNonNegativeInt(value: number | null, label: string): number | null {
  if (value === null || value === undefined) {
    return null
  }
  if (!Number.isFinite(value) || value < 0) {
    fail(`${label} must be zero or more`)
  }
  return Math.trunc(value)
}

export function createItemFormValues(
  item: CatalogItem | null,
  itemType: CatalogItemType,
): ItemFormValues {
  if (item) {
    return {
      itemType: item.itemType,
      name: item.name,
      categoryId: item.categoryId,
      status: item.status,
      brand: item.brand ?? '',
      currency: item.currency,
      tags: item.tags,
      shortDescription: item.shortDescription ?? '',
      description: item.description ?? '',
      isFeatured: item.isFeatured,
      taxable: item.taxable,
      taxPercent: item.taxRate === null ? null : Math.round(item.taxRate * 10000) / 100,
      trackInventory: item.trackInventory,
      requiresShipping: item.requiresShipping,
      isDigital: item.isDigital,
      isBookable: item.isBookable,
      durationMinutes: item.durationMinutes,
      bufferMinutes: item.bufferMinutes,
      locationType: item.locationType,
      depositRequired: item.depositRequired,
      depositAmount: item.depositAmount,
      cancellationPolicy: item.cancellationPolicy ?? '',
    }
  }

  const isService = itemType === 'service'
  return {
    itemType,
    name: '',
    categoryId: null,
    status: 'draft',
    brand: '',
    currency: 'PKR',
    tags: [],
    shortDescription: '',
    description: '',
    isFeatured: false,
    taxable: true,
    taxPercent: null,
    trackInventory: !isService,
    requiresShipping: !isService,
    isDigital: false,
    isBookable: isService,
    durationMinutes: null,
    bufferMinutes: null,
    locationType: isService ? 'on_site' : null,
    depositRequired: false,
    depositAmount: null,
    cancellationPolicy: '',
  }
}

/**
 * Converts the editor state into the aggregate payload. Returns the payload or
 * a user-facing validation message that mirrors the backend invariants in
 * `backend/services/catalog/src/services/catalog_service.py`.
 */
export function buildItemPayload(
  values: ItemFormValues,
  drafts: ItemPayloadDrafts,
): CatalogItemInput | string {
  try {
    return buildPayloadOrThrow(values, drafts)
  } catch (error) {
    if (error instanceof PayloadValidationError) {
      return error.message
    }
    throw error
  }
}

function buildPayloadOrThrow(values: ItemFormValues, drafts: ItemPayloadDrafts): CatalogItemInput {
  const itemType: CatalogItemType = values.itemType === 'service' ? 'service' : 'product'
  const isService = itemType === 'service'

  const name = values.name.trim()
  if (!name) {
    fail('Name is required')
  }
  if (name.length > 200) {
    fail('Name must be 200 characters or fewer')
  }

  const attributeError = validateAttributeRows(drafts.attributes)
  if (attributeError) {
    fail(attributeError)
  }

  // -------------------------------------------------------------------------
  // Options + variants
  // -------------------------------------------------------------------------

  const optionInputs: CatalogOptionInput[] = []
  const optionNameByUid = new Map<string, string>()
  const seenOptionNames = new Set<string>()

  drafts.options.forEach((option, index) => {
    const optionName = option.name.trim()
    if (!optionName) {
      fail(`Option ${index + 1} needs a name`)
    }
    if (optionName.length > 80) {
      fail(`Option "${optionName}" must be 80 characters or fewer`)
    }
    const folded = optionName.toLowerCase()
    if (seenOptionNames.has(folded)) {
      fail(`Duplicate option name "${optionName}"`)
    }
    seenOptionNames.add(folded)
    optionNameByUid.set(option.uid, optionName)
    optionInputs.push({ id: option.id, name: optionName, position: index })
  })

  if (drafts.variants.length === 0) {
    fail('Add at least one variant')
  }

  const variantInputs: CatalogVariantInput[] = []
  const seenVariantTitles = new Set<string>()
  const seenSkus = new Set<string>()
  let defaultCount = 0

  drafts.variants.forEach((variant, index) => {
    const label = `Variant ${index + 1}`
    let title = variant.title.trim()
    if (!title) {
      if (drafts.variants.length === 1 && optionInputs.length === 0) {
        title = 'Default'
      } else {
        fail(`${label} needs a title`)
      }
    }
    if (title.length > 200) {
      fail(`Variant title "${title}" must be 200 characters or fewer`)
    }
    const foldedTitle = title.toLowerCase()
    if (seenVariantTitles.has(foldedTitle)) {
      fail(`Duplicate variant title "${title}"`)
    }
    seenVariantTitles.add(foldedTitle)

    const optionValues: Record<string, string> = {}
    for (const option of drafts.options) {
      const optionName = optionNameByUid.get(option.uid)
      if (!optionName) {
        continue
      }
      const selected = (variant.optionValues[option.uid] ?? '').trim()
      if (!selected) {
        fail(`"${title}" needs a value for option "${optionName}"`)
      }
      optionValues[optionName] = selected
    }

    const sku = variant.sku.trim().toUpperCase()
    if (sku.length > 100) {
      fail(`SKU for "${title}" must be 100 characters or fewer`)
    }
    if (sku) {
      if (seenSkus.has(sku)) {
        fail(`Duplicate SKU "${sku}"`)
      }
      seenSkus.add(sku)
    }

    const barcode = variant.barcode.trim()
    if (barcode.length > 64) {
      fail(`Barcode for "${title}" must be 64 characters or fewer`)
    }

    const price = toMoney(variant.price, `Price for "${title}"`)
    const compareAtPrice = toMoney(variant.compareAtPrice, `Compare-at price for "${title}"`)
    const costPrice = toMoney(variant.costPrice, `Cost price for "${title}"`)
    if (price !== null && compareAtPrice !== null && compareAtPrice < price) {
      fail(`Compare-at price for "${title}" must be at least its price`)
    }

    const variantAttributeError = validateAttributeRows(variant.attributes)
    if (variantAttributeError) {
      fail(`${title}: ${variantAttributeError}`)
    }

    if (variant.isDefault) {
      defaultCount += 1
    }

    variantInputs.push({
      id: variant.id,
      title,
      optionValues,
      sku: sku || null,
      barcode: barcode || null,
      price,
      compareAtPrice,
      costPrice,
      stockQuantity: toNonNegativeInt(variant.stockQuantity, `Stock for "${title}"`),
      weightGrams: toNonNegativeInt(variant.weightGrams, `Weight for "${title}"`),
      durationMinutes: toNonNegativeInt(variant.durationMinutes, `Duration for "${title}"`),
      attributes: rowsToAttributes(variant.attributes),
      isDefault: variant.isDefault,
      isActive: variant.isActive !== false,
      position: index,
    })
  })

  if (defaultCount > 1) {
    fail('Only one variant can be the default')
  }
  if (defaultCount === 0) {
    const first = variantInputs[0]
    if (first) {
      first.isDefault = true
    }
  }

  // -------------------------------------------------------------------------
  // Images
  // -------------------------------------------------------------------------

  const variantIdsWithServerId = new Set(
    variantInputs.flatMap((variant) => (variant.id ? [variant.id] : [])),
  )
  const primaryScopes = new Set<string>()
  const imageInputs: CatalogImageInput[] = []

  drafts.images.forEach((image, index) => {
    const url = image.url.trim()
    if (!url) {
      fail(`Image ${index + 1} is missing a URL`)
    }
    if (!IMAGE_URL_PREFIXES.some((prefix) => url.startsWith(prefix))) {
      fail(`Image ${index + 1} must use an http(s):// or / URL`)
    }
    const altText = image.altText.trim()
    if (altText.length > 255) {
      fail(`Alt text for image ${index + 1} must be 255 characters or fewer`)
    }

    // Variant images require a saved variant row; fall back to item level when
    // the variant was removed while the drawer was open.
    let variantId = image.variantId
    if (variantId !== null && !variantIdsWithServerId.has(variantId)) {
      variantId = null
    }
    if (image.isPrimary) {
      const scope = variantId ?? 'item'
      if (primaryScopes.has(scope)) {
        fail('Only one primary image is allowed per item and per variant')
      }
      primaryScopes.add(scope)
    }

    imageInputs.push({
      id: image.id,
      variantId,
      url,
      storagePath: image.storagePath,
      altText: altText || null,
      mimeType: image.mimeType,
      width: image.width,
      height: image.height,
      sizeBytes: image.sizeBytes,
      checksumSha256: image.checksumSha256,
      position: index,
      isPrimary: image.isPrimary,
    })
  })

  // -------------------------------------------------------------------------
  // Modifier groups
  // -------------------------------------------------------------------------

  const seenGroupNames = new Set<string>()
  const modifierGroupInputs: CatalogModifierGroupInput[] = []

  drafts.modifierGroups.forEach((group, groupIndex) => {
    const groupName = group.name.trim()
    if (!groupName) {
      fail(`Modifier group ${groupIndex + 1} needs a name`)
    }
    if (groupName.length > 100) {
      fail(`Modifier group "${groupName}" must be 100 characters or fewer`)
    }
    const foldedGroup = groupName.toLowerCase()
    if (seenGroupNames.has(foldedGroup)) {
      fail(`Duplicate modifier group "${groupName}"`)
    }
    seenGroupNames.add(foldedGroup)

    const isSingle = group.selectionType !== 'multiple'
    const isRequired = Boolean(group.isRequired)
    const rawMin = toNonNegativeInt(group.minSelect, `Min select for "${groupName}"`) ?? 0
    const minSelect = isSingle
      ? isRequired
        ? 1
        : Math.min(rawMin, 1)
      : Math.max(rawMin, isRequired ? 1 : 0)
    const rawMax = isSingle
      ? 1
      : toNonNegativeInt(group.maxSelect, `Max select for "${groupName}"`)
    if (!isSingle && rawMax !== null && rawMax < minSelect) {
      fail(`Max select for "${groupName}" cannot be less than min select`)
    }

    if (group.options.length === 0) {
      fail(`"${groupName}" needs at least one option`)
    }

    const seenModifierOptions = new Set<string>()
    const groupOptionInputs: CatalogModifierOptionInput[] = []
    group.options.forEach((option, optionIndex) => {
      const optionName = option.name.trim()
      if (!optionName) {
        fail(`Option ${optionIndex + 1} in "${groupName}" needs a name`)
      }
      if (optionName.length > 100) {
        fail(`Option "${optionName}" in "${groupName}" must be 100 characters or fewer`)
      }
      const foldedOption = optionName.toLowerCase()
      if (seenModifierOptions.has(foldedOption)) {
        fail(`Duplicate option "${optionName}" in "${groupName}"`)
      }
      seenModifierOptions.add(foldedOption)

      const priceDelta =
        toMoney(option.priceDelta, `Price change for "${optionName}"`, true) ?? 0
      groupOptionInputs.push({
        id: option.id,
        name: optionName,
        priceDelta,
        isDefault: Boolean(option.isDefault),
        isActive: option.isActive !== false,
        position: optionIndex,
      })
    })

    modifierGroupInputs.push({
      id: group.id,
      name: groupName,
      selectionType: isSingle ? 'single' : 'multiple',
      isRequired,
      minSelect,
      maxSelect: rawMax,
      position: groupIndex,
      options: groupOptionInputs,
    })
  })

  // -------------------------------------------------------------------------
  // Scalar fields
  // -------------------------------------------------------------------------

  const taxable = Boolean(values.taxable)
  const taxPercent = values.taxPercent ?? null
  let taxRate: number | null = null
  if (taxable && taxPercent !== null) {
    if (!Number.isFinite(taxPercent) || taxPercent < 0 || taxPercent > 100) {
      fail('Tax rate must be between 0 and 100')
    }
    taxRate = Math.round(taxPercent * 100) / 10000
  }

  const isBookable = Boolean(values.isBookable)
  const bookingApplies = isService || isBookable
  const durationMinutes = toNonNegativeInt(values.durationMinutes, 'Duration')
  const bufferMinutes = toNonNegativeInt(values.bufferMinutes, 'Buffer time')

  const depositRequired = Boolean(values.depositRequired)
  let depositAmount: number | null = null
  if (depositRequired) {
    depositAmount = toMoney(values.depositAmount, 'Deposit amount')
    if (depositAmount === null) {
      fail('Enter the deposit amount')
    }
  }

  const tags = Array.from(
    new Set(
      (values.tags ?? []).map((tag) => tag.trim()).filter((tag) => tag.length > 0),
    ),
  )

  return {
    itemType,
    name,
    categoryId: trimmedOrNull(values.categoryId),
    shortDescription: trimmedOrNull(values.shortDescription),
    description: trimmedOrNull(values.description),
    brand: trimmedOrNull(values.brand),
    status: values.status,
    currency: values.currency,
    taxable,
    taxRate,
    trackInventory: Boolean(values.trackInventory),
    requiresShipping: isService ? false : Boolean(values.requiresShipping),
    isDigital: Boolean(values.isDigital),
    isBookable,
    durationMinutes: bookingApplies ? durationMinutes : null,
    bufferMinutes: bookingApplies ? bufferMinutes : null,
    locationType: bookingApplies ? (values.locationType ?? null) : null,
    depositRequired,
    depositAmount,
    cancellationPolicy: trimmedOrNull(values.cancellationPolicy),
    isFeatured: Boolean(values.isFeatured),
    tags,
    attributes: rowsToAttributes(drafts.attributes),
    options: optionInputs,
    variants: variantInputs,
    images: imageInputs,
    modifierGroups: modifierGroupInputs,
  }
}
