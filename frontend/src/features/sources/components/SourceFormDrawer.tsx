import { Form, Input } from 'antd'
import { FormDrawer } from '@/components/ui/FormDrawer'

/** Form shape shared by the create and edit drawers. */
export interface SourceFormValues {
  name: string
}

interface SourceFormDrawerProps {
  open: boolean
  mode: 'create' | 'edit'
  initialValues?: Partial<SourceFormValues>
  submitting?: boolean
  onClose: () => void
  onSubmit: (values: SourceFormValues) => Promise<void> | void
}

/** Create/rename drawer for lead sources. */
export function SourceFormDrawer({
  open,
  mode,
  initialValues,
  submitting = false,
  onClose,
  onSubmit,
}: SourceFormDrawerProps) {
  const isCreate = mode === 'create'

  return (
    <FormDrawer<SourceFormValues>
      open={open}
      title={isCreate ? 'New source' : 'Edit source'}
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={onSubmit}
      submitText={isCreate ? 'Add source' : 'Save changes'}
      width={440}
    >
      <Form.Item
        name="name"
        label="Source name"
        rules={[
          { required: true, whitespace: true, message: 'Enter a source name' },
          { max: 100, message: 'Keep the name under 100 characters' },
        ]}
      >
        <Input placeholder="e.g. Google" autoFocus />
      </Form.Item>
    </FormDrawer>
  )
}
