import { Form, Input } from 'antd'
import { FormDrawer } from '@/components/ui/FormDrawer'

/** Form shape shared by the create and edit drawers. */
export interface TagFormValues {
  name: string
}

interface TagFormDrawerProps {
  open: boolean
  mode: 'create' | 'edit'
  initialValues?: Partial<TagFormValues>
  submitting?: boolean
  onClose: () => void
  onSubmit: (values: TagFormValues) => Promise<void> | void
}

/** Create/rename drawer for lead tags. */
export function TagFormDrawer({
  open,
  mode,
  initialValues,
  submitting = false,
  onClose,
  onSubmit,
}: TagFormDrawerProps) {
  const isCreate = mode === 'create'

  return (
    <FormDrawer<TagFormValues>
      open={open}
      title={isCreate ? 'New tag' : 'Edit tag'}
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={onSubmit}
      submitText={isCreate ? 'Add tag' : 'Save changes'}
      width={440}
    >
      <Form.Item
        name="name"
        label="Tag name"
        rules={[
          { required: true, whitespace: true, message: 'Enter a tag name' },
          { max: 100, message: 'Keep the name under 100 characters' },
        ]}
      >
        <Input placeholder="e.g. VIP" autoFocus />
      </Form.Item>
    </FormDrawer>
  )
}
