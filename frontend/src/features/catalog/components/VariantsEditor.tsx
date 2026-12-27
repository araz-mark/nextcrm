import {
  ApartmentOutlined,
  ArrowDownOutlined,
  ArrowUpOutlined,
  DeleteOutlined,
  PlusOutlined,
} from '@ant-design/icons'
import {
  App as AntApp,
  Button,
  Card,
  Col,
  Collapse,
  Flex,
  Input,
  InputNumber,
  Row,
  Select,
  Switch,
  Typography,
} from 'antd'
import { useState } from 'react'
import { Field } from '@/features/catalog/components/Field'
import { KeyValueEditor } from '@/features/catalog/components/KeyValueEditor'
import { createOptionDraft, createVariantDraft } from '@/features/catalog/draftMappers'
import type { CatalogCurrency, OptionDraft, VariantDraft } from '@/features/catalog/types'

interface VariantsEditorProps {
  options: OptionDraft[]
  variants: VariantDraft[]
  currency: CatalogCurrency
  onOptionsChange: (options: OptionDraft[]) => void
  onVariantsChange: (variants: VariantDraft[]) => void
}

const MAX_OPTIONS = 3

function readNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === '') {
    return null
  }
  const parsed = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

/** Variant option values are keyed by option draft `uid` while editing. */
function matchesOptionValues(
  existing: Record<string, string>,
  target: Record<string, string>,
): boolean {
  const existingKeys = Object.keys(existing)
  if (existingKeys.length !== Object.keys(target).length) {
    return false
  }
  return existingKeys.every((key) => existing[key] === target[key])
}

/**
 * Matrix editor for variant options (max 3) and SKU-level rows. Option values
 * are stored against the option's draft uid so renaming an option never loses
 * the values already typed on variants.
 */
