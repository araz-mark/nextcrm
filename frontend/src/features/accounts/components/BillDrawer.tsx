import { DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  DatePicker,
  Divider,
  Drawer,
  Flex,
  Form,
  Input,
  InputNumber,
  Select,
  Spin,
  Typography,
} from 'antd'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'
import { useMemo, useState } from 'react'
import {
  ACCOUNTING_CURRENCIES,
  billCatalogOptionValue,
  clampPercent,
  computeBillTotals,
  defaultVariantForBillItem,
  formatAccountingMoney,
  lineAmount,
  nextBillLineKey,
  parseBillCatalogOptionValue,
  roundMoney,
} from '@/features/accounts/helpers'
import type { BillLineDraft } from '@/features/accounts/helpers'
import {
  useAccountingFormOptions,
  useCreateBill,
  useUpdateBill,
  useVendorBill,
} from '@/features/accounts/hooks'
import type {
  AccountingCurrency,
  AccountingFormOptions,
  CreateVendorBillInput,
  VendorBill,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'

interface BillFormValues {
  billNumber: string
  vendorId?: string | null
  vendorName: string
  vendorEmail?: string
  vendorPhone?: string
  vendorAddress?: string
  issueDate: Dayjs
  dueDate?: Dayjs | null
  currency: AccountingCurrency
  taxPercent?: number | null
  notes?: string
}

interface BillDrawerProps {
  open: boolean
  /** Existing bill to edit; `null` starts a new draft. */
  billId?: string | null
  onClose: () => void
}

/**
 * Vendor bill editor. Catalog product lines post to Inventory and everything
 * else to Operating Expenses; input tax goes to Tax Receivable and the total to
 * Accounts Payable. Totals preview with the same rounding as the backend.
 */
export function BillDrawer({ open, billId = null, onClose }: BillDrawerProps) {
  if (!open) {
    return null
  }
  return (
    <BillDrawerContent key={billId ?? 'new'} billId={billId} onClose={onClose} />
  )
}

interface BillDrawerContentProps {
  billId: string | null
  onClose: () => void
}

function BillDrawerContent({ billId, onClose }: BillDrawerContentProps) {
  const optionsQuery = useAccountingFormOptions(true)
  const billQuery = useVendorBill(billId)

  const optionsError = optionsQuery.isError ? getErrorMessage(optionsQuery.error) : null
  const billError = billId && billQuery.isError ? getErrorMessage(billQuery.error) : null
  const loadError = billError ?? optionsError

  if (loadError) {
    return (
      <Drawer open width={840} destroyOnHidden onClose={onClose} title="Vendor bill">
        <Alert
          type="error"
          showIcon
          message="Could not load the bill editor"
          description={loadError}
          action={
            <Button
              size="small"
              onClick={() => {
                if (optionsQuery.isError) {
                  void optionsQuery.refetch()
                }
                if (billId && billQuery.isError) {
                  void billQuery.refetch()
                }
              }}
            >
              Retry
            </Button>
          }
        />
      </Drawer>
    )
  }

  if (!optionsQuery.data || (billId && !billQuery.data)) {
    return (
      <Drawer open width={840} destroyOnHidden onClose={onClose} title="Vendor bill">
        <Flex align="center" justify="center" style={{ minHeight: 260 }}>
          <Spin tip="Loading bill…" />
        </Flex>
      </Drawer>
    )
  }

  return (
    <BillForm
      options={optionsQuery.data}
      bill={billId ? (billQuery.data ?? null) : null}
      onClose={onClose}
    />
  )
}

interface BillFormProps {
  options: AccountingFormOptions
  bill: VendorBill | null
  onClose: () => void
}

function BillForm({ options, bill, onClose }: BillFormProps) {
  const { message } = AntApp.useApp()
  const [form] = Form.useForm<BillFormValues>()
  const createMutation = useCreateBill()
  const updateMutation = useUpdateBill()
  const submitting = createMutation.isPending || updateMutation.isPending

  const [lines, setLines] = useState<BillLineDraft[]>(() =>
    bill
      ? bill.items.map((item) => ({
          key: nextBillLineKey(),
          catalogItemId: item.catalogItemId,
          catalogVariantId: item.catalogVariantId,
          description: item.description,
          quantity: item.quantity,
          unitCost: item.unitCost,
        }))
      : [],
  )
  const [lineError, setLineError] = useState<string | null>(null)
  const [pickerKey, setPickerKey] = useState(0)

  const taxWatch = Form.useWatch('taxPercent', form)
  const taxPercent =
    typeof taxWatch === 'number' ? taxWatch : (bill?.taxPercent ?? 0)
  const currencyWatch = Form.useWatch('currency', form)
  const currency: AccountingCurrency = currencyWatch ?? bill?.currency ?? 'PKR'

  const totals = useMemo(() => computeBillTotals(lines, taxPercent), [lines, taxPercent])

  const vendorOptions = useMemo(() => {
    return options.contacts.filter((contact) => {
      if (!contact.isActive && contact.id !== bill?.vendorId) {
        return false
      }
      return contact.contactType === 'vendor' || contact.contactType === 'both'
    })
  }, [bill?.vendorId, options.contacts])

  const catalogGroups = useMemo(() => {
    const products: { value: string; label: string }[] = []
    const services: { value: string; label: string }[] = []
    for (const item of options.catalogItems) {
      const variants = item.variants.length > 0 ? item.variants : [null]
      for (const variant of variants) {
        const cost = variant?.costPrice ?? variant?.price ?? null
        const label = `${item.name}${variant ? ` — ${variant.title}` : ''}${
          cost !== null ? ` · ${formatAccountingMoney(cost, item.currency)}` : ''
        }`
        const target = item.itemType === 'product' ? products : services
        target.push({ value: billCatalogOptionValue(item.id, variant?.id ?? null), label })
      }
    }
    const groups: { label: string; options: { value: string; label: string }[] }[] = []
    if (services.length > 0) {
      groups.push({ label: 'Services', options: services })
    }
    if (products.length > 0) {
      groups.push({ label: 'Products (inventory)', options: products })
    }
    return groups
  }, [options.catalogItems])

  const initialValues: BillFormValues = {
    billNumber: bill?.billNumber ?? options.nextBillNumber,
    vendorId: bill?.vendorId ?? null,
    vendorName: bill?.vendorName ?? '',
    vendorEmail: bill?.vendorEmail ?? '',
    vendorPhone: bill?.vendorPhone ?? '',
    vendorAddress: bill?.vendorAddress ?? '',
    issueDate: bill?.issueDate ? dayjs(bill.issueDate) : dayjs(),
    dueDate: bill?.dueDate ? dayjs(bill.dueDate) : null,
    currency: bill?.currency ?? 'PKR',
    taxPercent: bill?.taxPercent ?? 0,
    notes: bill?.notes ?? '',
  }

  const handleVendorSelect = (value: string | undefined) => {
    form.setFieldValue('vendorId', value ?? null)
    const contact = options.contacts.find((entry) => entry.id === value)
    if (!contact) {
      return
    }
    form.setFieldsValue({
      vendorName: contact.name,
      vendorEmail: contact.email ?? '',
      vendorPhone: contact.phone ?? '',
      vendorAddress: contact.address ?? '',
    })
  }

  const handleCatalogPick = (value: string | undefined) => {
    if (value) {
      const parsed = parseBillCatalogOptionValue(value)
      const item = parsed
        ? options.catalogItems.find((entry) => entry.id === parsed.itemId)
        : undefined
      if (parsed && item) {
        const variant = parsed.variantId
          ? (item.variants.find((entry) => entry.id === parsed.variantId) ?? null)
          : defaultVariantForBillItem(item)
        const description = variant ? `${item.name} — ${variant.title}` : item.name
        const unitCost = variant?.costPrice ?? variant?.price ?? 0
        setLines((previous) => {
          const existingIndex = previous.findIndex(
            (line) =>
              line.catalogItemId === item.id &&
              (line.catalogVariantId ?? null) === (variant?.id ?? null),
          )
          if (existingIndex >= 0) {
            return previous.map((line, index) =>
              index === existingIndex
                ? { ...line, quantity: roundMoney(line.quantity + 1) }
                : line,
            )
          }
          return [
            ...previous,
            {
              key: nextBillLineKey(),
              catalogItemId: item.id,
              catalogVariantId: variant?.id ?? null,
              description,
              quantity: 1,
              unitCost,
            },
          ]
        })
        setLineError(null)
      }
    }
    setPickerKey((previous) => previous + 1)
  }

  const addBlankLine = () => {
    setLines((previous) => [
      ...previous,
      {
        key: nextBillLineKey(),
        catalogItemId: null,
        catalogVariantId: null,
        description: '',
        quantity: 1,
        unitCost: 0,
      },
    ])
    setLineError(null)
  }

  const updateLine = (key: string, patch: Partial<BillLineDraft>) => {
    setLines((previous) =>
      previous.map((line) => (line.key === key ? { ...line, ...patch } : line)),
    )
    setLineError(null)
  }

  const removeLine = (key: string) => {
    setLines((previous) => previous.filter((line) => line.key !== key))
  }

  const validateLines = (): string | null => {
    if (lines.length === 0) {
      return 'Add at least one line item'
    }
    const invalidIndex = lines.findIndex(
      (line) => line.description.trim() === '' || !(line.quantity > 0) || line.unitCost < 0,
    )
    if (invalidIndex >= 0) {
      return `Line ${invalidIndex + 1} needs a description, a quantity above 0 and a non-negative unit cost`
    }
    return null
  }

  const handleSave = async () => {
    let values: BillFormValues
    try {
      values = await form.validateFields()
    } catch {
      return
    }
    const draftError = validateLines()
    setLineError(draftError)
    if (draftError) {
      message.warning(draftError)
      return
    }
    const payload: CreateVendorBillInput = {
      vendorId: values.vendorId || null,
      billNumber: (values.billNumber ?? '').trim() || null,
      issueDate: values.issueDate ? values.issueDate.format('YYYY-MM-DD') : null,
      dueDate: values.dueDate ? values.dueDate.format('YYYY-MM-DD') : null,
      currency: values.currency,
      vendorName: values.vendorName.trim(),
      vendorEmail: values.vendorEmail?.trim() || null,
      vendorPhone: values.vendorPhone?.trim() || null,
      vendorAddress: values.vendorAddress?.trim() || null,
      notes: values.notes?.trim() || null,
      taxPercent: clampPercent(roundMoney(values.taxPercent ?? 0)),
      items: lines.map((line) => ({
        catalogItemId: line.catalogItemId,
        catalogVariantId: line.catalogVariantId,
        description: line.description.trim(),
        quantity: roundMoney(line.quantity),
        unitCost: roundMoney(line.unitCost),
      })),
    }
    try {
      if (bill) {
        const updated = await updateMutation.mutateAsync({ id: bill.id, input: payload })
        message.success(`Bill ${updated.billNumber} saved`)
      } else {
        const created = await createMutation.mutateAsync(payload)
        message.success(`Bill ${created.billNumber} created`)
      }
      onClose()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const title = bill
    ? `Edit vendor bill ${bill.billNumber}`
    : `New vendor bill · ${options.nextBillNumber}`

  return (
    <Drawer
      open
      width={840}
      destroyOnHidden
      title={title}
      onClose={onClose}
      footer={
        <Flex justify="flex-end" gap={8}>
          <Button onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button type="primary" loading={submitting} onClick={() => void handleSave()}>
            {bill ? 'Save changes' : 'Create bill'}
          </Button>
        </Flex>
      }
    >
      <Form<BillFormValues>
        form={form}
        layout="vertical"
        requiredMark="optional"
        initialValues={initialValues}
        onFinish={() => void handleSave()}
      >
        <Flex gap={12} wrap>
          <Form.Item name="billNumber" label="Bill number" style={{ flex: '1 1 180px' }}>
            <Input placeholder="BILL-0001" maxLength={40} />
          </Form.Item>
          <Form.Item
            name="currency"
            label="Currency"
            style={{ flex: '1 1 140px' }}
            rules={[{ required: true, message: 'Choose a currency' }]}
          >
            <Select
              options={ACCOUNTING_CURRENCIES.map((code) => ({ value: code, label: code }))}
            />
          </Form.Item>
        </Flex>

        <Flex gap={12} wrap>
          <Form.Item
            name="issueDate"
            label="Bill date"
            style={{ flex: '1 1 160px' }}
            rules={[{ required: true, message: 'Pick the bill date' }]}
          >
            <DatePicker style={{ width: '100%' }} format="DD MMM YYYY" />
          </Form.Item>
          <Form.Item name="dueDate" label="Due date" style={{ flex: '1 1 160px' }}>
            <DatePicker style={{ width: '100%' }} format="DD MMM YYYY" />
          </Form.Item>
          <Form.Item
            name="taxPercent"
            label="Input tax %"
            style={{ flex: '1 1 120px' }}
          >
            <InputNumber min={0} max={100} step={0.5} precision={2} style={{ width: '100%' }} />
          </Form.Item>
        </Flex>

        <Divider style={{ margin: '4px 0 12px' }} />
        <Typography.Title level={5} style={{ margin: '0 0 12px' }}>
          Vendor
        </Typography.Title>

        <Form.Item
          name="vendorId"
          label="Saved vendor (optional)"
          extra="Pick a saved contact to prefill the vendor details."
        >
          <Select
            showSearch
            optionFilterProp="label"
            allowClear
            placeholder="Choose a vendor contact"
            onChange={handleVendorSelect}
            options={vendorOptions.map((contact) => ({
              value: contact.id,
              label: contact.name,
            }))}
          />
        </Form.Item>

        <Form.Item
          name="vendorName"
          label="Vendor name"
          rules={[
            { required: true, whitespace: true, message: 'Enter the vendor name' },
            { max: 200, message: 'Keep the name under 200 characters' },
          ]}
        >
          <Input placeholder="Vendor or supplier name" />
        </Form.Item>

        <Flex gap={12} wrap>
          <Form.Item name="vendorEmail" label="Email (optional)" style={{ flex: '1 1 220px' }}>
            <Input placeholder="billing@vendor.com" />
          </Form.Item>
          <Form.Item name="vendorPhone" label="Phone (optional)" style={{ flex: '1 1 180px' }}>
            <Input placeholder="+92…" />
          </Form.Item>
        </Flex>

        <Form.Item name="vendorAddress" label="Address (optional)">
          <Input placeholder="Vendor billing address" />
        </Form.Item>

        <Divider style={{ margin: '4px 0 12px' }} />
        <Typography.Title level={5} style={{ margin: '0 0 12px' }}>
          Line items
        </Typography.Title>

        <Flex gap={8} wrap align="center" style={{ marginBottom: 12 }}>
          <Select
            key={pickerKey}
            showSearch
            optionFilterProp="label"
            placeholder="Add from catalog (products & services)…"
            style={{ flex: '1 1 320px' }}
            options={catalogGroups}
            onChange={handleCatalogPick}
          />
          <Button icon={<PlusOutlined />} onClick={addBlankLine}>
            Add blank line
          </Button>
        </Flex>

        {lines.length > 0 ? (
          <Flex
            gap={8}
            align="center"
            style={{ marginBottom: 6, paddingRight: 34 }}
          >
            <Typography.Text type="secondary" style={{ flex: '2 1 220px', fontSize: 12 }}>
              Description
            </Typography.Text>
            <Typography.Text
              type="secondary"
              style={{ width: 96, fontSize: 12, textAlign: 'right' }}
            >
              Quantity
            </Typography.Text>
            <Typography.Text
              type="secondary"
              style={{ width: 130, fontSize: 12, textAlign: 'right' }}
            >
              Unit cost
            </Typography.Text>
            <Typography.Text
              type="secondary"
              style={{ width: 120, fontSize: 12, textAlign: 'right' }}
            >
              Amount
            </Typography.Text>
          </Flex>
        ) : (
          <Typography.Text type="secondary">
            No line items yet — pick a catalog product/service or add a blank line.
          </Typography.Text>
        )}

        <Flex vertical gap={8}>
          {lines.map((line) => (
            <Flex key={line.key} gap={8} align="center" wrap>
              <Input
                value={line.description}
                onChange={(event) => updateLine(line.key, { description: event.target.value })}
                placeholder="Item or service description"
                maxLength={500}
                style={{ flex: '2 1 220px' }}
              />
              <InputNumber
                value={line.quantity}
                min={0.01}
                step={1}
                precision={2}
                onChange={(value) => updateLine(line.key, { quantity: value ?? 0 })}
                style={{ width: 96 }}
                aria-label="Quantity"
              />
              <InputNumber
                value={line.unitCost}
                min={0}
                step={0.01}
                precision={2}
                onChange={(value) => updateLine(line.key, { unitCost: value ?? 0 })}
                style={{ width: 130 }}
                aria-label="Unit cost"
              />
              <Typography.Text
                style={{
                  width: 120,
                  textAlign: 'right',
                  fontVariantNumeric: 'tabular-nums',
                  whiteSpace: 'nowrap',
                }}
              >
                {formatAccountingMoney(lineAmount(line.quantity, line.unitCost), currency)}
              </Typography.Text>
              <Button
                type="text"
                danger
                size="small"
                icon={<DeleteOutlined />}
                aria-label="Remove line"
                onClick={() => removeLine(line.key)}
              />
            </Flex>
          ))}
        </Flex>

        {lineError ? (
          <Typography.Text type="danger" style={{ display: 'block', marginTop: 8 }}>
            {lineError}
          </Typography.Text>
        ) : null}

        <Flex justify="flex-end" style={{ marginTop: 16 }}>
          <Flex vertical gap={4} style={{ minWidth: 260 }}>
            <Flex justify="space-between" gap={24}>
              <Typography.Text type="secondary">Subtotal</Typography.Text>
              <Typography.Text style={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatAccountingMoney(totals.subtotal, currency)}
              </Typography.Text>
            </Flex>
            <Flex justify="space-between" gap={24}>
              <Typography.Text type="secondary">Tax ({clampPercent(taxPercent)}%)</Typography.Text>
              <Typography.Text style={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatAccountingMoney(totals.taxAmount, currency)}
              </Typography.Text>
            </Flex>
            <Divider style={{ margin: '6px 0' }} />
            <Flex justify="space-between" gap={24}>
              <Typography.Text strong>Total payable</Typography.Text>
              <Typography.Text strong style={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatAccountingMoney(totals.total, currency)}
              </Typography.Text>
            </Flex>
          </Flex>
        </Flex>

        <Form.Item name="notes" label="Notes (optional)" style={{ marginTop: 16 }}>
          <Input.TextArea rows={2} placeholder="Internal note for this bill" />
        </Form.Item>
      </Form>
    </Drawer>
  )
}
