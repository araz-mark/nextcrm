"""Scope the catalog primary-image unique index to item-level rows.

``0006_catalog`` created ``uq_catalog_item_images_one_primary`` on
``(item_id) WHERE is_primary``. That also matched variant-scoped images, so an
item could never have one primary image per variant (see
``docs/catalog-products-services.md`` §2.8 / §4.1). Variant-level primaries are
already guarded by ``uq_catalog_item_images_one_primary_per_variant``; this
revision narrows the item-level index with ``AND variant_id IS NULL``.

Revision ID: 0007_catalog_image_primary_scope
Revises: 0006_catalog
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_catalog_image_primary_scope"
down_revision = "0006_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index(
        "uq_catalog_item_images_one_primary", table_name="catalog_item_images"
    )
    op.create_index(
        "uq_catalog_item_images_one_primary",
        "catalog_item_images",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("is_primary AND variant_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_catalog_item_images_one_primary", table_name="catalog_item_images"
    )
    op.create_index(
        "uq_catalog_item_images_one_primary",
        "catalog_item_images",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )
