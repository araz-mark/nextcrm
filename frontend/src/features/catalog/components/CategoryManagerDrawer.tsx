import { DeleteOutlined, EditOutlined, FolderOutlined, PlusOutlined } from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  Col,
  Drawer,
  Flex,
  Form,
  Input,
  InputNumber,
  Modal,
  Row,
  Select,
  Space,
  Spin,
  Switch,
  theme,
  Typography,
} from 'antd'
import { useState } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { EmptyState } from '@/components/ui/EmptyState'
import { StatusTag } from '@/components/ui/StatusTag'
import { buildCategoryRows, categorySelectOptions } from '@/features/catalog/helpers'
import {
  useCatalogCategories,
  useCreateCatalogCategory,
  useDeleteCatalogCategory,
  useUpdateCatalogCategory,
} from '@/features/catalog/hooks'
import type { CatalogCategory, CategoryInput } from '@/features/catalog/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useAuthStore } from '@/store/authStore'

interface CategoryManagerDrawerProps {
  open: boolean
  onClose: () => void
}

interface CategoryEditorState {
  editing: CatalogCategory | null
  parentId: string | null
}

/**
 * Category tree manager for the catalog. Every member can browse the tree;
 * creating, editing and deleting categories is admin-only.
 */
export function CategoryManagerDrawer({ open, onClose }: CategoryManagerDrawerProps) {
  const { message } = AntApp.useApp()
  const { token } = theme.useToken()
  const currentUser = useAuthStore((state) => state.user)
  const canManage = currentUser?.role === 'admin'

  const [editor, setEditor] = useState<CategoryEditorState | null>(null)

  const categoriesQuery = useCatalogCategories()
  const createMutation = useCreateCatalogCategory()
  const updateMutation = useUpdateCatalogCategory()
  const deleteMutation = useDeleteCatalogCategory()

  const categories = categoriesQuery.data ?? []
  const rows = buildCategoryRows(categories)
  const submitting = createMutation.isPending || updateMutation.isPending

  const handleClose = () => {
    setEditor(null)
    onClose()
  }

  const handleSave = async (input: CategoryInput, id: string | null) => {
    try {
      if (id) {
        await updateMutation.mutateAsync({ id, input })
        message.success('Category updated')
      } else {
        await createMutation.mutateAsync(input)
        message.success('Category added')
      }
      setEditor(null)
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const handleDelete = async (category: CatalogCategory) => {
    try {
      await deleteMutation.mutateAsync(category.id)
      message.success('Category deleted')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const openCreate = (parentId: string | null) => {
    setEditor({ editing: null, parentId })
  }

  return (
    <Drawer open={open} title="Categories" width={620} destroyOnHidden onClose={handleClose}>
      <Flex vertical gap={16}>
        <Alert
          type="info"
          showIcon
          message="Organise products and services into categories"
          description="Categories form a tree up to three levels deep. Assign an item to a category from the item editor."
        />

        {categoriesQuery.isError ? (
          <Alert type="error" showIcon message={getErrorMessage(categoriesQuery.error)} />
        ) : null}

        <Flex justify="space-between" align="center" gap={12} wrap="wrap">
          <Typography.Text type="secondary">
            {categories.length} {categories.length === 1 ? 'category' : 'categories'}
          </Typography.Text>
          {canManage ? (
            <Button type="primary" icon={<PlusOutlined />} onClick={() => openCreate(null)}>
              New category
            </Button>
          ) : null}
        </Flex>

        {categoriesQuery.isLoading ? (
          <Flex justify="center" style={{ padding: 24 }}>
            <Spin />
          </Flex>
        ) : rows.length === 0 ? (
          <EmptyState
            title="No categories yet"
            description="Create categories to group products and services."
            action={
              canManage ? (
                <Button type="primary" icon={<PlusOutlined />} onClick={() => openCreate(null)}>
                  New category
                </Button>
              ) : undefined
            }
          />
        ) : (
          <Flex vertical>
            {rows.map(({ category, depth, pathLabel }) => (
              <Flex
                key={category.id}
                justify="space-between"
                align="center"
                gap={12}
                wrap="wrap"
                style={{
                  padding: '8px 8px',
                  paddingLeft: 8 + depth * 24,
                  borderBottom: `1px solid ${token.colorBorderSecondary}`,
                }}
              >
                <Flex align="center" gap={8} style={{ minWidth: 0, flex: 1 }}>
                  {category.imageUrl ? (
                    <img
                      src={category.imageUrl}
                      alt={category.name}
                      style={{
                        width: 28,
                        height: 28,
                        borderRadius: token.borderRadius,
                        objectFit: 'cover',
                        border: `1px solid ${token.colorBorderSecondary}`,
                        flexShrink: 0,
                      }}
                    />
                  ) : (
                    <FolderOutlined style={{ color: token.colorTextTertiary }} />
                  )}
                  <Flex vertical gap={0} style={{ minWidth: 0 }}>
                    <Flex gap={6} align="center" wrap="wrap">
                      <Typography.Text strong>{category.name}</Typography.Text>
                      {category.isActive ? null : <StatusTag status="inactive" />}
                    </Flex>
                    <Typography.Text
                      type="secondary"
                      style={{ fontSize: 12 }}
                      ellipsis={{ tooltip: category.description ?? pathLabel }}
                    >
                      {category.description ?? pathLabel}
                    </Typography.Text>
                  </Flex>
                </Flex>

                {canManage ? (
                  <Space size={0}>
                    <Button
                      type="text"
                      size="small"
                      icon={<PlusOutlined />}
                      onClick={() => openCreate(category.id)}
                    >
                      Child
                    </Button>
                    <Button
                      type="text"
                      size="small"
                      icon={<EditOutlined />}
                      onClick={() => setEditor({ editing: category, parentId: category.parentId })}
                    >
                      Edit
                    </Button>
                    <ConfirmDelete
                      title={`Delete "${category.name}"?`}
                      description="Categories that still have child categories cannot be deleted."
                      onConfirm={() => handleDelete(category)}
                    >
                      <Button
                        type="text"
                        size="small"
                        danger
                        icon={<DeleteOutlined />}
                        aria-label={`Delete ${category.name}`}
                      />
                    </ConfirmDelete>
                  </Space>
                ) : null}
              </Flex>
            ))}
          </Flex>
        )}
      </Flex>

      {editor ? (
        <CategoryFormModal
          editing={editor.editing}
          defaultParentId={editor.parentId}
          categories={categories}
          submitting={submitting}
          onClose={() => setEditor(null)}
          onSubmit={handleSave}
        />
      ) : null}
    </Drawer>
  )
}

interface CategoryFormModalProps {
  editing: CatalogCategory | null
  defaultParentId: string | null
  categories: CatalogCategory[]
  submitting: boolean
  onClose: () => void
  onSubmit: (input: CategoryInput, id: string | null) => Promise<void> | void
}

interface CategoryFormValues {
  name: string
  parentId: string
  description: string
  imageUrl: string
  position: number | null
  isActive: boolean
}

function CategoryFormModal({
  editing,
  defaultParentId,
  categories,
  submitting,
  onClose,
  onSubmit,
}: CategoryFormModalProps) {
  const { message } = AntApp.useApp()
  const [form] = Form.useForm<CategoryFormValues>()

  const initialValues: CategoryFormValues = {
    name: editing?.name ?? '',
    parentId: editing ? (editing.parentId ?? '') : (defaultParentId ?? ''),
    description: editing?.description ?? '',
    imageUrl: editing?.imageUrl ?? '',
    position: editing?.position ?? 0,
    isActive: editing ? editing.isActive : true,
  }

  const handleFinish = async (values: CategoryFormValues) => {
    const name = values.name.trim()
    if (!name) {
      message.error('Category name is required')
      return
    }
    const imageUrl = values.imageUrl.trim()
    if (
      imageUrl &&
      !(imageUrl.startsWith('http://') || imageUrl.startsWith('https://') || imageUrl.startsWith('/'))
    ) {
      message.error('Image URL must start with http(s):// or /')
      return
    }
    await onSubmit(
      {
        name,
        parentId: values.parentId ? values.parentId : null,
        description: values.description.trim() || null,
        imageUrl: imageUrl || null,
        position: values.position ?? 0,
        isActive: values.isActive !== false,
      },
      editing?.id ?? null,
    )
  }

  return (
    <Modal
      open
      title={editing ? 'Edit category' : 'New category'}
      okText={editing ? 'Save changes' : 'Create category'}
      confirmLoading={submitting}
      onOk={() => form.submit()}
      onCancel={() => {
        if (!submitting) {
          onClose()
        }
      }}
      cancelButtonProps={{ disabled: submitting }}
      maskClosable={false}
    >
      <Form<CategoryFormValues>
        form={form}
        layout="vertical"
        initialValues={initialValues}
        requiredMark="optional"
        onFinish={(values) => {
          void handleFinish(values)
        }}
      >
        <Form.Item
          name="name"
          label="Name"
          rules={[
            { required: true, whitespace: true, message: 'Name is required' },
            { max: 120, message: 'Name must be 120 characters or fewer' },
          ]}
        >
          <Input maxLength={120} placeholder="e.g. Air conditioners" />
        </Form.Item>
        <Form.Item
          name="parentId"
          label="Parent category"
          extra="Leave as top level to create a root category."
        >
          <Select
            showSearch
            optionFilterProp="label"
            options={categorySelectOptions(categories, {
              includeTopLevel: true,
              excludeId: editing?.id,
            })}
          />
        </Form.Item>
        <Form.Item name="description" label="Description">
          <Input.TextArea rows={2} placeholder="Optional" />
        </Form.Item>
        <Form.Item name="imageUrl" label="Image URL" extra="Optional — http(s):// or /path">
          <Input placeholder="https://… or /media/…" />
        </Form.Item>
        <Row gutter={16}>
          <Col span={12}>
            <Form.Item name="position" label="Sort order">
              <InputNumber precision={0} style={{ width: '100%' }} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="isActive" label="Active" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Col>
        </Row>
      </Form>
    </Modal>
  )
}
