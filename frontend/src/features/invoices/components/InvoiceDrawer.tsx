import {
  CloseOutlined,
  DeleteOutlined,
  FilePdfOutlined,
  PrinterOutlined,
  SaveOutlined,
} from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  ConfigProvider,
  DatePicker,
  Drawer,
  Flex,
  Input,
  InputNumber,
  Select,
  Spin,
  Tag,
  Typography,
  theme as antdTheme,
} from 'antd'
import type { ThemeConfig } from 'antd'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'
import { useMemo, useState } from 'react'
import type { CompanyProfile } from '@/features/company-profile/types'
import { useCompanyProfile } from '@/features/company-profile/hooks'
import {
  buildPrintableFromDraft,
  catalogOptionValue,
  clampPercent,
  companyDisplayName,
  companyInitials,
  computeInvoiceTotals,
  defaultVariantForOption,
  formatInvoiceMoney,
  INVOICE_CURRENCIES,
  lineAmount,
  nextLineKey,
  parseCatalogOptionValue,
  roundMoney,
} from '@/features/invoices/helpers'
import type { InvoiceLineDraft } from '@/features/invoices/helpers'
import {
  useCreateInvoice,
  useInvoice,
  useInvoiceFormOptions,
  useUpdateInvoice,
} from '@/features/invoices/hooks'
import { printInvoice } from '@/features/invoices/print'
import { downloadBlob, generateInvoicePdf } from '@/features/invoices/pdf'
import type {
  CreateInvoiceInput,
  InvoiceCatalogItemOption,
  InvoiceCurrency,
} from '@/features/invoices/types'
import { useUploadLeadDocument } from '@/features/leads/hooks'
import type { LeadDetail } from '@/features/leads/types'
import { getErrorMessage } from '@/lib/api/errors'
import '@/features/invoices/invoice.css'

/**
 * Dark "invoice paper" drawer used to draft, edit, print and export invoices.
 *
 * Company identity comes from the tenant company profile, new drafts prefill
 * from a lead when opened from the lead drawer, and catalog products/services
 * seed line items (name, variant price, tax). Totals are computed live with the
 * same rounding as the backend, and Print / PDF render the standalone dark
 * document from the current draft. PDF auto-saves the invoice first, downloads
 * `INV-XXXX.pdf` and, when the invoice has a lead, attaches the PDF to that
 * lead's documents (replacing the earlier PDF of the same invoice).
 */

