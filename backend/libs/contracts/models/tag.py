"""Lead tag model for the multi-tenant CRM.

Every tenant owns its own list of tags (VIP, hot lead, ...) used to label
leads. Tags are free-form: tenants add, rename and remove their own. Nothing is
seeded automatically.
"""

from typing import Any, Dict, Mapping

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from backend.libs.contracts.models.base import BaseModel

# Columns every API response may expose.
TAG_PUBLIC_COLUMNS = "id, tenant_id, name, slug, created_at, updated_at"


def serialize_tag(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``lead_tags`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "name": row["name"],
        "slug": row["slug"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class LeadTag(BaseModel):
    """One lead tag in a tenant's vocabulary."""

    __tablename__ = "lead_tags"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_tags_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    name = Column(String(100), nullable=False)
    # Stable identifier for leads and integrations; generated once on create.
    slug = Column(String(100), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_lead_tags_tenant_slug"),
        UniqueConstraint("tenant_id", "name", name="uq_lead_tags_tenant_name"),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_lead_tags_name_not_blank"
        ),
        # Serves the alphabetical per-tenant list.
        Index("ix_lead_tags_tenant_name", "tenant_id", "name"),
        {"extend_existing": True},
    )
