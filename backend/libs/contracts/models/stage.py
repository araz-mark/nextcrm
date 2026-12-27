"""Lead pipeline stage model for the multi-tenant CRM.

Every tenant owns an ordered list of lead stages. ``new`` and ``won`` are
seeded as built-in stages for each tenant: they can be reordered but never
renamed or deleted. Every other stage is fully editable and deletable.
"""

from enum import Enum as PyEnum
from typing import Any, Dict, Mapping

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from backend.libs.contracts.models.base import BaseModel

# Columns every API response may expose.
STAGE_PUBLIC_COLUMNS = (
    "id, tenant_id, name, slug, position, is_builtin, created_at, updated_at"
)

# Slugs of the two stages every tenant receives automatically, in order.
BUILTIN_STAGE_SLUGS = ("new", "won")


class BuiltInStage(PyEnum):
    """System stages seeded for every tenant; names and slugs are fixed."""

    NEW = "new"
    WON = "won"


def serialize_stage(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``lead_stages`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "name": row["name"],
        "slug": row["slug"],
        "position": int(row["position"]),
        "is_builtin": bool(row["is_builtin"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class LeadStage(BaseModel):
    """One ordered stage in a tenant's lead pipeline."""

    __tablename__ = "lead_stages"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_stages_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    name = Column(String(100), nullable=False)
    # Stable identifier for leads and integrations; generated once on create.
    slug = Column(String(100), nullable=False)
    # Contiguous 1-based order within the tenant, maintained by the service.
    position = Column(Integer, nullable=False)
    is_builtin = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_lead_stages_tenant_slug"),
        UniqueConstraint("tenant_id", "name", name="uq_lead_stages_tenant_name"),
        CheckConstraint("position >= 1", name="ck_lead_stages_position_positive"),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_lead_stages_name_not_blank"
        ),
        # Serves the ordered per-tenant list (``ORDER BY position``).
        Index("ix_lead_stages_tenant_position", "tenant_id", "position"),
        {"extend_existing": True},
    )