const paperTheme: ThemeConfig = {
  algorithm: antdTheme.darkAlgorithm,
  token: {
    colorPrimary: '#ffd400',
    colorInfo: '#ffd400',
    colorBgContainer: '#1e1c18',
    colorBgElevated: '#1e1c18',
    colorBorder: '#35322a',
    colorBorderSecondary: '#2a2822',
    colorText: '#f2f4f7',
    colorTextSecondary: '#98a2b3',
    colorTextPlaceholder: 'rgba(242, 244, 247, 0.38)',
    borderRadius: 8,
    fontSize: 13,
    fontFamily: "'Inter Variable', Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  },
}

interface InvoiceFormErrors {
  customerName?: string
  items?: string
  dueDate?: string
}

interface CatalogOption {
  value: string
  label: string
}

/** Everything the editor needs to initialize its draft state. */
interface InvoiceSeed {
  /** Existing invoice id, or `null` for a new draft. */
  invoiceId: string | null
  /** Existing invoice number, or `null` for a new draft. */
  savedNumber: string | null
  /** Number a new draft will receive on first save. */
  nextNumber: string
  leadId: string | null
  leadName: string | null
  profile: CompanyProfile
  catalogItems: InvoiceCatalogItemOption[]
  customerName: string
  customerEmail: string
  customerPhone: string
  customerAddress: string
  issueDate: Dayjs | null
  dueDate: Dayjs | null
  currency: InvoiceCurrency
  discountPercent: number
  taxPercent: number
  taxAuto: boolean
  notes: string
  lines: InvoiceLineDraft[]
}

interface InvoiceDrawerProps {
  open: boolean
  /** Existing invoice to edit; `null` starts a new draft. */
  invoiceId?: string | null
  /** Optional lead that prefills a new draft. */
  lead?: LeadDetail | null
  onClose: () => void
}

export function InvoiceDrawer({
  open,
  invoiceId = null,
  lead = null,
  onClose,
}: InvoiceDrawerProps) {
  if (!open) {
    return null
  }
  return (
    <InvoiceEditor
      key={invoiceId ?? lead?.id ?? 'new'}
      invoiceId={invoiceId}
      lead={lead}
      onClose={onClose}
    />
  )
}

interface InvoiceEditorProps {
  invoiceId: string | null
  lead: LeadDetail | null
  onClose: () => void
}

/** Loads profile/options/invoice and renders the paper once the seed is ready. */
function InvoiceEditor({ invoiceId, lead, onClose }: InvoiceEditorProps) {
  const profileQuery = useCompanyProfile()
  const optionsQuery = useInvoiceFormOptions()
  const invoiceQuery = useInvoice(invoiceId)

  const profile = profileQuery.data
  const options = optionsQuery.data
  const existing = invoiceId ? invoiceQuery.data : undefined

  const seed = useMemo<InvoiceSeed | null>(() => {
    if (!profile) {
      return null
    }

    if (invoiceId) {
      if (!existing) {
        return null
      }
      return {
        invoiceId: existing.id,
        savedNumber: existing.invoiceNumber,
        nextNumber: existing.invoiceNumber,
        leadId: existing.leadId,
        leadName: lead?.name ?? null,
        profile,
        catalogItems: options?.catalogItems ?? [],
        customerName: existing.customerName,
        customerEmail: existing.customerEmail ?? '',
        customerPhone: existing.customerPhone ?? '',
        customerAddress: existing.customerAddress ?? '',
        issueDate: existing.issueDate ? dayjs(existing.issueDate) : dayjs(),
        dueDate: existing.dueDate ? dayjs(existing.dueDate) : null,
        currency: existing.currency,
        discountPercent: existing.discountPercent,
        taxPercent: existing.taxPercent,
        taxAuto: false,
        notes: existing.notes ?? '',
        lines: existing.items.map((item) => ({
          key: nextLineKey(),
          catalogItemId: item.catalogItemId,
          catalogVariantId: item.catalogVariantId,
          description: item.description,
          quantity: item.quantity,
          unitPrice: item.unitPrice,
        })),
      }
    }

    if (!options) {
      return null
    }

    const base: InvoiceSeed = {
      invoiceId: null,
      savedNumber: null,
      nextNumber: options.nextNumber,
      leadId: lead?.id ?? null,
      leadName: lead?.name ?? null,
      profile,
      catalogItems: options.catalogItems,
      customerName: '',
      customerEmail: '',
      customerPhone: '',
      customerAddress: '',
      issueDate: dayjs(),
      dueDate: dayjs().add(14, 'day'),
      currency: profile.defaultCurrency ?? 'PKR',
      discountPercent: 0,
      taxPercent: 0,
      taxAuto: true,
      notes: profile.termsAndConditions ?? '',
      lines: [],
    }

    if (!lead) {
      return base
    }

    const catalogById = new Map(options.catalogItems.map((item) => [item.id, item]))
    const lines: InvoiceLineDraft[] = lead.catalogItems.map((ref) => {
      const option = catalogById.get(ref.itemId)
      const variant = ref.variantId
        ? (option?.variants.find((entry) => entry.id === ref.variantId) ?? null)
        : option
          ? defaultVariantForOption(option)
          : null
      return {
        key: nextLineKey(),
        catalogItemId: option ? option.id : null,
        catalogVariantId: variant ? variant.id : null,
        description: ref.label || ref.itemName,
        quantity: 1,
        unitPrice: variant?.price ?? 0,
      }
    })
    const firstTaxable = lead.catalogItems
      .map((ref) => catalogById.get(ref.itemId))
      .find((item): item is InvoiceCatalogItemOption =>
        Boolean(item && item.taxable && item.taxRate !== null),
      )

    return {
      ...base,
      customerName: lead.name,
      customerEmail: lead.email ?? '',
      customerPhone: lead.phone ?? '',
      customerAddress: [lead.address, lead.city].filter(Boolean).join('\n'),
      taxPercent:
        firstTaxable && firstTaxable.taxRate !== null ? roundMoney(firstTaxable.taxRate * 100) : 0,
      lines,
    }
  }, [existing, invoiceId, lead, options, profile])

  const profileError = profileQuery.isError ? getErrorMessage(profileQuery.error) : null
  const optionsError =
    !invoiceId && optionsQuery.isError ? getErrorMessage(optionsQuery.error) : null
  const invoiceError =
    invoiceId && invoiceQuery.isError ? getErrorMessage(invoiceQuery.error) : null
  const loadError = invoiceError ?? optionsError ?? profileError

  const handleRetry = () => {
    if (profileQuery.isError) {
      void profileQuery.refetch()
    }
    if (invoiceId && invoiceQuery.isError) {
      void invoiceQuery.refetch()
    } else if (!invoiceId && optionsQuery.isError) {
      void optionsQuery.refetch()
    }
  }

  if (loadError) {
    return (
      <Drawer
        open
        width={860}
        destroyOnHidden
        closable={false}
        onClose={onClose}
        rootClassName="invoice-drawer-root"
        styles={{ body: { padding: 0 } }}
        title="Invoice"
      >
        <div style={{ padding: 24 }}>
          <Alert
            type="error"
            showIcon
            message="Could not load the invoice"
            description={loadError}
            action={
              <Button size="small" onClick={handleRetry}>
                Retry
              </Button>
            }
          />
        </div>
      </Drawer>
    )
  }

  if (!seed) {
    return (
      <Drawer
        open
        width={860}
        destroyOnHidden
        closable={false}
        onClose={onClose}
        rootClassName="invoice-drawer-root"
        title="Invoice"
      >
        <Flex align="center" justify="center" style={{ minHeight: 260 }}>
          <Spin tip="Loading invoice…" />
        </Flex>
      </Drawer>
    )
  }

  return <InvoicePaper seed={seed} onClose={onClose} />
}

interface InvoicePaperProps {
  seed: InvoiceSeed
  onClose: () => void
}

/** The editable dark invoice paper, including header, footer and actions. */
function InvoicePaper({ seed, onClose }: InvoicePaperProps) {
  const { message } = AntApp.useApp()
  const createMutation = useCreateInvoice()
  const updateMutation = useUpdateInvoice()
  const uploadDocumentMutation = useUploadLeadDocument()

  const { profile, catalogItems } = seed

  const [savedId, setSavedId] = useState<string | null>(seed.invoiceId)
  const [savedNumber, setSavedNumber] = useState<string | null>(seed.savedNumber)
  const [customerName, setCustomerName] = useState(seed.customerName)
  const [customerEmail, setCustomerEmail] = useState(seed.customerEmail)
  const [customerPhone, setCustomerPhone] = useState(seed.customerPhone)
  const [customerAddress, setCustomerAddress] = useState(seed.customerAddress)
  const [issueDate, setIssueDate] = useState<Dayjs | null>(seed.issueDate)
  const [dueDate, setDueDate] = useState<Dayjs | null>(seed.dueDate)
  const [currency, setCurrency] = useState<InvoiceCurrency>(seed.currency)
  const [discountPercent, setDiscountPercent] = useState(seed.discountPercent)
  const [taxPercent, setTaxPercent] = useState(seed.taxPercent)
  const [taxAuto, setTaxAuto] = useState(seed.taxAuto)
  const [notes, setNotes] = useState(seed.notes)
  const [lines, setLines] = useState<InvoiceLineDraft[]>(seed.lines)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [pdfBusy, setPdfBusy] = useState(false)
  const [errors, setErrors] = useState<InvoiceFormErrors>({})

  const totals = useMemo(
    () => computeInvoiceTotals(lines, discountPercent, taxPercent),
    [discountPercent, lines, taxPercent],
  )

  const catalogOptions = useMemo(() => {
    const services: CatalogOption[] = []
    const products: CatalogOption[] = []
    for (const item of catalogItems) {
      const variants = item.variants.length > 0 ? item.variants : [null]
      for (const variant of variants) {
        const price = variant?.price ?? null
        const label = `${item.name}${variant ? ` — ${variant.title}` : ''}${
          price !== null ? ` · ${formatInvoiceMoney(price, currency)}` : ''
        }`
        const target = item.itemType === 'product' ? products : services
        target.push({ value: catalogOptionValue(item.id, variant?.id ?? null), label })
      }
    }
    const groups: { label: string; options: CatalogOption[] }[] = []
    if (services.length > 0) {
      groups.push({ label: 'Services', options: services })
    }
    if (products.length > 0) {
      groups.push({ label: 'Products', options: products })
    }
    return groups
  }, [catalogItems, currency])

  const clearError = (key: keyof InvoiceFormErrors) => {
    setErrors((previous) => (previous[key] ? { ...previous, [key]: undefined } : previous))
  }

  const handleAddCatalogSelection = (value: string | undefined) => {
    if (!value) {
      return
    }
    const parsed = parseCatalogOptionValue(value)
    if (!parsed) {
      return
    }
    const item = catalogItems.find((entry) => entry.id === parsed.itemId)
    if (!item) {
      return
    }
    const variant = parsed.variantId
      ? (item.variants.find((entry) => entry.id === parsed.variantId) ?? null)
      : defaultVariantForOption(item)
    const description = variant ? `${item.name} — ${variant.title}` : item.name
    const unitPrice = variant?.price ?? 0

    setLines((previous) => {
      const existingIndex = previous.findIndex(
        (line) =>
          line.catalogItemId === item.id &&
          (line.catalogVariantId ?? null) === (variant?.id ?? null),
      )
      if (existingIndex >= 0) {
        return previous.map((line, index) =>
          index === existingIndex ? { ...line, quantity: roundMoney(line.quantity + 1) } : line,
        )
      }
      return [
        ...previous,
        {
          key: nextLineKey(),
          catalogItemId: item.id,
          catalogVariantId: variant?.id ?? null,
          description,
          quantity: 1,
          unitPrice,
        },
      ]
    })
    if (taxAuto && item.taxable && item.taxRate !== null) {
      setTaxPercent(roundMoney(item.taxRate * 100))
    }
    clearError('items')
    setDirty(true)
  }

  const updateLine = (key: string, patch: Partial<InvoiceLineDraft>) => {
    setLines((previous) =>
      previous.map((line) => (line.key === key ? { ...line, ...patch } : line)),
    )
    clearError('items')
    setDirty(true)
  }

  const removeLine = (key: string) => {
    setLines((previous) => previous.filter((line) => line.key !== key))
    setDirty(true)
  }

  const validateDraft = (): InvoiceFormErrors => {
    const nextErrors: InvoiceFormErrors = {}
    const name = customerName.trim()
    if (name === '') {
      nextErrors.customerName = 'Customer name is required'
    } else if (name.length > 200) {
      nextErrors.customerName = 'Customer name must be 200 characters or fewer'
    }
    if (lines.length === 0) {
      nextErrors.items = 'Add at least one line item'
    } else {
      const invalidIndex = lines.findIndex(
        (line) => line.description.trim() === '' || !(line.quantity > 0) || line.unitPrice < 0,
      )
      if (invalidIndex >= 0) {
        nextErrors.items = `Line ${invalidIndex + 1} needs a description, a quantity above 0 and a non-negative unit price`
      }
    }
    if (issueDate && dueDate && dueDate.isBefore(issueDate, 'day')) {
      nextErrors.dueDate = 'Due date cannot be before the invoice date'
    }
    return nextErrors
  }

  const buildPayload = (): CreateInvoiceInput => ({
    leadId: seed.leadId,
    issueDate: issueDate ? issueDate.format('YYYY-MM-DD') : null,
    dueDate: dueDate ? dueDate.format('YYYY-MM-DD') : null,
    currency,
    customerName: customerName.trim(),
    customerEmail: customerEmail.trim() || null,
    customerPhone: customerPhone.trim() || null,
    customerAddress: customerAddress.trim() || null,
    notes: notes.trim() || null,
    discountPercent: clampPercent(roundMoney(discountPercent)),
    taxPercent: clampPercent(roundMoney(taxPercent)),
    items: lines.map((line) => ({
      catalogItemId: line.catalogItemId,
      catalogVariantId: line.catalogVariantId,
      description: line.description.trim(),
      quantity: roundMoney(line.quantity),
      unitPrice: roundMoney(line.unitPrice),
    })),
  })

  /** Validates and creates/updates the invoice; returns the saved id + number. */
  const persistDraft = async (
    silent = false,
  ): Promise<{ id: string; invoiceNumber: string } | null> => {
    const nextErrors = validateDraft()
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      message.warning(
        silent
          ? 'Please fix the highlighted fields before exporting the PDF'
          : 'Please fix the highlighted fields before saving',
      )
      return null
    }
    setSaving(true)
    try {
      const payload = buildPayload()
      let result: { id: string; invoiceNumber: string }
      if (savedId) {
        const updated = await updateMutation.mutateAsync({ id: savedId, input: payload })
        result = { id: updated.id, invoiceNumber: updated.invoiceNumber }
        setSavedNumber(updated.invoiceNumber)
        if (!silent) {
          message.success(`Invoice ${updated.invoiceNumber} saved`)
        }
      } else {
        const created = await createMutation.mutateAsync(payload)
        result = { id: created.id, invoiceNumber: created.invoiceNumber }
        setSavedId(created.id)
        setSavedNumber(created.invoiceNumber)
        if (!silent) {
          message.success(`Invoice ${created.invoiceNumber} created`)
        }
      }
      setDirty(false)
      return result
    } catch (error) {
      message.error(getErrorMessage(error))
      return null
    } finally {
      setSaving(false)
    }
  }

  const handleSave = async () => {
    await persistDraft()
  }

  const displayNumber = savedNumber ?? seed.nextNumber

  const buildPrintable = (invoiceNumberOverride?: string) =>
    buildPrintableFromDraft(
      {
        invoiceNumber: invoiceNumberOverride ?? displayNumber,
        issueDate,
        dueDate,
        currency,
        customerName,
        customerEmail,
        customerPhone,
        customerAddress,
        lines,
        discountPercent,
        taxPercent,
        notes,
      },
      profile,
    )

  const handlePrint = () => {
    printInvoice(buildPrintable())
  }

  /**
   * Saves the invoice (so it has its final number), renders `INV-XXXX.pdf`,
   * downloads it, then auto-attaches it to the lead's documents.
   */
  const handlePdf = async () => {
    if (pdfBusy) {
      return
    }
    setPdfBusy(true)
    try {
      let currentId = savedId
      let currentNumber = savedNumber
      if (!savedId || dirty) {
        const saved = await persistDraft(true)
        if (!saved) {
          return
        }
        currentId = saved.id
        currentNumber = saved.invoiceNumber
      }
      if (!currentId || !currentNumber) {
        return
      }

      const pdf = await generateInvoicePdf(buildPrintable(currentNumber))
      downloadBlob(pdf.blob, pdf.fileName)

      if (seed.leadId) {
        try {
          const file = new File([pdf.blob], pdf.fileName, { type: 'application/pdf' })
          await uploadDocumentMutation.mutateAsync({
            leadId: seed.leadId,
            file,
            documentType: 'invoice',
            title: `Invoice ${currentNumber}`,
            invoiceId: currentId,
          })
          message.success(
            `Invoice ${currentNumber} PDF downloaded and saved to the lead's documents`,
          )
        } catch (uploadError) {
          message.warning(
            `Invoice ${currentNumber} PDF downloaded, but it could not be saved to the lead's documents: ${getErrorMessage(uploadError)}`,
          )
        }
      } else {
        message.success(`Invoice ${currentNumber} PDF downloaded`)
      }
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setPdfBusy(false)
    }
  }

  const companyLines = [profile.address, profile.email, profile.phone, profile.website]
    .filter((line): line is string => Boolean(line && line.trim() !== ''))
    .join('\n')

  const footerStatus = dirty
    ? 'Unsaved changes'
    : savedId
      ? 'Invoice saved'
      : 'New invoice — not saved yet'

  return (
    <Drawer
      open
      width={860}
      destroyOnHidden
      closable={false}
      maskClosable={!dirty}
      onClose={onClose}
      rootClassName="invoice-drawer-root"
      styles={{ body: { padding: 0 } }}
      title={
        <Flex align="center" gap={10}>
          <Button
            type="text"
            size="small"
            icon={<CloseOutlined />}
            onClick={onClose}
            aria-label="Close invoice"
          />
          <Typography.Text strong style={{ fontSize: 18 }}>
            {savedNumber ? `Invoice ${savedNumber}` : 'New invoice'}
          </Typography.Text>
          {seed.leadName ? <Tag style={{ marginInlineEnd: 0 }}>{seed.leadName}</Tag> : null}
        </Flex>
      }
      footer={
        <Flex justify="space-between" align="center" gap={12} wrap>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {footerStatus}
          </Typography.Text>
          <Flex gap={8} wrap>
            <Button onClick={onClose} disabled={saving || pdfBusy}>
              Close
            </Button>
            <Button icon={<PrinterOutlined />} onClick={handlePrint} disabled={pdfBusy}>
              Print
            </Button>
            <Button icon={<FilePdfOutlined />} loading={pdfBusy} onClick={() => void handlePdf()}>
              PDF
            </Button>
            <Button
              type="primary"
              icon={<SaveOutlined />}
              loading={saving}
              disabled={pdfBusy}
              onClick={() => void handleSave()}
            >
              Save invoice
            </Button>
          </Flex>
        </Flex>
      }
    >
      <ConfigProvider theme={paperTheme}>
        <div className="invoice-paper">
          <header className="invoice-paper__header">
            <div className="invoice-paper__company">
              {profile.logoUrl ? (
                <img className="invoice-paper__logo" src={profile.logoUrl} alt="" />
              ) : (
                <div className="invoice-paper__logo-fallback" aria-hidden="true">
                  {companyInitials(companyDisplayName(profile))}
                </div>
              )}
              <div>
                <div className="invoice-paper__company-name">
                  {companyDisplayName(profile) || 'Your company'}
                </div>
                {companyLines ? (
                  <div className="invoice-paper__company-lines">{companyLines}</div>
                ) : null}
              </div>
            </div>
            <div className="invoice-paper__title-block">
              <div className="invoice-paper__title">INVOICE</div>
              <div className="invoice-paper__number">{displayNumber}</div>
            </div>
          </header>

          <section className="invoice-paper__parties">
            <div className="invoice-paper__billed-to">
              <span className="invoice-paper__label">Billed To</span>
              <div className="invoice-paper__customer-fields">
                <Input
                  variant="borderless"
                  className="invoice-paper__field invoice-paper__customer-name"
                  placeholder="Customer name"
                  value={customerName}
                  onChange={(event) => {
                    setCustomerName(event.target.value)
                    clearError('customerName')
                    setDirty(true)
                  }}
                  aria-label="Customer name"
                />
                {errors.customerName ? (
                  <div className="invoice-paper__error">{errors.customerName}</div>
                ) : null}
                <Input
                  variant="borderless"
                  className="invoice-paper__field"
                  placeholder="Email"
                  value={customerEmail}
                  onChange={(event) => {
                    setCustomerEmail(event.target.value)
                    setDirty(true)
                  }}
                  aria-label="Customer email"
                />
                <Input
                  variant="borderless"
                  className="invoice-paper__field"
                  placeholder="Phone"
                  value={customerPhone}
                  onChange={(event) => {
                    setCustomerPhone(event.target.value)
                    setDirty(true)
                  }}
                  aria-label="Customer phone"
                />
                <Input.TextArea
                  variant="borderless"
                  className="invoice-paper__field"
                  placeholder="Address"
                  autoSize={{ minRows: 1, maxRows: 3 }}
                  value={customerAddress}
                  onChange={(event) => {
                    setCustomerAddress(event.target.value)
                    setDirty(true)
                  }}
                  aria-label="Customer address"
                />
              </div>
            </div>

            <div className="invoice-paper__meta">
              <div className="invoice-paper__meta-row">
                <span className="invoice-paper__meta-label">Invoice #</span>
                <span className="invoice-paper__meta-value invoice-paper__meta-value--number">
                  {displayNumber}
                </span>
              </div>
              <div className="invoice-paper__meta-row">
                <span className="invoice-paper__meta-label">Date</span>
                <DatePicker
                  variant="borderless"
                  format="DD MMM YYYY"
                  allowClear={false}
                  value={issueDate}
                  onChange={(value: Dayjs | null) => {
                    setIssueDate(value)
                    clearError('dueDate')
                    setDirty(true)
                  }}
                  aria-label="Invoice date"
                />
              </div>
              <div className="invoice-paper__meta-row">
                <span className="invoice-paper__meta-label">Due date</span>
                <DatePicker
                  variant="borderless"
                  format="DD MMM YYYY"
                  placeholder="No due date"
                  value={dueDate}
                  onChange={(value: Dayjs | null) => {
                    setDueDate(value)
                    clearError('dueDate')
                    setDirty(true)
                  }}
                  aria-label="Due date"
                />
              </div>
              {errors.dueDate ? <div className="invoice-paper__error">{errors.dueDate}</div> : null}
              <div className="invoice-paper__meta-row">
                <span className="invoice-paper__meta-label">Currency</span>
                <Select<InvoiceCurrency>
                  variant="borderless"
                  value={currency}
                  options={INVOICE_CURRENCIES.map((code) => ({ value: code, label: code }))}
                  onChange={(value) => {
                    setCurrency(value)
                    setDirty(true)
                  }}
                  aria-label="Currency"
                />
              </div>
            </div>
          </section>

          <section className="invoice-paper__items">
            <div className="invoice-paper__items-head">
              <span className="invoice-paper__label">Items</span>
              <Select<string>
                className="invoice-paper__picker"
                placeholder="Add product or service…"
                showSearch
                optionFilterProp="label"
                value={undefined}
                options={catalogOptions}
                onChange={handleAddCatalogSelection}
                notFoundContent={catalogItems.length ? undefined : 'No catalog items yet'}
                aria-label="Add product or service"
              />
            </div>

            {lines.length > 0 ? (
              <div className="invoice-paper__table-scroll">
                <div className="invoice-paper__table">
                  <div className="invoice-paper__grid invoice-paper__grid--head">
                    <span>#</span>
                    <span>Description</span>
                    <span className="align-end">Qty</span>
                    <span className="align-end">Unit price ({currency})</span>
                    <span className="align-end">Amount</span>
                    <span />
                  </div>
                  {lines.map((line, index) => (
                    <div className="invoice-paper__grid invoice-paper__row" key={line.key}>
                      <span className="invoice-paper__index">{index + 1}</span>
                      <Input
                        variant="borderless"
                        className="invoice-paper__field"
                        placeholder="Description"
                        value={line.description}
                        onChange={(event) =>
                          updateLine(line.key, { description: event.target.value })
                        }
                        aria-label={`Line ${index + 1} description`}
                      />
                      <InputNumber
                        variant="borderless"
                        className="invoice-paper__field"
                        min={0.01}
                        step={1}
                        precision={2}
                        controls={false}
                        value={line.quantity}
                        onChange={(value) =>
                          updateLine(line.key, {
                            quantity: typeof value === 'number' ? value : 0,
                          })
                        }
                        aria-label={`Line ${index + 1} quantity`}
                      />
                      <InputNumber
                        variant="borderless"
                        className="invoice-paper__field"
                        min={0}
                        step={1}
                        precision={2}
                        controls={false}
                        value={line.unitPrice}
                        onChange={(value) =>
                          updateLine(line.key, {
                            unitPrice: typeof value === 'number' ? value : 0,
                          })
                        }
                        aria-label={`Line ${index + 1} unit price`}
                      />
                      <span className="invoice-paper__amount">
                        {formatInvoiceMoney(lineAmount(line.quantity, line.unitPrice), currency)}
                      </span>
                      <Button
                        type="text"
                        size="small"
                        danger
                        className="invoice-paper__remove"
                        icon={<DeleteOutlined />}
                        onClick={() => removeLine(line.key)}
                        aria-label={`Remove line ${index + 1}`}
                      />
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="invoice-paper__empty">
                No line items yet. Pick a product or service above to add one.
              </div>
            )}
            {errors.items ? <div className="invoice-paper__error">{errors.items}</div> : null}
          </section>

          <div className="invoice-paper__totals">
            <div className="invoice-paper__total-row invoice-paper__total-row--plain">
              <span>Subtotal</span>
              <span className="invoice-paper__total-value">
                {formatInvoiceMoney(totals.subtotal, currency)}
              </span>
            </div>
            <div className="invoice-paper__total-row">
              <span>Discount</span>
              <InputNumber
                variant="borderless"
                className="invoice-paper__field"
                min={0}
                max={100}
                step={1}
                precision={2}
                controls={false}
                suffix="%"
                value={discountPercent}
                onChange={(value) => {
                  setDiscountPercent(typeof value === 'number' ? value : 0)
                  setDirty(true)
                }}
                aria-label="Discount percent"
              />
              <span className="invoice-paper__total-value">
                −{formatInvoiceMoney(totals.discountAmount, currency)}
              </span>
            </div>
            <div className="invoice-paper__total-row">
              <span>GST</span>
              <InputNumber
                variant="borderless"
                className="invoice-paper__field"
                min={0}
                max={100}
                step={1}
                precision={2}
                controls={false}
                suffix="%"
                value={taxPercent}
                onChange={(value) => {
                  setTaxAuto(false)
                  setTaxPercent(typeof value === 'number' ? value : 0)
                  setDirty(true)
                }}
                aria-label="Tax percent"
              />
              <span className="invoice-paper__total-value">
                +{formatInvoiceMoney(totals.taxAmount, currency)}
              </span>
            </div>
            <div className="invoice-paper__grand-total">
              <span className="invoice-paper__grand-label">Total</span>
              <span className="invoice-paper__grand-value">
                {formatInvoiceMoney(totals.total, currency)}
              </span>
            </div>
          </div>

          <div className="invoice-paper__notes">
            <span className="invoice-paper__label">Notes</span>
            <Input.TextArea
              variant="borderless"
              className="invoice-paper__field"
              placeholder="Payment terms, bank details or a thank-you note…"
              autoSize={{ minRows: 2, maxRows: 6 }}
              value={notes}
              onChange={(event) => {
                setNotes(event.target.value)
                setDirty(true)
              }}
              aria-label="Invoice notes"
            />
          </div>

          <div className="invoice-paper__thanks">Thank you for your business.</div>
        </div>
      </ConfigProvider>
    </Drawer>
  )
}
