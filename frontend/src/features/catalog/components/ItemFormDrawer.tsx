import {
  Alert,
  App as AntApp,
  Button,
  Col,
  Divider,
  Drawer,
  Flex,
  Form,
  Input,
  InputNumber,
  Row,
  Segmented,
  Select,
  Spin,
  Switch,
  Tabs,
  Typography,
} from 'antd'
import type { FormInstance } from 'antd'
import { useEffect, useState } from 'react'
import { ImagesEditor } from '@/features/catalog/components/ImagesEditor'
import { KeyValueEditor } from '@/features/catalog/components/KeyValueEditor'
import { ModifierGroupsEditor } from '@/features/catalog/components/ModifierGroupsEditor'
import { VariantsEditor } from '@/features/catalog/components/VariantsEditor'
import {
  CURRENCY_OPTIONS,
  ITEM_STATUS_OPTIONS,
  ITEM_TYPE_OPTIONS,
  LOCATION_TYPE_OPTIONS,
  PRODUCT_ATTRIBUTE_HINT,
  SERVICE_ATTRIBUTE_HINT,
} from '@/features/catalog/constants'
import {
  imagesFromItem,
  modifierGroupsFromItem,
  optionsFromItem,
  variantsFromItem,
} from '@/features/catalog/draftMappers'
import { attributesToRows, categorySelectOptions } from '@/features/catalog/helpers'
import {
  useCatalogCategories,
  useCatalogItem,
  useCreateCatalogItem,
  useUpdateCatalogItem,
} from '@/features/catalog/hooks'
import { buildItemPayload, createItemFormValues } from '@/features/catalog/payload'
import type { ItemFormValues } from '@/features/catalog/payload'
import type {
  AttributeRow,
  CatalogCategory,
  CatalogItem,
  CatalogItemInput,
  CatalogItemType,
  ImageDraft,
  ModifierGroupDraft,
  OptionDraft,
  VariantDraft,
} from '@/features/catalog/types'
import { getErrorMessage } from '@/lib/api/errors'

interface ItemFormDrawerProps {
  open: boolean
  mode: 'create' | 'edit'
  itemType: CatalogItemType
  itemId: string | null
  onClose: () => void
}

/**
 * Create/edit drawer for a catalog aggregate (item columns, options, variants,
 * images, modifier groups and industry attributes). The Form instance lives
 * here so the Drawer footer can submit the Form rendered by `ItemForm`.
 */
