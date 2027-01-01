import { App as AntApp, Form, Input, Select, Switch } from 'antd'
import { FormDrawer } from '@/components/ui/FormDrawer'
import { ACCOUNT_TYPE_OPTIONS } from '@/features/accounts/helpers'
import { useCreateLedgerAccount, useUpdateLedgerAccount } from '@/features/accounts/hooks'
import type {
  AccountType,
  CreateLedgerAccountInput,
  LedgerAccount,
  UpdateLedgerAccountInput,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'

interface LedgerAccountFormValues {
  code: string
  name: string
  accountType: AccountType
  accountSubtype?: string
  description?: string
  isActive: boolean
}

interface LedgerAccountDrawerProps {
  open: boolean
  /** Existing ledger account to edit; `null` starts a new one. */
  account?: LedgerAccount | null
  onClose: () => void
}

/**
 * Create/edit a chart-of-accounts entry. Code and type are fixed at creation
 * because posted journal lines depend on them; only name, subtype, description
 * and active flag can change afterwards.
 */
export function LedgerAccountDrawer({
  open,
  account = null,
  onClose,
}: LedgerAccountDrawerProps) {
  const { message } = AntApp.useApp()
  const createMutation = useCreateLedgerAccount()
  const updateMutation = useUpdateLedgerAccount()
  const isEdit = Boolean(account)
  const submitting = createMutation.isPending || updateMutation.isPending

  const initialValues: Partial<LedgerAccountFormValues> = {
    code: account?.code ?? '',
    name: account?.name ?? '',
    accountType: account?.accountType ?? 'expense',
    accountSubtype: account?.accountSubtype ?? '',
    description: account?.description ?? '',
    isActive: account?.isActive ?? true,
  }

  const handleSubmit = async (values: LedgerAccountFormValues) => {
    const name = values.name.trim()
    const accountSubtype = values.accountSubtype?.trim() || null
    const description = values.description?.trim() || null
    try {
      if (account) {
        const input: UpdateLedgerAccountInput = {
          name,
          accountSubtype,
          description,
          isActive: values.isActive !== false,
        }
        await updateMutation.mutateAsync({ id: account.id, input })
        message.success(`Ledger account ${account.code} updated`)
      } else {
        const input: CreateLedgerAccountInput = {
          code: values.code.trim(),
          name,
          accountType: values.accountType,
          accountSubtype,
          description,
          isActive: values.isActive !== false,
        }
        const created = await createMutation.mutateAsync(input)
        message.success(`Ledger account ${created.code} created`)
      }
      onClose()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <FormDrawer<LedgerAccountFormValues>
      key={account?.id ?? 'new'}
      open={open}
      title={
        isEdit ? `Edit ${account?.code ?? 'ledger account'}` : 'New ledger account'
      }
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={handleSubmit}
      submitText={isEdit ? 'Save changes' : 'Create account'}
      width={480}
    >
      <Form.Item
        name="code"
        label="Account code"
        rules={[
          { required: true, whitespace: true, message: 'Enter an account code' },
          { max: 20, message: 'Keep the code under 20 characters' },
        ]}
        extra={isEdit ? 'The code cannot be changed once the account exists.' : 'Unique per tenant, e.g. 5200.'}
      >
        <Input placeholder="e.g. 5200" disabled={isEdit} />
      </Form.Item>
      <Form.Item
        name="name"
        label="Account name"
        rules={[
          { required: true, whitespace: true, message: 'Enter an account name' },
          { max: 160, message: 'Keep the name under 160 characters' },
        ]}
      >
        <Input placeholder="e.g. Marketing expense" autoFocus={isEdit} />
      </Form.Item>
      <Form.Item
        name="accountType"
        label="Account type"
        rules={[{ required: true, message: 'Choose the account type' }]}
        extra={
          isEdit
            ? 'The type cannot be changed once the account exists.'
            : 'Assets and expenses increase on debit; liabilities, equity and income on credit.'
        }
      >
        <Select options={ACCOUNT_TYPE_OPTIONS} disabled={isEdit} />
      </Form.Item>
      <Form.Item
        name="accountSubtype"
        label="Subtype (optional)"
        extra="Use cost_of_goods_sold for inventory purchases so they report as COGS on the profit & loss statement."
      >
        <Input placeholder="e.g. operating_expense, cost_of_goods_sold" maxLength={80} />
      </Form.Item>
      <Form.Item name="description" label="Description (optional)">
        <Input.TextArea rows={2} placeholder="What this account is used for" />
      </Form.Item>
      <Form.Item
        name="isActive"
        label="Active"
        valuePropName="checked"
        extra="Inactive accounts stay in reports but cannot be selected for new entries."
      >
        <Switch />
      </Form.Item>
    </FormDrawer>
  )
}
