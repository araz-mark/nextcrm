import {
  Alert,
  App as AntApp,
  Button,
  DatePicker,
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
import { useMemo } from 'react'
import {
  DIRECTION_OPTIONS,
  formatAccountingMoney,
  roundMoney,
} from '@/features/accounts/helpers'
import {
  useAccountingFormOptions,
  useCreatePayment,
  useUpdatePayment,
} from '@/features/accounts/hooks'
import type {
  AccountingFormOptions,
  AccountingPayment,
  CreatePaymentInput,
  OpenBillOption,
  OpenInvoiceOption,
  PaymentDirection,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'

interface PaymentFormValues {
  direction: PaymentDirection
  financialAccountId: string
  contactId?: string | null
  partyName?: string
  invoiceId?: string | null
  billId?: string | null
  categoryAccountId?: string | null
  amount: number | null
  paymentDate: Dayjs
  reference?: string
  notes?: string
}

interface PaymentDrawerProps {
  open: boolean
  /** Existing payment to edit; `null` starts a new record. */
  payment?: AccountingPayment | null
  /** Prefill direction for a new record. */
  initialDirection?: PaymentDirection
  /** Prefill the invoice (receipt) or bill (payment) for a new record. */
  initialInvoiceId?: string | null
  initialBillId?: string | null
  onClose: () => void
}

/**
 * Records money in (receipt, optionally applied to a customer invoice) or money
 * out (payment, optionally applied to a vendor bill) through a chosen money
 * account / channel. The backend validates limits and posts the journal entry.
 */
export function PaymentDrawer({
  open,
  payment = null,
  initialDirection,
  initialInvoiceId = null,
  initialBillId = null,
  onClose,
}: PaymentDrawerProps) {
  if (!open) {
    return null
  }
  return (
    <PaymentDrawerContent
      key={payment?.id ?? `${initialDirection ?? 'in'}-${initialInvoiceId ?? ''}-${initialBillId ?? ''}`}
      payment={payment}
      initialDirection={initialDirection}
      initialInvoiceId={initialInvoiceId}
      initialBillId={initialBillId}
      onClose={onClose}
    />
  )
}

interface PaymentDrawerContentProps {
  payment: AccountingPayment | null
  initialDirection?: PaymentDirection
  initialInvoiceId: string | null
  initialBillId: string | null
  onClose: () => void
}

/** Loads accounts/contacts/open documents once, then renders the form. */
function PaymentDrawerContent({
  payment,
  initialDirection,
  initialInvoiceId,
  initialBillId,
  onClose,
}: PaymentDrawerContentProps) {
  const optionsQuery = useAccountingFormOptions(true)

  if (optionsQuery.isError) {
    return (
      <Drawer open width={580} destroyOnHidden onClose={onClose} title="Record payment">
        <Alert
          type="error"
          showIcon
          message="Could not load payment options"
          description={getErrorMessage(optionsQuery.error)}
          action={
            <Button size="small" onClick={() => void optionsQuery.refetch()}>
              Retry
            </Button>
          }
        />
      </Drawer>
    )
  }

  if (!optionsQuery.data) {
    return (
      <Drawer open width={580} destroyOnHidden onClose={onClose} title="Record payment">
        <Flex align="center" justify="center" style={{ minHeight: 240 }}>
          <Spin tip="Loading options…" />
        </Flex>
      </Drawer>
    )
  }

  return (
    <PaymentForm
      options={optionsQuery.data}
      payment={payment}
      initialDirection={initialDirection}
      initialInvoiceId={initialInvoiceId}
      initialBillId={initialBillId}
      onClose={onClose}
    />
  )
}

interface PaymentFormProps {
  options: AccountingFormOptions
  payment: AccountingPayment | null
  initialDirection?: PaymentDirection
  initialInvoiceId: string | null
  initialBillId: string | null
  onClose: () => void
}

function PaymentForm({
  options,
  payment,
  initialDirection,
  initialInvoiceId,
  initialBillId,
  onClose,
}: PaymentFormProps) {
  const { message } = AntApp.useApp()
  const [form] = Form.useForm<PaymentFormValues>()
  const createMutation = useCreatePayment()
  const updateMutation = useUpdatePayment()
  const submitting = createMutation.isPending || updateMutation.isPending

  const directionWatch = Form.useWatch('direction', form)
  const direction: PaymentDirection =
    directionWatch ?? payment?.direction ?? initialDirection ?? 'in'

  const invoiceIdWatch = Form.useWatch('invoiceId', form)
  const billIdWatch = Form.useWatch('billId', form)
  const invoiceId = invoiceIdWatch ?? payment?.invoiceId ?? initialInvoiceId ?? null
  const billId = billIdWatch ?? payment?.billId ?? initialBillId ?? null
  const linked = direction === 'in' ? Boolean(invoiceId) : Boolean(billId)

  const existingFinancialAccountId = payment?.financialAccountId ?? null
  const existingContactId = payment?.contactId ?? null
  const existingCategoryAccountId = payment?.categoryAccountId ?? null

  const activeAccounts = useMemo(
    () =>
      options.financialAccounts.filter(
        (account) => account.isActive || account.id === existingFinancialAccountId,
      ),
    [existingFinancialAccountId, options.financialAccounts],
  )

  const contactOptions = useMemo(() => {
    const filtered = options.contacts.filter((contact) => {
      if (!contact.isActive && contact.id !== existingContactId) {
        return false
      }
      if (contact.contactType === 'both') {
        return true
      }
      return direction === 'in'
        ? contact.contactType === 'customer'
        : contact.contactType === 'vendor'
    })
    if (existingContactId && !filtered.some((contact) => contact.id === existingContactId)) {
      const existing = options.contacts.find((contact) => contact.id === existingContactId)
      if (existing) {
        return [existing, ...filtered]
      }
    }
    return filtered
  }, [direction, existingContactId, options.contacts])

  const categoryAccounts = useMemo(() => {
    const wanted = direction === 'in' ? 'income' : 'expense'
    return options.ledgerAccounts.filter(
      (account) =>
        account.accountType === wanted &&
        (account.isActive || account.id === existingCategoryAccountId),
    )
  }, [direction, existingCategoryAccountId, options.ledgerAccounts])

  const invoiceOptions = useMemo<OpenInvoiceOption[]>(() => {
    const list = [...options.openInvoices]
    if (payment?.invoiceId && !list.some((invoice) => invoice.id === payment.invoiceId)) {
      list.unshift({
        id: payment.invoiceId,
        invoiceNumber: payment.invoiceNumber ?? 'Linked invoice',
        issueDate: payment.paymentDate,
        dueDate: null,
        currency: 'PKR',
        customerName: payment.partyName,
        total: payment.amount,
        paidAmount: payment.amount,
        balanceDue: payment.amount,
      })
    }
    return list
  }, [options.openInvoices, payment])

  const billOptions = useMemo<OpenBillOption[]>(() => {
    const list = [...options.openBills]
    if (payment?.billId && !list.some((bill) => bill.id === payment.billId)) {
      list.unshift({
        id: payment.billId,
        billNumber: payment.billNumber ?? 'Linked bill',
        issueDate: payment.paymentDate,
        dueDate: null,
        currency: 'PKR',
        vendorName: payment.partyName,
        total: payment.amount,
        paidAmount: payment.amount,
        balanceDue: payment.amount,
      })
    }
    return list
  }, [options.openBills, payment])

  const initialValues = useMemo<PaymentFormValues>(() => {
    if (payment) {
      return {
        direction: payment.direction,
        financialAccountId: payment.financialAccountId,
        contactId: payment.contactId,
        partyName: payment.partyName,
        invoiceId: payment.invoiceId,
        billId: payment.billId,
        categoryAccountId: payment.categoryAccountId,
        amount: payment.amount,
        paymentDate: payment.paymentDate ? dayjs(payment.paymentDate) : dayjs(),
        reference: payment.reference ?? '',
        notes: payment.notes ?? '',
      }
    }
    const dir: PaymentDirection = initialDirection ?? 'in'
    const defaultAccount =
      options.financialAccounts.find((account) => account.isActive) ??
      options.financialAccounts[0]
    const prefInvoice = initialInvoiceId
      ? options.openInvoices.find((invoice) => invoice.id === initialInvoiceId)
      : undefined
    const prefBill = initialBillId
      ? options.openBills.find((bill) => bill.id === initialBillId)
      : undefined
    return {
      direction: dir,
      financialAccountId: defaultAccount?.id ?? '',
      contactId: null,
      partyName: prefInvoice?.customerName ?? prefBill?.vendorName ?? '',
      invoiceId: dir === 'in' ? initialInvoiceId : null,
      billId: dir === 'out' ? initialBillId : null,
      categoryAccountId: null,
      amount: prefInvoice?.balanceDue ?? prefBill?.balanceDue ?? 0,
      paymentDate: dayjs(),
      reference: '',
      notes: '',
    }
  }, [initialBillId, initialDirection, initialInvoiceId, options, payment])

  const selectedInvoice = invoiceOptions.find((invoice) => invoice.id === invoiceId)
  const selectedBill = billOptions.find((bill) => bill.id === billId)
  const showExistingBalance =
    Boolean(selectedInvoice || selectedBill) &&
    selectedInvoice?.id !== payment?.invoiceId &&
    selectedBill?.id !== payment?.billId

  const handleDirectionChange = (next: PaymentDirection) => {
    form.setFieldsValue({
      direction: next,
      invoiceId: null,
      billId: null,
      categoryAccountId: null,
    })
  }

  const handleInvoiceChange = (value: string | undefined) => {
    form.setFieldsValue({ invoiceId: value ?? null, categoryAccountId: null })
    const invoice = invoiceOptions.find((entry) => entry.id === value)
    if (invoice) {
      form.setFieldsValue({
        partyName: invoice.customerName,
        amount: invoice.balanceDue > 0 ? invoice.balanceDue : form.getFieldValue('amount'),
      })
    }
  }

  const handleBillChange = (value: string | undefined) => {
    form.setFieldsValue({ billId: value ?? null, categoryAccountId: null })
    const bill = billOptions.find((entry) => entry.id === value)
    if (bill) {
      form.setFieldsValue({
        partyName: bill.vendorName,
        amount: bill.balanceDue > 0 ? bill.balanceDue : form.getFieldValue('amount'),
      })
    }
  }

  const handleSubmit = async () => {
    let values: PaymentFormValues
    try {
      values = await form.validateFields()
    } catch {
      return
    }
    const dir = values.direction
    const isLinked = dir === 'in' ? Boolean(values.invoiceId) : Boolean(values.billId)
    const payload: CreatePaymentInput = {
      direction: dir,
      financialAccountId: values.financialAccountId,
      contactId: values.contactId || null,
      partyName: (values.partyName ?? '').trim() || null,
      invoiceId: dir === 'in' ? (values.invoiceId ?? null) : null,
      billId: dir === 'out' ? (values.billId ?? null) : null,
      categoryAccountId: isLinked ? null : (values.categoryAccountId ?? null),
      amount: roundMoney(values.amount ?? 0),
      paymentDate: values.paymentDate ? values.paymentDate.format('YYYY-MM-DD') : null,
      reference: values.reference?.trim() || null,
      notes: values.notes?.trim() || null,
    }
    try {
      if (payment) {
        const updated = await updateMutation.mutateAsync({ id: payment.id, input: payload })
        message.success(
          `${updated.direction === 'in' ? 'Receipt' : 'Payment'} ${updated.paymentNumber} updated`,
        )
      } else {
        const created = await createMutation.mutateAsync(payload)
        message.success(
          `${created.direction === 'in' ? 'Receipt' : 'Payment'} ${created.paymentNumber} recorded`,
        )
      }
      onClose()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const title = payment
    ? `Edit ${payment.paymentNumber}`
    : `Record receipt / payment · ${options.nextPaymentNumber}`

  return (
    <Drawer
      open
      width={580}
      destroyOnHidden
      title={title}
      onClose={onClose}
      footer={
        <Flex justify="flex-end" gap={8}>
          <Button onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button type="primary" loading={submitting} onClick={() => void handleSubmit()}>
            {payment ? 'Save changes' : direction === 'in' ? 'Record receipt' : 'Record payment'}
          </Button>
        </Flex>
      }
    >
      <Form<PaymentFormValues>
        form={form}
        layout="vertical"
        requiredMark="optional"
        initialValues={initialValues}
        onFinish={() => void handleSubmit()}
      >
        <Form.Item
          name="direction"
          label="Movement"
          rules={[{ required: true, message: 'Choose money in or money out' }]}
        >
          <Select
            options={DIRECTION_OPTIONS}
            disabled={Boolean(payment)}
            onChange={handleDirectionChange}
          />
        </Form.Item>

        <Form.Item
          name="financialAccountId"
          label="Money account (channel)"
          rules={[{ required: true, message: 'Choose the money account' }]}
          extra={
            activeAccounts.length === 0
              ? 'No active money accounts yet — add a bank account, cash box or wallet under Accounts & contacts first.'
              : undefined
          }
        >
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="Bank, cash, JazzCash, card…"
            options={activeAccounts.map((account) => ({
              value: account.id,
              label: `${account.name} · ${account.currency}${account.provider ? ` · ${account.provider}` : ''}`,
            }))}
          />
        </Form.Item>

        {direction === 'in' ? (
          <Form.Item
            name="invoiceId"
            label="Apply to invoice (optional)"
            extra="Leave empty for an unapplied receipt such as other income."
          >
            <Select
              showSearch
              optionFilterProp="label"
              allowClear
              placeholder="Select an open customer invoice"
              onChange={handleInvoiceChange}
              options={invoiceOptions.map((invoice) => ({
                value: invoice.id,
                label: `${invoice.invoiceNumber} · ${invoice.customerName} · ${formatAccountingMoney(invoice.balanceDue, invoice.currency)} due`,
              }))}
            />
          </Form.Item>
        ) : (
          <Form.Item
            name="billId"
            label="Apply to vendor bill (optional)"
            extra="Leave empty for an unapplied payment such as an operating expense."
          >
            <Select
              showSearch
              optionFilterProp="label"
              allowClear
              placeholder="Select an open vendor bill"
              onChange={handleBillChange}
              options={billOptions.map((bill) => ({
                value: bill.id,
                label: `${bill.billNumber} · ${bill.vendorName} · ${formatAccountingMoney(bill.balanceDue, bill.currency)} due`,
              }))}
            />
          </Form.Item>
        )}

        {selectedInvoice || selectedBill ? (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message={
              selectedInvoice
                ? `Receipt against invoice ${selectedInvoice.invoiceNumber}`
                : `Payment against bill ${selectedBill?.billNumber ?? ''}`
            }
            description={
              showExistingBalance
                ? `Outstanding balance: ${formatAccountingMoney(
                    selectedInvoice ? selectedInvoice.balanceDue : (selectedBill?.balanceDue ?? 0),
                    selectedInvoice ? selectedInvoice.currency : (selectedBill?.currency ?? 'PKR'),
                  )}. Cannot exceed this amount.`
                : 'This entry is already linked; changing the amount is validated against the document.'
            }
          />
        ) : null}

        {!linked ? (
          <Form.Item
            name="categoryAccountId"
            label={direction === 'in' ? 'Income category (optional)' : 'Expense category (optional)'}
            extra={
              direction === 'in'
                ? 'Defaults to Other Income on the ledger when left empty.'
                : 'Defaults to Operating Expenses on the ledger when left empty.'
            }
          >
            <Select
              showSearch
              optionFilterProp="label"
              allowClear
              placeholder={
                direction === 'in' ? 'Choose an income account' : 'Choose an expense account'
              }
              options={categoryAccounts.map((account) => ({
                value: account.id,
                label: `${account.code} · ${account.name}`,
              }))}
            />
          </Form.Item>
        ) : null}

        <Form.Item
          name="partyName"
          label={direction === 'in' ? 'Received from' : 'Paid to'}
          rules={[
            { required: true, whitespace: true, message: 'Enter the party name' },
            { max: 200, message: 'Keep the name under 200 characters' },
          ]}
        >
          <Input placeholder="Customer, vendor or other party" />
        </Form.Item>

        <Form.Item
          name="contactId"
          label="Contact (optional)"
          extra="Link this entry to a saved customer or vendor for filtered statements."
        >
          <Select
            showSearch
            optionFilterProp="label"
            allowClear
            placeholder="Choose a saved contact"
            options={contactOptions.map((contact) => ({
              value: contact.id,
              label: contact.name,
            }))}
          />
        </Form.Item>

        <Flex gap={12} wrap>
          <Form.Item
            name="amount"
            label="Amount"
            style={{ flex: '1 1 180px' }}
            rules={[
              { required: true, message: 'Enter an amount' },
              { type: 'number', min: 0.01, message: 'Amount must be greater than 0' },
            ]}
          >
            <InputNumber
              min={0.01}
              step={0.01}
              precision={2}
              style={{ width: '100%' }}
              placeholder="0.00"
            />
          </Form.Item>
          <Form.Item
            name="paymentDate"
            label="Date"
            style={{ flex: '1 1 160px' }}
            rules={[{ required: true, message: 'Pick a date' }]}
          >
            <DatePicker style={{ width: '100%' }} format="DD MMM YYYY" />
          </Form.Item>
        </Flex>

        <Form.Item name="reference" label="Reference (optional)">
          <Input placeholder="Cheque no, transaction ID, slip no…" maxLength={120} />
        </Form.Item>

        <Form.Item name="notes" label="Notes (optional)">
          <Input.TextArea rows={2} placeholder="Any additional detail for this entry" />
        </Form.Item>

        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Every entry posts a balanced double-entry journal: money accounts move against
          receivables, payables or the chosen income/expense category.
        </Typography.Text>
      </Form>
    </Drawer>
  )
}
