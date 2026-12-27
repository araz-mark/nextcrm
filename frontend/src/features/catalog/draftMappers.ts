import { attributesToRows, newDraftKey } from '@/features/catalog/helpers'
import type {
  CatalogItem,
  ImageDraft,
  ModifierGroupDraft,
  ModifierOptionDraft,
  OptionDraft,
  VariantDraft,
} from '@/features/catalog/types'

export function createOptionDraft(): OptionDraft {
  return { uid: newDraftKey(), name: '', position: 0 }
}

export function createVariantDraft(isDefault: boolean): VariantDraft {
  return {
    uid: newDraftKey(),
    title: '',
    optionValues: {},
    sku: '',
    barcode: '',
    price: null,
    compareAtPrice: null,
    costPrice: null,
    stockQuantity: null,
    weightGrams: null,
    durationMinutes: null,
    attributes: [],
    isDefault,
    isActive: true,
  }
}

export function createImageDraft(partial: Partial<ImageDraft> = {}): ImageDraft {
  return {
    uid: newDraftKey(),
    variantId: null,
    url: '',
    storagePath: null,
    altText: '',
    mimeType: null,
    width: null,
    height: null,
    sizeBytes: null,
    checksumSha256: null,
    isPrimary: false,
    ...partial,
  }
}

export function createModifierOptionDraft(): ModifierOptionDraft {
  return { uid: newDraftKey(), name: '', priceDelta: 0, isDefault: false, isActive: true }
}

export function createModifierGroupDraft(): ModifierGroupDraft {
  return {
    uid: newDraftKey(),
    name: '',
    selectionType: 'single',
    isRequired: false,
    minSelect: 0,
    maxSelect: null,
    options: [createModifierOptionDraft()],
  }
}

export function optionsFromItem(item: CatalogItem | null): OptionDraft[] {
  if (!item) {
    return []
  }
  return item.options.map((option) => ({
    uid: newDraftKey(),
    id: option.id,
    name: option.name,
    position: option.position,
  }))
}

export function variantsFromItem(
  item: CatalogItem | null,
  options: OptionDraft[],
): VariantDraft[] {
  if (!item || item.variants.length === 0) {
    return [createVariantDraft(true)]
  }
  return item.variants.map((variant) => {
    // Variant option values are keyed by option draft uid while editing; the
    // API stores them keyed by option name.
    const optionValues: Record<string, string> = {}
    for (const option of options) {
      optionValues[option.uid] = variant.optionValues[option.name] ?? ''
    }
    return {
      uid: newDraftKey(),
      id: variant.id,
      title: variant.title,
      optionValues,
      sku: variant.sku ?? '',
      barcode: variant.barcode ?? '',
      price: variant.price,
      compareAtPrice: variant.compareAtPrice,
      costPrice: variant.costPrice,
      stockQuantity: variant.stockQuantity,
      weightGrams: variant.weightGrams,
      durationMinutes: variant.durationMinutes,
      attributes: attributesToRows(variant.attributes),
      isDefault: variant.isDefault,
      isActive: variant.isActive,
    }
  })
}

export function imagesFromItem(item: CatalogItem | null): ImageDraft[] {
  if (!item) {
    return []
  }
  return item.images.map((image) => ({
    uid: newDraftKey(),
    id: image.id,
    variantId: image.variantId,
    url: image.url,
    storagePath: image.storagePath,
    altText: image.altText ?? '',
    mimeType: image.mimeType,
    width: image.width,
    height: image.height,
    sizeBytes: image.sizeBytes,
    checksumSha256: image.checksumSha256,
    isPrimary: image.isPrimary,
  }))
}

export function modifierGroupsFromItem(item: CatalogItem | null): ModifierGroupDraft[] {
  if (!item) {
    return []
  }
  return item.modifierGroups.map((group) => ({
    uid: newDraftKey(),
    id: group.id,
    name: group.name,
    selectionType: group.selectionType,
    isRequired: group.isRequired,
    minSelect: group.minSelect,
    maxSelect: group.maxSelect,
    options: group.options.map((option) => ({
      uid: newDraftKey(),
      id: option.id,
      name: option.name,
      priceDelta: option.priceDelta,
      isDefault: option.isDefault,
      isActive: option.isActive,
    })),
  }))
}
