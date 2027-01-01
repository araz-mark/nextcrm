import { App as AntApp, Form, Input, Select, Switch } from 'antd'
import { FormDrawer } from '@/components/ui/FormDrawer'
import { CONTACT_TYPE_OPTIONS } from '@/features/accounts/helpers'
import { useCreateContact, useUpdateContact } from '@/features/accounts/hooks'
import type {
  AccountingContact,
  ContactType,
  CreateAccountingContactInput,
  UpdateAccountingContactInput,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'

interface ContactFormValues {
  name: string
  contactType: ContactType
  email?: string
  phone?: string
  address?: string
  notes?: string
  isActive: boolean
}

interface ContactDrawerProps {
  open: boolean
  /** Existing contact to edit; `null` starts a new one. */
  contact?: AccountingContact | null
  onClose: () => void
}

/**
 * Create/edit an accounting contact (customer, vendor or both) used to filter
 * ledger statements and prefill bills and receipts.
 */
export function ContactDrawer({ open, contact = null, onClose }: ContactDrawerProps) {
  const { message } = AntApp.useApp()
  const createMutation = useCreateContact()
  const updateMutation = useUpdateContact()
  const isEdit = Boolean(contact)
  const submitting = createMutation.isPending || updateMutation.isPending

  const initialValues: Partial<ContactFormValues> = {
    name: contact?.name ?? '',
    contactType: contact?.contactType ?? 'customer',
    email: contact?.email ?? '',
    phone: contact?.phone ?? '',
    address: contact?.address ?? '',
    notes: contact?.notes ?? '',
    isActive: contact?.isActive ?? true,
  }

  const handleSubmit = async (values: ContactFormValues) => {
    const name = values.name.trim()
    const shared = {
      name,
      contactType: values.contactType,
      email: values.email?.trim() || null,
      phone: values.phone?.trim() || null,
      address: values.address?.trim() || null,
      notes: values.notes?.trim() || null,
      isActive: values.isActive !== false,
    }
    try {
      if (contact) {
        const input: UpdateAccountingContactInput = shared
        await updateMutation.mutateAsync({ id: contact.id, input })
        message.success(`Contact ${name} updated`)
      } else {
        const input: CreateAccountingContactInput = shared
        await createMutation.mutateAsync(input)
        message.success(`Contact ${name} added`)
      }
      onClose()
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <FormDrawer<ContactFormValues>
      key={contact?.id ?? 'new'}
      open={open}
      title={isEdit ? `Edit ${contact?.name ?? 'contact'}` : 'New contact'}
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={handleSubmit}
      submitText={isEdit ? 'Save changes' : 'Add contact'}
      width={480}
    >
      <Form.Item
        name="name"
        label="Name"
        rules={[
          { required: true, whitespace: true, message: 'Enter a name' },
          { max: 160, message: 'Keep the name under 160 characters' },
        ]}
      >
        <Input placeholder="Customer or vendor name" autoFocus />
      </Form.Item>
      <Form.Item
        name="contactType"
        label="Contact type"
        rules={[{ required: true, message: 'Choose the contact type' }]}
      >
        <Select options={CONTACT_TYPE_OPTIONS} />
      </Form.Item>
      <Form.Item
        name="email"
        label="Email (optional)"
        rules={[{ type: 'email', message: 'Enter a valid email address' }]}
      >
        <Input placeholder="billing@example.com" maxLength={160} />
      </Form.Item>
      <Form.Item name="phone" label="Phone (optional)">
        <Input placeholder="+92 300 0000000" maxLength={60} />
      </Form.Item>
      <Form.Item name="address" label="Address (optional)">
        <Input.TextArea rows={2} placeholder="Billing or delivery address" />
      </Form.Item>
      <Form.Item name="notes" label="Notes (optional)">
        <Input.TextArea rows={2} placeholder="Payment terms, contact person or any note" />
      </Form.Item>
      <Form.Item
        name="isActive"
        label="Active"
        valuePropName="checked"
        extra="Inactive contacts stay on past documents but are hidden from new selections."
      >
        <Switch />
      </Form.Item>
    </FormDrawer>
  )
}
