import { Form, Input, InputNumber } from 'antd'
import { FormDrawer } from '@/components/ui/FormDrawer'

/** Form shape shared by the create and edit drawers. */
export interface StageFormValues {
  name: string
  position: number
}

interface StageFormDrawerProps {
  open: boolean
  mode: 'create' | 'edit'
  initialValues?: Partial<StageFormValues>
  /** Highest selectable order number (the pipeline length, +1 when adding). */
  maxPosition?: number
  submitting?: boolean
  onClose: () => void
  onSubmit: (values: StageFormValues) => Promise<void> | void
}

/** Create/rename drawer for custom stages; order is also editable here. */
export function StageFormDrawer({
  open,
  mode,
  initialValues,
  maxPosition,
  submitting = false,
  onClose,
  onSubmit,
}: StageFormDrawerProps) {
  const isCreate = mode === 'create'

  return (
    <FormDrawer<StageFormValues>
      open={open}
      title={isCreate ? 'New stage' : 'Edit stage'}
      initialValues={initialValues}
      submitting={submitting}
      onClose={onClose}
      onSubmit={onSubmit}
      submitText={isCreate ? 'Add stage' : 'Save changes'}
      width={440}
    >
      <Form.Item
        name="name"
        label="Stage name"
        rules={[
          { required: true, whitespace: true, message: 'Enter a stage name' },
          { max: 100, message: 'Keep the name under 100 characters' },
        ]}
      >
        <Input placeholder="e.g. Email Sent" autoFocus />
      </Form.Item>
      <Form.Item
        name="position"
        label="Order number"
        extra="1 is the first stage in the pipeline. You can also change the order with the arrows in the table."
        rules={[{ required: true, message: 'Enter an order number' }]}
      >
        <InputNumber
          min={1}
          max={maxPosition}
          precision={0}
          style={{ width: '100%' }}
          placeholder="1"
        />
      </Form.Item>
    </FormDrawer>
  )
}