export function ItemFormDrawer({ open, mode, itemType, itemId, onClose }: ItemFormDrawerProps) {
  const { message } = AntApp.useApp()
  const [form] = Form.useForm<ItemFormValues>()
  const isEdit = mode === 'edit'

  const detailQuery = useCatalogItem(isEdit && open ? itemId : null)
  const categoriesQuery = useCatalogCategories()
  const createMutation = useCreateCatalogItem()
  const updateMutation = useUpdateCatalogItem()

  const submitting = createMutation.isPending || updateMutation.isPending
  const item = isEdit ? (detailQuery.data ?? null) : null
  const ready = !isEdit || Boolean(item)
  const categories = categoriesQuery.data ?? []

  const handleClose = () => {
    form.resetFields()
    onClose()
  }

  const handleSubmit = async (payload: CatalogItemInput) => {
    try {
      if (isEdit && itemId) {
        await updateMutation.mutateAsync({ id: itemId, input: payload })
        message.success('Catalog item updated')
      } else {
        await createMutation.mutateAsync(payload)
        message.success(payload.itemType === 'service' ? 'Service added' : 'Product added')
      }
      handleClose()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const title = isEdit
    ? 'Edit catalog item'
    : itemType === 'service'
      ? 'Add service'
      : 'Add product'

  const submitLabel = isEdit
    ? 'Save changes'
    : itemType === 'service'
      ? 'Create service'
      : 'Create product'

  return (
    <Drawer
      open={open}
      title={title}
      width={960}
      destroyOnHidden
      onClose={handleClose}
      footer={
        <Flex justify="flex-end" gap={8}>
          <Button onClick={handleClose} disabled={submitting}>
            Cancel
          </Button>
          <Button
            type="primary"
            loading={submitting}
            disabled={!ready}
            onClick={() => form.submit()}
          >
            {submitLabel}
          </Button>
        </Flex>
      }
    >
      {isEdit && detailQuery.isLoading ? (
        <Flex justify="center" align="center" style={{ minHeight: 240 }}>
          <Spin />
        </Flex>
      ) : isEdit && detailQuery.isError ? (
        <Alert type="error" showIcon message={getErrorMessage(detailQuery.error)} />
      ) : (
        <ItemForm
          key={`${mode}-${itemId ?? itemType}`}
          form={form}
          initialValues={createItemFormValues(item, itemType)}
          item={item}
          categories={categories}
          onFinish={handleSubmit}
        />
      )}
    </Drawer>
  )
}

interface ItemFormProps {
  form: FormInstance<ItemFormValues>
  initialValues: ItemFormValues
  item: CatalogItem | null
  categories: CatalogCategory[]
  onFinish: (payload: CatalogItemInput) => Promise<void> | void
}

function ItemForm({ form, initialValues, item, categories, onFinish }: ItemFormProps) {
  const { message } = AntApp.useApp()

  const [attributes, setAttributes] = useState<AttributeRow[]>(() =>
    attributesToRows(item?.attributes ?? {}),
  )
  const [options, setOptions] = useState<OptionDraft[]>(() => optionsFromItem(item))
  const [variants, setVariants] = useState<VariantDraft[]>(() => variantsFromItem(item, options))
  const [images, setImages] = useState<ImageDraft[]>(() => imagesFromItem(item))
  const [modifierGroups, setModifierGroups] = useState<ModifierGroupDraft[]>(() =>
    modifierGroupsFromItem(item),
  )

  // The parent Form instance survives drawer open/close, so reset it to the
  // freshly mounted initialValues every time this form mounts.
  useEffect(() => {
    form.resetFields()
  }, [form])

  const watched = Form.useWatch([], form)
  const activeType = watched?.itemType ?? initialValues.itemType
  const currency = watched?.currency ?? initialValues.currency
  const taxable = watched?.taxable ?? initialValues.taxable
  const isBookable = watched?.isBookable ?? initialValues.isBookable
  const depositRequired = watched?.depositRequired ?? initialValues.depositRequired
  const isService = activeType === 'service'
  const bookingApplies = isService || isBookable

  const handleValuesChange = (changed: Partial<ItemFormValues>, all: ItemFormValues) => {
    if (changed.itemType === 'service') {
      form.setFieldsValue({
        trackInventory: false,
        requiresShipping: false,
        isBookable: true,
        locationType: all.locationType ?? 'on_site',
      })
    } else if (changed.itemType === 'product') {
      form.setFieldsValue({
        trackInventory: true,
        requiresShipping: true,
        isBookable: false,
      })
    }
  }

  const handleVariantsChange = (next: VariantDraft[]) => {
    setVariants(next)
    const keptIds = new Set(next.flatMap((variant) => (variant.id ? [variant.id] : [])))
    const hasOrphanImage = images.some(
      (image) => image.variantId !== null && !keptIds.has(image.variantId),
    )
    if (hasOrphanImage) {
      setImages(
        images.map((image) =>
          image.variantId !== null && !keptIds.has(image.variantId)
            ? { ...image, variantId: null, isPrimary: false }
            : image,
        ),
      )
    }
  }

  const handleFinish = (values: ItemFormValues) => {
    const payload = buildItemPayload(values, {
      attributes,
      options,
      variants,
      images,
      modifierGroups,
    })
    if (typeof payload === 'string') {
      message.error(payload)
      return
    }
    void onFinish(payload)
  }

  const savedVariants = variants.flatMap((variant) =>
    variant.id ? [{ id: variant.id, title: variant.title.trim() || 'Untitled variant' }] : [],
  )

  const tabItems = [
    {
      key: 'basics',
      label: 'Basics',
      children: (
        <>
          <Row gutter={[16, 0]}>
            <Col xs={24} md={12}>
              <Form.Item name="itemType" label="Catalog type" rules={[{ required: true }]}>
                <Segmented options={ITEM_TYPE_OPTIONS} block />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="status" label="Status" rules={[{ required: true }]}>
                <Select options={ITEM_STATUS_OPTIONS} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item
            name="name"
            label={isService ? 'Service name' : 'Product name'}
            extra={item ? `URL slug: ${item.slug}` : undefined}
            rules={[
              { required: true, whitespace: true, message: 'Name is required' },
              { max: 200, message: 'Name must be 200 characters or fewer' },
            ]}
          >
            <Input
              maxLength={200}
              placeholder={isService ? 'e.g. AC inspection' : 'e.g. Split AC 1.5 ton'}
            />
          </Form.Item>
          <Row gutter={[16, 0]}>
            <Col xs={24} md={12}>
              <Form.Item name="categoryId" label="Category">
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="No category"
                  options={categorySelectOptions(categories)}
                />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="brand"
                label="Brand"
                rules={[{ max: 150, message: 'Brand must be 150 characters or fewer' }]}
              >
                <Input maxLength={150} placeholder="Optional" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="tags" label="Tags">
            <Select
              mode="tags"
              tokenSeparators={[',']}
              suffixIcon={null}
              notFoundContent={null}
              placeholder="Type a tag and press Enter"
            />
          </Form.Item>
          <Form.Item
            name="shortDescription"
            label="Short description"
            rules={[{ max: 500, message: 'Short description must be 500 characters or fewer' }]}
          >
            <Input.TextArea rows={2} maxLength={500} showCount placeholder="Shown in lists" />
          </Form.Item>
          <Form.Item name="description" label="Description">
            <Input.TextArea rows={4} placeholder="Full product or service description" />
          </Form.Item>
          <Form.Item name="isFeatured" label="Featured" valuePropName="checked">
            <Switch />
          </Form.Item>
        </>
      ),
    },
    {
      key: 'pricing',
      label: 'Pricing & variants',
      children: (
        <>
          <Row gutter={[16, 0]}>
            <Col xs={24} md={8}>
              <Form.Item name="currency" label="Currency" rules={[{ required: true }]}>
                <Select options={CURRENCY_OPTIONS} />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item name="taxable" label="Taxable" valuePropName="checked">
                <Switch />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item
                name="taxPercent"
                label="Tax rate (%)"
                extra={
                  taxable
                    ? 'Saved as a fraction — 17% is stored as 0.17.'
                    : 'Turn on taxable to set a tax rate.'
                }
                rules={[
                  { type: 'number', min: 0, max: 100, message: 'Enter a rate between 0 and 100' },
                ]}
              >
                <InputNumber
                  min={0}
                  max={100}
                  step={0.01}
                  precision={2}
                  disabled={!taxable}
                  placeholder="Optional"
                  suffix="%"
                  style={{ width: '100%' }}
                />
              </Form.Item>
            </Col>
          </Row>
          <Divider plain style={{ marginTop: 0 }}>
            Variants, pricing &amp; stock
          </Divider>
          <VariantsEditor
            options={options}
            variants={variants}
            currency={currency}
            onOptionsChange={setOptions}
            onVariantsChange={handleVariantsChange}
          />
        </>
      ),
    },
    {
      key: 'images',
      label: images.length > 0 ? `Images (${images.length})` : 'Images',
      children: (
        <ImagesEditor
          images={images}
          onChange={setImages}
          savedVariants={savedVariants}
          itemId={item?.id ?? null}
        />
      ),
    },
    {
      key: 'modifiers',
      label: 'Modifiers',
      children: (
        <Flex vertical gap={12}>
          <Typography.Text type="secondary">
            Modifier groups add non-stock choices such as size, finish or add-ons. Required groups
            need a selection and single-select groups allow exactly one choice.
          </Typography.Text>
          <ModifierGroupsEditor groups={modifierGroups} onChange={setModifierGroups} />
        </Flex>
      ),
    },
    {
      key: 'details',
      label: 'Details & settings',
      children: (
        <>
          <Row gutter={[16, 0]}>
            <Col xs={24} md={12}>
              <Form.Item
                name="trackInventory"
                label="Track inventory"
                valuePropName="checked"
                extra="Maintain a stock quantity per variant."
              >
                <Switch />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="requiresShipping"
                label="Requires shipping"
                valuePropName="checked"
                extra={isService ? 'Services never require shipping.' : 'For physical products.'}
              >
                <Switch disabled={isService} />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="isDigital"
                label="Digital item"
                valuePropName="checked"
                extra="Delivered digitally without shipment."
              >
                <Switch />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item
                name="isBookable"
                label="Bookable"
                valuePropName="checked"
                extra="Can be scheduled as an appointment or booking."
              >
                <Switch />
              </Form.Item>
            </Col>
          </Row>

          {bookingApplies ? (
            <Row gutter={[16, 0]}>
              <Col xs={24} md={8}>
                <Form.Item
                  name="durationMinutes"
                  label="Duration (minutes)"
                  rules={[{ type: 'number', min: 0, message: 'Duration cannot be negative' }]}
                >
                  <InputNumber
                    min={0}
                    step={1}
                    precision={0}
                    placeholder="Optional"
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item
                  name="bufferMinutes"
                  label="Buffer (minutes)"
                  extra="Time blocked after the service."
                  rules={[{ type: 'number', min: 0, message: 'Buffer cannot be negative' }]}
                >
                  <InputNumber
                    min={0}
                    step={1}
                    precision={0}
                    placeholder="Optional"
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={8}>
                <Form.Item name="locationType" label="Location">
                  <Select
                    allowClear
                    placeholder="Optional"
                    options={LOCATION_TYPE_OPTIONS}
                  />
                </Form.Item>
              </Col>
            </Row>
          ) : null}

          <Row gutter={[16, 0]}>
            <Col xs={24} md={12}>
              <Form.Item name="depositRequired" label="Deposit required" valuePropName="checked">
                <Switch />
              </Form.Item>
            </Col>
            {depositRequired ? (
              <Col xs={24} md={12}>
                <Form.Item
                  name="depositAmount"
                  label={`Deposit amount (${currency})`}
                  rules={[
                    { type: 'number', min: 0, message: 'Deposit cannot be negative' },
                  ]}
                >
                  <InputNumber
                    min={0}
                    step={0.01}
                    precision={2}
                    prefix={currency}
                    placeholder="0.00"
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
            ) : null}
          </Row>

          {bookingApplies || depositRequired ? (
            <Form.Item name="cancellationPolicy" label="Cancellation policy">
              <Input.TextArea
                rows={2}
                placeholder="e.g. Free cancellation up to 24 hours before the appointment"
              />
            </Form.Item>
          ) : null}

          <Divider plain>Industry attributes</Divider>
          <KeyValueEditor
            value={attributes}
            onChange={setAttributes}
            hint={isService ? SERVICE_ATTRIBUTE_HINT : PRODUCT_ATTRIBUTE_HINT}
          />
        </>
      ),
    },
  ]

  return (
    <Form<ItemFormValues>
      form={form}
      layout="vertical"
      initialValues={initialValues}
      requiredMark="optional"
      onFinish={handleFinish}
      onValuesChange={handleValuesChange}
    >
      <Tabs items={tabItems} />
    </Form>
  )
}
