import { DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import { Button, Flex, Input, Select, Typography } from 'antd'
import { ATTRIBUTE_TYPE_OPTIONS } from '@/features/catalog/constants'
import { createAttributeRow } from '@/features/catalog/helpers'
import type { AttributeRow, CatalogAttributeType } from '@/features/catalog/types'

interface KeyValueEditorProps {
  value: AttributeRow[]
  onChange: (rows: AttributeRow[]) => void
  addLabel?: string
  hint?: string
  disabled?: boolean
}

const BOOLEAN_OPTIONS = [
  { value: 'true', label: 'Yes' },
  { value: 'false', label: 'No' },
]

/**
 * Controlled key/value editor for the `attributes` jsonb columns on items and
 * variants. Values are typed (text / number / yes-no / list) so the payload
 * sent back to the backend keeps proper JSON types.
 */
export function KeyValueEditor({
  value,
  onChange,
  addLabel = 'Add attribute',
  hint,
  disabled = false,
}: KeyValueEditorProps) {
  const updateRow = (uid: string, patch: Partial<AttributeRow>) => {
    onChange(value.map((row) => (row.uid === uid ? { ...row, ...patch } : row)))
  }

  const handleTypeChange = (row: AttributeRow, type: CatalogAttributeType) => {
    let nextValue = row.value
    if (type === 'boolean') {
      nextValue = row.value.trim().toLowerCase() === 'true' ? 'true' : 'false'
    }
    updateRow(row.uid, { type, value: nextValue })
  }

  return (
    <Flex vertical gap={8}>
      {hint ? (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {hint}
        </Typography.Text>
      ) : null}

      {value.length === 0 ? (
        <Typography.Text type="secondary">No attributes yet.</Typography.Text>
      ) : (
        value.map((row) => (
          <Flex key={row.uid} gap={8} align="center" wrap="wrap">
            <Input
              value={row.key}
              disabled={disabled}
              placeholder="Key (e.g. material)"
              style={{ flex: '1 1 160px', minWidth: 140 }}
              onChange={(event) => updateRow(row.uid, { key: event.target.value })}
            />
            <Select
              value={row.type}
              disabled={disabled}
              options={ATTRIBUTE_TYPE_OPTIONS}
              style={{ width: 150 }}
              onChange={(type: CatalogAttributeType) => handleTypeChange(row, type)}
            />
            <div style={{ flex: '1 1 180px', minWidth: 160 }}>
              {row.type === 'boolean' ? (
                <Select
                  value={row.value === 'true' ? 'true' : 'false'}
                  disabled={disabled}
                  options={BOOLEAN_OPTIONS}
                  style={{ width: '100%' }}
                  onChange={(next: string) => updateRow(row.uid, { value: next })}
                />
              ) : (
                <Input
                  value={row.value}
                  disabled={disabled}
                  type={row.type === 'number' ? 'number' : 'text'}
                  step={row.type === 'number' ? 'any' : undefined}
                  placeholder={row.type === 'list' ? 'Comma separated values' : 'Value'}
                  onChange={(event) => updateRow(row.uid, { value: event.target.value })}
                />
              )}
            </div>
            <Button
              type="text"
              danger
              disabled={disabled}
              icon={<DeleteOutlined />}
              aria-label="Remove attribute"
              onClick={() => onChange(value.filter((entry) => entry.uid !== row.uid))}
            />
          </Flex>
        ))
      )}

      <Button
        type="dashed"
        icon={<PlusOutlined />}
        disabled={disabled}
        onClick={() => onChange([...value, createAttributeRow()])}
        block
      >
        {addLabel}
      </Button>
    </Flex>
  )
}
