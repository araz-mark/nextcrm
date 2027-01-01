import { App as AntApp, Form, Input, Select, Switch } from 'antd'
import { FormDrawer } from '@/components/ui/FormDrawer'
import {
  ACCOUNTING_CURRENCIES,
  FINANCIAL_KIND_OPTIONS,
} from '@/features/accounts/helpers'
import {
  useCreateFinancialAccount,
  useUpdateFinancialAccount,
} from '@/features/accounts/hooks'
import type {
  AccountingCurrency,
  CreateFinancialAccountInput,
  FinancialAccount,
  FinancialAccountKind,
  UpdateFinancialAccountInput,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'

interface FinancialAccountFormValues {
  name: string
  kind: FinancialAccountKind
  provider?: string
  accountNumber?: string
  currency: AccountingCurrency
  notes?: string
  isActive: boolean
}

interface FinancialAccountDrawerProps {
  open: boolean
  /** Existing money account to edit; `null` starts a new one. */
  account?: FinancialAccount | null
  onClose: () => void
}

/**
 * Create/edit a money account: the channel physical money moves through
 * (bank account, cash box, JazzCash / Easypaisa wallet, card, other). Each one
 * is backed by its own asset ledger account.
 */
export function FinancialAccountDrawer({
  open,
  account = null,
  onClose,
}: FinancialAccountDrawerProps) {
  const { message } = AntApp.useApp()
  const createMutation = useCreateFinancialAccount()
  const updateMutation = useUpdateFinancialAccount()
  const isEdit = Boolean(account)
  const submitting = createMutation.isPending || updateMutation.isPending

  const initialValues: Partial<FinancialAccountFormValues> = {
    name: account?.name ?? '',
    kind: account?.kind ?? 'bank',
    provider: account?.provider ?? '',
    accountNumber: account?.accountNumber ?? '',
    currency: account?.currency ?? 'PKR',
    notes: account?.notes ?? '',
    isActive: account?.isActive ?? true,
  }

  const handleSubmit = async (values: FinancialAccountFormValues) => {
    const name = values.name.trim()
    const shared = {
      name,
      kind: values.kind,
      provider: values.provider?.trim() || null,
      accountNumber: values.accountNumber?.trim() || null,
      currency: values.currency,
      notes: values.notes?.trim() || null,
      isActive: values.isActive !== false,
    }
    try {
      if (account) {
        const input: UpdateFinancialAccountInput = shared
        await updateMutation.mutateAsync({ id: account.id, input })
        message.success(`Money account ${name} updated`)
      } else {
        const input: CreateFinancialAccountInput = shared
        await createMutation.mutateAsync(input)
        message.success(`Money account ${name} added`)
      }
      onClose()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <FormDrawer<FinancialAccountFormValues>
      key={account?.id ?? 'new'}
      open={open}
      title={isEdit ? `Edit ${account?.name ?? 'money account'}` : 'New money account'}
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={handleSubmit}
      submitText={isEdit ? 'Save changes' : 'Add account'}
      width={480}
    >
      <Form.Item
        name="name"
        label="Account name"
        rules={[
          { required: true, whitespace: true, message: 'Enter an account name' },
          { max: 120, message: 'Keep the name under 120 characters' },
        ]}
      >
        <Input placeholder="e.g. Meezan Bank, JazzCash, Cash in hand" autoFocus />
      </Form.Item>
      <Form.Item
        name="kind"
        label="Account type"
        rules={[{ required: true, message: 'Choose the account type' }]}
      >
        <Select options={FINANCIAL_KIND_OPTIONS} />
      </Form.Item>
      <Form.Item name="provider" label="Provider (optional)">
        <Input placeholder="e.g. Meezan, Jazz, Easypaisa, Visa" maxLength={120} />
      </Form.Item>
      <Form.Item name="accountNumber" label="Account / wallet / card number (optional)">
        <Input placeholder="IBAN, mobile number or last digits" maxLength={120} />
      </Form.Item>
      <Form.Item
        name="currency"
        label="Currency"
        rules={[{ required: true, message: 'Choose a currency' }]}
      >
        <Select
          options={ACCOUNTING_CURRENCIES.map((code) => ({ value: code, label: code }))}
        />
      </Form.Item>
      <Form.Item name="notes" label="Notes (optional)">
        <Input.TextArea rows={2} placeholder="Branch, purpose or any note for the team" />
      </Form.Item>
      <Form.Item
        name="isActive"
        label="Active"
        valuePropName="checked"
        extra="Inactive accounts stay in history but cannot be chosen for new receipts or payments."
      >
        <Switch />
      </Form.Item>
    </FormDrawer>
  )
}
