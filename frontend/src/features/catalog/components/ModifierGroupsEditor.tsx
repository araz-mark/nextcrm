import { ArrowDownOutlined, ArrowUpOutlined, DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import { Button, Card, Flex, Input, InputNumber, Select, Switch, theme, Typography } from 'antd'
import { Field } from '@/features/catalog/components/Field'
import { SELECTION_TYPE_OPTIONS } from '@/features/catalog/constants'
import { createModifierGroupDraft, createModifierOptionDraft } from '@/features/catalog/draftMappers'
import type {
  ModifierGroupDraft,
  ModifierOptionDraft,
  ModifierSelectionType,
} from '@/features/catalog/types'

interface ModifierGroupsEditorProps {
  groups: ModifierGroupDraft[]
  onChange: (groups: ModifierGroupDraft[]) => void
}

function readNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === '') {
    return null
  }
  const parsed = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

/**
 * Editor for non-stock modifier groups (e.g. Size, Extra toppings). Single
 * selection groups always save with max_select = 1 and required groups with
 * min_select >= 1, matching the backend invariants.
 */
export function ModifierGroupsEditor({ groups, onChange }: ModifierGroupsEditorProps) {
  const { token } = theme.useToken()

  const updateGroup = (uid: string, patch: Partial<ModifierGroupDraft>) => {
    onChange(groups.map((group) => (group.uid === uid ? { ...group, ...patch } : group)))
  }

  const updateOption = (
    groupUid: string,
    optionUid: string,
    patch: Partial<ModifierOptionDraft>,
  ) => {
    onChange(
      groups.map((group) =>
        group.uid === groupUid
          ? {
              ...group,
              options: group.options.map((option) =>
                option.uid === optionUid ? { ...option, ...patch } : option,
              ),
            }
          : group,
      ),
    )
  }

  const removeOption = (groupUid: string, optionUid: string) => {
    onChange(
      groups.map((group) =>
        group.uid === groupUid
          ? { ...group, options: group.options.filter((option) => option.uid !== optionUid) }
          : group,
      ),
    )
  }

  const moveGroup = (index: number, offset: number) => {
    const target = index + offset
    if (target < 0 || target >= groups.length) {
      return
    }
    const next = [...groups]
    const current = next[index]
    const swap = next[target]
    if (!current || !swap) {
      return
    }
    next[index] = swap
    next[target] = current
    onChange(next)
  }

  const changeSelectionType = (group: ModifierGroupDraft, selectionType: ModifierSelectionType) => {
    if (selectionType === 'single') {
      updateGroup(group.uid, {
        selectionType,
        maxSelect: 1,
        minSelect: group.isRequired ? 1 : Math.min(group.minSelect ?? 0, 1),
      })
      return
    }
    updateGroup(group.uid, { selectionType, maxSelect: null })
  }

  const changeRequired = (group: ModifierGroupDraft, checked: boolean) => {
    updateGroup(group.uid, {
      isRequired: checked,
      minSelect: checked ? Math.max(group.minSelect ?? 0, 1) : group.minSelect,
    })
  }

  return (
    <Flex vertical gap={12}>
      {groups.length === 0 ? (
        <Typography.Text type="secondary">
          No modifier groups yet. Add one for choices that do not affect stock, such as size or
          add-ons.
        </Typography.Text>
      ) : null}

      {groups.map((group, index) => (
        <Card
          key={group.uid}
          size="small"
          title={`Modifier group ${index + 1}`}
          extra={
            <Flex gap={2}>
              <Button
                type="text"
                size="small"
                icon={<ArrowUpOutlined />}
                aria-label="Move modifier group up"
                disabled={index === 0}
                onClick={() => moveGroup(index, -1)}
              />
              <Button
                type="text"
                size="small"
                icon={<ArrowDownOutlined />}
                aria-label="Move modifier group down"
                disabled={index === groups.length - 1}
                onClick={() => moveGroup(index, 1)}
              />
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                aria-label="Remove modifier group"
                onClick={() => onChange(groups.filter((entry) => entry.uid !== group.uid))}
              />
            </Flex>
          }
        >
          <Flex vertical gap={12}>
            <Flex gap={12} wrap="wrap" align="flex-end">
              <div style={{ flex: '1 1 220px', minWidth: 200 }}>
                <Field label="Group name">
                  <Input
                    value={group.name}
                    maxLength={100}
                    placeholder="e.g. Size, Extra toppings"
                    onChange={(event) => updateGroup(group.uid, { name: event.target.value })}
                  />
                </Field>
              </div>
              <div style={{ width: 170 }}>
                <Field label="Selection">
                  <Select
                    value={group.selectionType}
                    options={SELECTION_TYPE_OPTIONS}
                    style={{ width: '100%' }}
                    onChange={(value: ModifierSelectionType) =>
                      changeSelectionType(group, value)
                    }
                  />
                </Field>
              </div>
              <div style={{ width: 120 }}>
                <Field label="Min select">
                  <InputNumber
                    value={group.minSelect ?? 0}
                    min={0}
                    max={group.selectionType === 'single' ? 1 : undefined}
                    precision={0}
                    style={{ width: '100%' }}
                    onChange={(value) =>
                      updateGroup(group.uid, { minSelect: readNumber(value) ?? 0 })
                    }
                  />
                </Field>
              </div>
              <div style={{ width: 130 }}>
                <Field label="Max select">
                  <InputNumber
                    value={group.selectionType === 'single' ? 1 : group.maxSelect}
                    min={Math.max(group.minSelect ?? 0, 1)}
                    precision={0}
                    disabled={group.selectionType === 'single'}
                    placeholder={group.selectionType === 'multiple' ? 'Unlimited' : undefined}
                    style={{ width: '100%' }}
                    onChange={(value) =>
                      updateGroup(group.uid, { maxSelect: readNumber(value) })
                    }
                  />
                </Field>
              </div>
              <Flex gap={8} align="center" style={{ paddingBottom: 4 }}>
                <Switch
                  size="small"
                  checked={group.isRequired}
                  onChange={(checked) => changeRequired(group, checked)}
                />
                <Typography.Text>Required</Typography.Text>
              </Flex>
            </Flex>

            <Flex vertical gap={8}>
              {group.options.map((option) => (
                <Flex
                  key={option.uid}
                  gap={12}
                  wrap="wrap"
                  align="flex-end"
                  style={{
                    padding: 8,
                    border: `1px solid ${token.colorBorderSecondary}`,
                    borderRadius: token.borderRadius,
                    backgroundColor: token.colorFillQuaternary,
                  }}
                >
                  <div style={{ flex: '1 1 180px', minWidth: 160 }}>
                    <Field label="Option name">
                      <Input
                        value={option.name}
                        maxLength={100}
                        placeholder="e.g. Large"
                        onChange={(event) =>
                          updateOption(group.uid, option.uid, { name: event.target.value })
                        }
                      />
                    </Field>
                  </div>
                  <div style={{ width: 150 }}>
                    <Field label="Price change">
                      <InputNumber
                        value={option.priceDelta ?? 0}
                        step={0.01}
                        precision={2}
                        placeholder="0.00"
                        style={{ width: '100%' }}
                        onChange={(value) =>
                          updateOption(group.uid, option.uid, {
                            priceDelta: readNumber(value) ?? 0,
                          })
                        }
                      />
                    </Field>
                  </div>
                  <Flex gap={6} align="center" style={{ paddingBottom: 4 }}>
                    <Switch
                      size="small"
                      checked={option.isDefault}
                      onChange={(checked) =>
                        updateOption(group.uid, option.uid, { isDefault: checked })
                      }
                    />
                    <Typography.Text>Default</Typography.Text>
                  </Flex>
                  <Flex gap={6} align="center" style={{ paddingBottom: 4 }}>
                    <Switch
                      size="small"
                      checked={option.isActive}
                      onChange={(checked) =>
                        updateOption(group.uid, option.uid, { isActive: checked })
                      }
                    />
                    <Typography.Text>Active</Typography.Text>
                  </Flex>
                  <Button
                    type="text"
                    danger
                    icon={<DeleteOutlined />}
                    aria-label="Remove modifier option"
                    disabled={group.options.length === 1}
                    onClick={() => removeOption(group.uid, option.uid)}
                  />
                </Flex>
              ))}
              <Button
                type="dashed"
                size="small"
                icon={<PlusOutlined />}
                onClick={() =>
                  updateGroup(group.uid, {
                    options: [...group.options, createModifierOptionDraft()],
                  })
                }
              >
                Add option
              </Button>
            </Flex>
          </Flex>
        </Card>
      ))}

      <Button
        type="dashed"
        icon={<PlusOutlined />}
        onClick={() => onChange([...groups, createModifierGroupDraft()])}
        block
      >
        Add modifier group
      </Button>
    </Flex>
  )
}
