import {
  ArrowDownOutlined,
  ArrowUpOutlined,
  DeleteOutlined,
  LinkOutlined,
  UploadOutlined,
} from '@ant-design/icons'
import { App as AntApp, Button, Flex, Input, Select, Switch, theme, Typography, Upload } from 'antd'
import { useState } from 'react'
import { Field } from '@/features/catalog/components/Field'
import { ALLOWED_IMAGE_EXTENSIONS, MAX_IMAGE_SIZE_BYTES } from '@/features/catalog/constants'
import { createImageDraft } from '@/features/catalog/draftMappers'
import { useUploadCatalogImage } from '@/features/catalog/hooks'
import type { ImageDraft } from '@/features/catalog/types'
import { getErrorMessage } from '@/lib/api/errors'

interface ImagesEditorProps {
  images: ImageDraft[]
  onChange: (images: ImageDraft[]) => void
  /** Variants that already have a server id (new variants are saved with the item). */
  savedVariants: { id: string; title: string }[]
  itemId: string | null
}

/**
 * Image list editor: uploads go straight to `POST /catalog/images` and the
 * returned metadata is kept on the draft row; the item save then persists the
 * full `images[]` list (primary + order included).
 */
export function ImagesEditor({ images, onChange, savedVariants, itemId }: ImagesEditorProps) {
  const { message } = AntApp.useApp()
  const { token } = theme.useToken()
  const uploadMutation = useUploadCatalogImage()
  const [uploading, setUploading] = useState(false)
  const [urlInput, setUrlInput] = useState('')

  const updateImage = (uid: string, patch: Partial<ImageDraft>) => {
    onChange(images.map((image) => (image.uid === uid ? { ...image, ...patch } : image)))
  }

  const hasPrimaryInScope = (variantId: string | null, excludeUid?: string) =>
    images.some(
      (image) =>
        image.uid !== excludeUid &&
        image.variantId === variantId &&
        image.isPrimary,
    )

  const handleUpload = async (file: File) => {
    const extension = file.name.includes('.')
      ? (file.name.split('.').pop() ?? '').toLowerCase()
      : ''
    if (!ALLOWED_IMAGE_EXTENSIONS.includes(extension)) {
      message.error('Unsupported image type. Use JPG, PNG, GIF or WebP.')
      return
    }
    if (file.size > MAX_IMAGE_SIZE_BYTES) {
      message.error('Images must be 10 MB or smaller.')
      return
    }

    setUploading(true)
    try {
      const uploaded = await uploadMutation.mutateAsync({ file, itemId })
      onChange([
        ...images,
        createImageDraft({
          url: uploaded.url,
          storagePath: uploaded.storagePath,
          mimeType: uploaded.mimeType,
          width: uploaded.width,
          height: uploaded.height,
          sizeBytes: uploaded.sizeBytes,
          checksumSha256: uploaded.checksumSha256,
          isPrimary: !hasPrimaryInScope(null),
        }),
      ])
      message.success('Image uploaded — save the item to keep it')
    } catch (error) {
      message.error(getErrorMessage(error))
    } finally {
      setUploading(false)
    }
  }

  const handleAddUrl = () => {
    const url = urlInput.trim()
    if (!url) {
      return
    }
    if (!(url.startsWith('http://') || url.startsWith('https://') || url.startsWith('/'))) {
      message.error('Image URL must start with http(s):// or /')
      return
    }
    onChange([
      ...images,
      createImageDraft({ url, isPrimary: !hasPrimaryInScope(null) }),
    ])
    setUrlInput('')
  }

  const changeVariant = (image: ImageDraft, variantId: string | null) => {
    const nextHasPrimary = hasPrimaryInScope(variantId, image.uid)
    updateImage(image.uid, {
      variantId,
      isPrimary: nextHasPrimary ? false : image.isPrimary,
    })
  }

  const setPrimary = (uid: string, checked: boolean) => {
    const target = images.find((image) => image.uid === uid)
    if (!target) {
      return
    }
    onChange(
      images.map((image) => {
        if (image.uid === uid) {
          return { ...image, isPrimary: checked }
        }
        if (checked && image.variantId === target.variantId && image.isPrimary) {
          return { ...image, isPrimary: false }
        }
        return image
      }),
    )
  }

  const moveImage = (index: number, offset: number) => {
    const target = index + offset
    if (target < 0 || target >= images.length) {
      return
    }
    const next = [...images]
    const current = next[index]
    const swap = next[target]
    if (!current || !swap) {
      return
    }
    next[index] = swap
    next[target] = current
    onChange(next)
  }

  return (
    <Flex vertical gap={12}>
      <Flex gap={8} wrap="wrap" align="center">
        <Upload
          accept=".jpg,.jpeg,.png,.gif,.webp"
          showUploadList={false}
          disabled={uploading}
          beforeUpload={(file) => {
            void handleUpload(file)
            return false
          }}
        >
          <Button icon={<UploadOutlined />} loading={uploading}>
            Upload image
          </Button>
        </Upload>
        <Input
          value={urlInput}
          placeholder="…or paste an image URL"
          style={{ flex: '1 1 240px', minWidth: 200 }}
          onChange={(event) => setUrlInput(event.target.value)}
          onPressEnter={handleAddUrl}
        />
        <Button icon={<LinkOutlined />} disabled={!urlInput.trim()} onClick={handleAddUrl}>
          Add URL
        </Button>
      </Flex>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        JPG, PNG, GIF or WebP up to 10 MB. Uploads happen immediately; the item saves this list.
        One primary image is allowed per item and per variant.
      </Typography.Text>

      {images.length === 0 ? (
        <Typography.Text type="secondary">No images yet.</Typography.Text>
      ) : (
        images.map((image, index) => (
          <Flex
            key={image.uid}
            gap={12}
            wrap="wrap"
            align="flex-end"
            style={{
              padding: 10,
              border: `1px solid ${token.colorBorderSecondary}`,
              borderRadius: token.borderRadiusLG,
              backgroundColor: token.colorFillQuaternary,
            }}
          >
            <img
              src={image.url}
              alt={image.altText || 'Catalog image'}
              style={{
                width: 64,
                height: 64,
                objectFit: 'cover',
                borderRadius: token.borderRadius,
                border: `1px solid ${token.colorBorderSecondary}`,
                backgroundColor: token.colorBgContainer,
                flexShrink: 0,
              }}
            />
            <div style={{ flex: '1 1 220px', minWidth: 200 }}>
              <Field label="Alt text">
                <Input
                  value={image.altText}
                  maxLength={255}
                  placeholder="Describe the image"
                  onChange={(event) => updateImage(image.uid, { altText: event.target.value })}
                />
              </Field>
            </div>
            <div style={{ flex: '1 1 200px', minWidth: 180 }}>
              <Field
                label="Applies to"
                extra={
                  savedVariants.length === 0
                    ? 'Variant images become available once the item has saved variants.'
                    : undefined
                }
              >
                <Select
                  value={image.variantId ?? ''}
                  options={[
                    { value: '', label: 'Item level (all variants)' },
                    ...savedVariants.map((variant) => ({
                      value: variant.id,
                      label: variant.title,
                    })),
                  ]}
                  onChange={(value: string) => changeVariant(image, value === '' ? null : value)}
                />
              </Field>
            </div>
            <Flex gap={6} align="center" style={{ paddingBottom: 4 }}>
              <Switch
                size="small"
                checked={image.isPrimary}
                onChange={(checked) => setPrimary(image.uid, checked)}
              />
              <Typography.Text>Primary</Typography.Text>
            </Flex>
            <Flex gap={0} align="center" style={{ paddingBottom: 2 }}>
              <Button
                type="text"
                size="small"
                icon={<ArrowUpOutlined />}
                aria-label="Move image up"
                disabled={index === 0}
                onClick={() => moveImage(index, -1)}
              />
              <Button
                type="text"
                size="small"
                icon={<ArrowDownOutlined />}
                aria-label="Move image down"
                disabled={index === images.length - 1}
                onClick={() => moveImage(index, 1)}
              />
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                aria-label="Remove image"
                onClick={() => onChange(images.filter((entry) => entry.uid !== image.uid))}
              />
            </Flex>
          </Flex>
        ))
      )}
    </Flex>
  )
}