export function VariantsEditor({
  options,
  variants,
  currency,
  onOptionsChange,
  onVariantsChange,
}: VariantsEditorProps) {
  const { message } = AntApp.useApp()
  const [matrixValues, setMatrixValues] = useState<Record<string, string[]>>({})

  const updateOption = (uid: string, patch: Partial<OptionDraft>) => {
    onOptionsChange(options.map((option) => (option.uid === uid ? { ...option, ...patch } : option)))
  }

  const addOption = () => {
    if (options.length >= MAX_OPTIONS) {
      message.warning(`An item can have at most ${MAX_OPTIONS} variant options`)
      return
    }
    onOptionsChange([...options, createOptionDraft()])
  }

  const removeOption = (uid: string) => {
    onOptionsChange(options.filter((option) => option.uid !== uid))
    onVariantsChange(
      variants.map((variant) => {
        if (!(uid in variant.optionValues)) {
          return variant
        }
        const nextValues = { ...variant.optionValues }
        delete nextValues[uid]
        return { ...variant, optionValues: nextValues }
      }),
    )
    setMatrixValues((previous) => {
      if (!(uid in previous)) {
        return previous
      }
      const next = { ...previous }
      delete next[uid]
      return next
    })
  }

  const updateVariant = (uid: string, patch: Partial<VariantDraft>) => {
    onVariantsChange(
      variants.map((variant) => (variant.uid === uid ? { ...variant, ...patch } : variant)),
    )
  }

  const setDefaultVariant = (uid: string) => {
    onVariantsChange(variants.map((variant) => ({ ...variant, isDefault: variant.uid === uid })))
  }

  const addVariant = () => {
    onVariantsChange([...variants, createVariantDraft(variants.length === 0)])
  }

  const removeVariant = (uid: string) => {
    if (variants.length <= 1) {
      return
    }
    const removed = variants.find((variant) => variant.uid === uid)
    const remaining = variants.filter((variant) => variant.uid !== uid)
    if (removed?.isDefault) {
      const [first] = remaining
      if (first) {
        remaining[0] = { ...first, isDefault: true }
      }
    }
    onVariantsChange(remaining)
  }

  const moveVariant = (index: number, offset: number) => {
    const target = index + offset
    if (target < 0 || target >= variants.length) {
      return
    }
    const next = [...variants]
    const current = next[index]
    const swap = next[target]
    if (!current || !swap) {
      return
    }
    next[index] = swap
    next[target] = current
    onVariantsChange(next)
  }

  const handleMatrixChange = (uid: string, raw: unknown) => {
    const values = Array.isArray(raw) ? raw.map((entry) => String(entry)) : []
    setMatrixValues((previous) => ({ ...previous, [uid]: values }))
  }

  const handleGenerate = () => {
    const declared = options.filter((option) => option.name.trim() !== '')
    if (declared.length === 0) {
      message.warning('Add an option with a name first')
      return
    }

    const valueLists: { uid: string; name: string; values: string[] }[] = []
    for (const option of declared) {
      const name = option.name.trim()
      const values = Array.from(
        new Set(
          (matrixValues[option.uid] ?? [])
            .map((entry) => entry.trim())
            .filter((entry) => entry.length > 0),
        ),
      )
      if (values.length === 0) {
        message.warning(`Add at least one value for "${name}"`)
        return
      }
      valueLists.push({ uid: option.uid, name, values })
    }

    let combos: string[][] = [[]]
    for (const entry of valueLists) {
      const next: string[][] = []
      for (const prefix of combos) {
        for (const value of entry.values) {
          next.push([...prefix, value])
        }
      }
      combos = next
    }

    // A lone untitled variant keeps its typed prices when options are added.
    const seed = variants.length === 1 ? variants[0] : undefined
    const generated = combos.map((combo, index) => {
      const optionValues: Record<string, string> = {}
      valueLists.forEach((entry, optionIndex) => {
        optionValues[entry.uid] = combo[optionIndex] ?? ''
      })
      const title = combo.join(' / ')
      const match = variants.find((variant) => matchesOptionValues(variant.optionValues, optionValues))
      if (match) {
        return { ...match, title, optionValues, isDefault: index === 0 }
      }
      if (seed && index === 0 && Object.keys(seed.optionValues).length === 0) {
        return {
          ...createVariantDraft(true),
          id: seed.id,
          title,
          optionValues,
          price: seed.price,
          compareAtPrice: seed.compareAtPrice,
          costPrice: seed.costPrice,
          stockQuantity: seed.stockQuantity,
          weightGrams: seed.weightGrams,
          durationMinutes: seed.durationMinutes,
          attributes: seed.attributes,
          isActive: seed.isActive,
        }
      }
      return { ...createVariantDraft(index === 0), title, optionValues }
    })

    onVariantsChange(generated)
    message.success(`${generated.length} variant${generated.length === 1 ? '' : 's'} generated`)
  }

  return (
    <Flex vertical gap={16}>
      <Flex vertical gap={8}>
        <Flex justify="space-between" align="center" gap={8} wrap="wrap">
          <Typography.Text strong>Variant options</Typography.Text>
          <Button
            size="small"
            icon={<PlusOutlined />}
            disabled={options.length >= MAX_OPTIONS}
            onClick={addOption}
          >
            Add option
          </Button>
        </Flex>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Declare up to {MAX_OPTIONS} options (for example Size and Colour), then generate the
          variant combinations below. Leave empty for a single default variant.
        </Typography.Text>

        {options.length === 0 ? (
          <Typography.Text type="secondary">
            No options — the item uses one default variant.
          </Typography.Text>
        ) : (
          options.map((option, index) => (
            <Flex key={option.uid} gap={8} align="center">
              <Input
                value={option.name}
                placeholder={`Option ${index + 1} name (e.g. Size)`}
                maxLength={80}
                onChange={(event) => updateOption(option.uid, { name: event.target.value })}
              />
              <Button
                type="text"
                danger
                icon={<DeleteOutlined />}
                aria-label="Remove option"
                onClick={() => removeOption(option.uid)}
              />
            </Flex>
          ))
        )}

        {options.length > 0 ? (
          <Card size="small" title="Option values">
            <Flex vertical gap={12}>
              {options.map((option, index) => (
                <Field label={option.name.trim() || `Option ${index + 1}`}>
                  <Select
                    mode="tags"
                    value={matrixValues[option.uid] ?? []}
                    options={[]}
                    tokenSeparators={[',']}
                    placeholder="Type a value and press Enter"
                    onChange={(values) => handleMatrixChange(option.uid, values)}
                  />
                </Field>
              ))}
              <Flex justify="flex-end">
                <Button type="primary" ghost icon={<ApartmentOutlined />} onClick={handleGenerate}>
                  Generate variants
                </Button>
              </Flex>
            </Flex>
          </Card>
        ) : null}
      </Flex>

      <Flex vertical gap={12}>
        <Typography.Text strong>
          Variants ({variants.length}) — price, SKU and stock live here
        </Typography.Text>

        {variants.map((variant, index) => (
          <Card
            key={variant.uid}
            size="small"
            title={`Variant ${index + 1}${variant.isDefault ? ' · Default' : ''}`}
            extra={
              <Flex gap={2}>
                <Button
                  type="text"
                  size="small"
                  icon={<ArrowUpOutlined />}
                  aria-label="Move variant up"
                  disabled={index === 0}
                  onClick={() => moveVariant(index, -1)}
                />
                <Button
                  type="text"
                  size="small"
                  icon={<ArrowDownOutlined />}
                  aria-label="Move variant down"
                  disabled={index === variants.length - 1}
                  onClick={() => moveVariant(index, 1)}
                />
                <Button
                  type="text"
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  aria-label="Remove variant"
                  disabled={variants.length === 1}
                  onClick={() => removeVariant(variant.uid)}
                />
              </Flex>
            }
          >
            <Flex vertical gap={12}>
              <Row gutter={[12, 12]}>
                <Col xs={24} md={10}>
                  <Field label="Title">
                    <Input
                      value={variant.title}
                      maxLength={200}
                      placeholder={options.length === 0 ? 'Default' : 'e.g. Large / Blue'}
                      onChange={(event) =>
                        updateVariant(variant.uid, { title: event.target.value })
                      }
                    />
                  </Field>
                </Col>
                <Col xs={24} md={7}>
                  <Field label="SKU">
                    <Input
                      value={variant.sku}
                      maxLength={100}
                      placeholder="Optional"
                      onChange={(event) => updateVariant(variant.uid, { sku: event.target.value })}
                    />
                  </Field>
                </Col>
                <Col xs={24} md={7}>
                  <Field label="Barcode">
                    <Input
                      value={variant.barcode}
                      maxLength={64}
                      placeholder="Optional"
                      onChange={(event) =>
                        updateVariant(variant.uid, { barcode: event.target.value })
                      }
                    />
                  </Field>
                </Col>
              </Row>

              {options.length > 0 ? (
                <Row gutter={[12, 12]}>
                  {options.map((option, optionIndex) => (
                    <Col
                      key={option.uid}
                      xs={24}
                      md={Math.max(6, Math.floor(24 / options.length))}
                    >
                      <Field label={option.name.trim() || `Option ${optionIndex + 1}`}>
                        <Input
                          value={variant.optionValues[option.uid] ?? ''}
                          placeholder="Option value"
                          onChange={(event) =>
                            updateVariant(variant.uid, {
                              optionValues: {
                                ...variant.optionValues,
                                [option.uid]: event.target.value,
                              },
                            })
                          }
                        />
                      </Field>
                    </Col>
                  ))}
                </Row>
              ) : null}

              <Row gutter={[12, 12]}>
                <Col xs={24} sm={8}>
                  <Field label="Price">
                    <InputNumber
                      value={variant.price}
                      min={0}
                      step={0.01}
                      precision={2}
                      prefix={currency}
                      placeholder="Price on request"
                      style={{ width: '100%' }}
                      onChange={(value) => updateVariant(variant.uid, { price: readNumber(value) })}
                    />
                  </Field>
                </Col>
                <Col xs={24} sm={8}>
                  <Field label="Compare-at price">
                    <InputNumber
                      value={variant.compareAtPrice}
                      min={0}
                      step={0.01}
                      precision={2}
                      prefix={currency}
                      placeholder="Optional"
                      style={{ width: '100%' }}
                      onChange={(value) =>
                        updateVariant(variant.uid, { compareAtPrice: readNumber(value) })
                      }
                    />
                  </Field>
                </Col>
                <Col xs={24} sm={8}>
                  <Field label="Cost price">
                    <InputNumber
                      value={variant.costPrice}
                      min={0}
                      step={0.01}
                      precision={2}
                      prefix={currency}
                      placeholder="Optional"
                      style={{ width: '100%' }}
                      onChange={(value) =>
                        updateVariant(variant.uid, { costPrice: readNumber(value) })
                      }
                    />
                  </Field>
                </Col>
              </Row>

              <Row gutter={[12, 12]}>
                <Col xs={24} sm={8}>
                  <Field label="Stock quantity">
                    <InputNumber
                      value={variant.stockQuantity}
                      min={0}
                      step={1}
                      precision={0}
                      placeholder="Optional"
                      style={{ width: '100%' }}
                      onChange={(value) =>
                        updateVariant(variant.uid, { stockQuantity: readNumber(value) })
                      }
                    />
                  </Field>
                </Col>
                <Col xs={24} sm={8}>
                  <Field label="Weight (grams)">
                    <InputNumber
                      value={variant.weightGrams}
                      min={0}
                      step={1}
                      precision={0}
                      placeholder="Optional"
                      style={{ width: '100%' }}
                      onChange={(value) =>
                        updateVariant(variant.uid, { weightGrams: readNumber(value) })
                      }
                    />
                  </Field>
                </Col>
                <Col xs={24} sm={8}>
                  <Field label="Duration (minutes)">
                    <InputNumber
                      value={variant.durationMinutes}
                      min={0}
                      step={1}
                      precision={0}
                      placeholder="Optional"
                      style={{ width: '100%' }}
                      onChange={(value) =>
                        updateVariant(variant.uid, { durationMinutes: readNumber(value) })
                      }
                    />
                  </Field>
                </Col>
              </Row>

              <Flex gap={24} wrap align="center">
                <Flex gap={8} align="center">
                  <Switch
                    size="small"
                    checked={variant.isDefault}
                    onChange={(checked) => {
                      if (checked) {
                        setDefaultVariant(variant.uid)
                      }
                    }}
                  />
                  <Typography.Text>Default variant</Typography.Text>
                </Flex>
                <Flex gap={8} align="center">
                  <Switch
                    size="small"
                    checked={variant.isActive}
                    onChange={(checked) => updateVariant(variant.uid, { isActive: checked })}
                  />
                  <Typography.Text>Active</Typography.Text>
                </Flex>
              </Flex>

              <Collapse
                size="small"
                items={[
                  {
                    key: 'attributes',
                    label: `Variant attributes (${variant.attributes.filter((row) => row.key.trim() !== '').length})`,
                    children: (
                      <KeyValueEditor
                        value={variant.attributes}
                        onChange={(rows) => updateVariant(variant.uid, { attributes: rows })}
                        addLabel="Add variant attribute"
                        hint="Per-SKU specs such as size chart, packaging or edition."
                      />
                    ),
                  },
                ]}
              />
            </Flex>
          </Card>
        ))}

        <Button type="dashed" icon={<PlusOutlined />} onClick={addVariant} block>
          Add variant
        </Button>
      </Flex>
    </Flex>
  )
}
