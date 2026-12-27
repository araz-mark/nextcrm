import type {
  CatalogAttributeType,
  CatalogCurrency,
  CatalogItemStatus,
  CatalogItemType,
  ModifierSelectionType,
  ServiceLocationType,
} from '@/features/catalog/types'

export const CURRENCY_OPTIONS: { value: CatalogCurrency; label: string }[] = [
  { value: 'PKR', label: 'PKR — Pakistani Rupee' },
  { value: 'USD', label: 'USD — US Dollar' },
  { value: 'GBP', label: 'GBP — British Pound' },
  { value: 'SAR', label: 'SAR — Saudi Riyal' },
  { value: 'AED', label: 'AED — UAE Dirham' },
]

export const ITEM_TYPE_OPTIONS: { value: CatalogItemType; label: string }[] = [
  { value: 'product', label: 'Product' },
  { value: 'service', label: 'Service' },
]

export const ITEM_STATUS_OPTIONS: { value: CatalogItemStatus; label: string }[] = [
  { value: 'draft', label: 'Draft' },
  { value: 'active', label: 'Active' },
  { value: 'archived', label: 'Archived' },
]

export const LOCATION_TYPE_OPTIONS: { value: ServiceLocationType; label: string }[] = [
  { value: 'on_site', label: 'On site' },
  { value: 'remote', label: 'Remote' },
  { value: 'customer_location', label: 'At customer location' },
]

export const SELECTION_TYPE_OPTIONS: { value: ModifierSelectionType; label: string }[] = [
  { value: 'single', label: 'Single select' },
  { value: 'multiple', label: 'Multiple select' },
]

export const ATTRIBUTE_TYPE_OPTIONS: { value: CatalogAttributeType; label: string }[] = [
  { value: 'text', label: 'Text' },
  { value: 'number', label: 'Number' },
  { value: 'boolean', label: 'Yes / No' },
  { value: 'list', label: 'List (comma separated)' },
]

export const PRODUCT_ATTRIBUTE_HINT =
  'Examples: weight, dimensions, color, material, warranty_months, origin.'

export const SERVICE_ATTRIBUTE_HINT =
  'Examples: location, documents_needed, turnaround_days, prep_minutes, calories, allergens.'

export const ALLOWED_IMAGE_EXTENSIONS = ['jpg', 'jpeg', 'png', 'gif', 'webp']
export const MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024
