"""Lead domain models for the multi-tenant CRM.

Mirrors ``0008_leads`` (leads, assignments, tags, catalog links, notes,
documents, journey events and attribution snapshots) plus
``0009_lead_assignment_owner`` (leader owner flag). Raw-SQL services read
through the column constants and serializers defined here so every API
response stays in lockstep with the ORM metadata Alembic autogenerates from.
"""

from enum import Enum as PyEnum
from typing import Any, Dict, List, Mapping, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.libs.contracts.models.base import BaseModel

# Columns selected for every lead read (join aliases are added by the service).
LEAD_PUBLIC_COLUMNS = (
    "l.id, l.tenant_id, l.name, l.email, l.phone, l.city, l.address, "
    "l.source_id, src.name AS source_name, src.slug AS source_slug, "
    "l.stage_id, st.name AS stage_name, st.slug AS stage_slug, "
    "l.priority, l.followup_at, l.initial_notes, l.active_status, "
    "l.won_at, l.closed_at, l.created_by, l.created_at, l.updated_at"
)

LEAD_FROM_SQL = (
    "FROM leads l "
    "LEFT JOIN lead_stages st ON st.id = l.stage_id AND st.tenant_id = l.tenant_id "
    "LEFT JOIN lead_sources src ON src.id = l.source_id AND src.tenant_id = l.tenant_id"
)

# Scalar attribution columns (everything except id, lead_id and captured_at).
ATTRIBUTION_VALUE_COLUMNS = (
    "landing_page_url",
    "referrer_url",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "gclid",
    "gbraid",
    "wbraid",
    "fbclid",
    "msclkid",
    "ttclid",
    "li_fat_id",
    "campaign_id",
    "adset_id",
    "ad_id",
    "extra_params",
)


class LeadPriority(PyEnum):
    """How urgently a lead should be worked."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class LeadStatus(PyEnum):
    """Whether the lead is still open or closed."""

    OPEN = "open"
    CLOSED = "closed"


class LeadDocumentType(PyEnum):
    """Kinds of files stored in ``lead_documents``."""

    DOCUMENT = "document"
    INVOICE = "invoice"
    QUOTATION = "quotation"
    CONTRACT = "contract"
    RECEIPT = "receipt"
    OTHER = "other"


class LeadEventSource(PyEnum):
    """Where a journey event originated."""

    CRM = "crm"
    WHATSAPP = "whatsapp"
    API = "api"
    SYSTEM = "system"
    IMPORT = "import"


def _enum_value(value: Any) -> Any:
    """Return a plain string for enum-typed columns."""
    if isinstance(value, PyEnum):
        return value.value
    return value


def _maybe_str(value: Any) -> Optional[str]:
    return str(value) if value is not None else None


def serialize_assignee(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a joined ``users`` row to the embedded assignee shape."""
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
    }


def serialize_catalog_item(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``lead_catalog_items`` row (joined item/variant) to a ref."""
    item_name = row["item_name"]
    variant_title = row["variant_title"]
    label = f"{item_name} — {variant_title}" if variant_title else item_name
    return {
        "item_id": str(row["item_id"]),
        "item_name": item_name,
        "item_type": _enum_value(row["item_type"]),
        "variant_id": _maybe_str(row["variant_id"]),
        "variant_title": variant_title,
        "label": label,
    }


def serialize_attribution(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``lead_attributions`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "lead_id": str(row["lead_id"]),
        "landing_page_url": row["landing_page_url"],
        "referrer_url": row["referrer_url"],
        "utm_source": row["utm_source"],
        "utm_medium": row["utm_medium"],
        "utm_campaign": row["utm_campaign"],
        "utm_term": row["utm_term"],
        "utm_content": row["utm_content"],
        "utm_id": row["utm_id"],
        "gclid": row["gclid"],
        "gbraid": row["gbraid"],
        "wbraid": row["wbraid"],
        "fbclid": row["fbclid"],
        "msclkid": row["msclkid"],
        "ttclid": row["ttclid"],
        "li_fat_id": row["li_fat_id"],
        "campaign_id": row["campaign_id"],
        "adset_id": row["adset_id"],
        "ad_id": row["ad_id"],
        "extra_params": dict(row["extra_params"] or {}),
        "captured_at": row["captured_at"],
    }


def serialize_event(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``lead_events`` row (joined actor) to the public API shape."""
    return {
        "id": str(row["id"]),
        "lead_id": str(row["lead_id"]),
        "event_type": row["event_type"],
        "event_source": _enum_value(row["event_source"]),
        "actor_id": _maybe_str(row["actor_id"]),
        "actor_name": row.get("actor_name"),
        "description": row["description"],
        "payload": dict(row["payload"] or {}),
        "external_id": row["external_id"],
        "duration_seconds": row["duration_seconds"],
        "occurred_at": row["occurred_at"],
        "created_at": row["created_at"],
    }


def serialize_lead(
    row: Mapping[str, Any],
    *,
    tags: Optional[List[Dict[str, Any]]] = None,
    owner: Optional[Dict[str, Any]] = None,
    followers: Optional[List[Dict[str, Any]]] = None,
    catalog_items: Optional[List[Dict[str, Any]]] = None,
    attribution: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Map a joined ``leads`` row plus its joins to the public API shape."""
    stage_id = row["stage_id"]
    stage = None
    if stage_id is not None:
        stage = {
            "id": str(stage_id),
            "name": row["stage_name"],
            "slug": row["stage_slug"],
        }

    source_id = row["source_id"]
    source = None
    if source_id is not None:
        source = {
            "id": str(source_id),
            "name": row["source_name"],
            "slug": row["source_slug"],
        }

    followers_list = list(followers) if followers else []

    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "city": row["city"],
        "address": row["address"],
        "source_id": _maybe_str(source_id),
        "source": source,
        "stage_id": _maybe_str(stage_id),
        "stage": stage,
        "priority": _enum_value(row["priority"]),
        "followup_at": row["followup_at"],
        "initial_notes": row["initial_notes"],
        "active_status": _enum_value(row["active_status"]),
        "won_at": row["won_at"],
        "closed_at": row["closed_at"],
        "created_by": _maybe_str(row["created_by"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "tags": list(tags) if tags else [],
        "owner_id": owner["id"] if owner else None,
        "owner": owner,
        "follower_ids": [entry["id"] for entry in followers_list],
        "followers": followers_list,
        "catalog_items": list(catalog_items) if catalog_items else [],
        "attribution": attribution,
    }


class Lead(BaseModel):
    """One lead in a tenant's pipeline."""

    __tablename__ = "leads"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_leads_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    name = Column(String(200), nullable=False)
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    city = Column(String(120), nullable=True)
    address = Column(Text, nullable=True)
    source_id = Column(
        UUID(as_uuid=True),
        ForeignKey("lead_sources.id", name="fk_leads_source_id", ondelete="SET NULL"),
        nullable=True,
    )
    stage_id = Column(
        UUID(as_uuid=True),
        ForeignKey("lead_stages.id", name="fk_leads_stage_id", ondelete="SET NULL"),
        nullable=True,
    )
    priority = Column(
        Enum(
            LeadPriority,
            values_callable=lambda obj: [e.value for e in obj],
            name="leadpriority",
            native_enum=True,
        ),
        nullable=False,
        default=LeadPriority.MEDIUM,
        server_default=text("'medium'::leadpriority"),
    )
    followup_at = Column(DateTime(timezone=True), nullable=True)
    initial_notes = Column(Text, nullable=True)
    active_status = Column(
        Enum(
            LeadStatus,
            values_callable=lambda obj: [e.value for e in obj],
            name="leadstatus",
            native_enum=True,
        ),
        nullable=False,
        default=LeadStatus.OPEN,
        server_default=text("'open'::leadstatus"),
    )
    won_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_leads_created_by", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="ck_leads_name_not_blank"),
        CheckConstraint(
            "(active_status = 'closed'::leadstatus) = (closed_at IS NOT NULL)",
            name="ck_leads_closed_at_matches_status",
        ),
        Index("ix_leads_tenant_created_at_id", "tenant_id", "created_at", "id"),
        Index(
            "ix_leads_tenant_active_status_created_at",
            "tenant_id",
            "active_status",
            "created_at",
            "id",
        ),
        Index(
            "ix_leads_tenant_stage_created_at",
            "tenant_id",
            "stage_id",
            "created_at",
        ),
        Index(
            "ix_leads_tenant_source_created_at",
            "tenant_id",
            "source_id",
            "created_at",
        ),
        Index(
            "ix_leads_tenant_priority_created_at",
            "tenant_id",
            "priority",
            "created_at",
        ),
        Index(
            "ix_leads_tenant_won_at",
            "tenant_id",
            "won_at",
            postgresql_where=text("won_at IS NOT NULL"),
        ),
        Index(
            "ix_leads_tenant_closed_at",
            "tenant_id",
            "closed_at",
            postgresql_where=text("closed_at IS NOT NULL"),
        ),
        Index(
            "ix_leads_tenant_followup_at",
            "tenant_id",
            "followup_at",
            postgresql_where=text("followup_at IS NOT NULL"),
        ),
        # The trigram GIN indexes (name/email/phone) are created dynamically in
        # 0008_leads because pg_trgm's schema varies (Supabase installs into
        # ``extensions``) and are intentionally not declared here.
        {"extend_existing": True},
    )


class LeadAssignment(BaseModel):
    """Join row linking a lead to an assigned tenant user (owner or follower)."""

    __tablename__ = "lead_assignments"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_assignments_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_lead_assignments_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_lead_assignments_user_id", ondelete="CASCADE"),
        nullable=False,
    )
    is_owner = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    assigned_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    __table_args__ = (
        UniqueConstraint("lead_id", "user_id", name="uq_lead_assignments_lead_user"),
        Index(
            "uq_lead_assignments_one_owner",
            "lead_id",
            unique=True,
            postgresql_where=text("is_owner"),
        ),
        Index("ix_lead_assignments_tenant_lead", "tenant_id", "lead_id", "user_id"),
        Index(
            "ix_lead_assignments_tenant_user_assigned_at",
            "tenant_id",
            "user_id",
            "assigned_at",
        ),
        {"extend_existing": True},
    )


class LeadTagAssignment(BaseModel):
    """Join row linking one lead to one of its tenant's tags."""

    __tablename__ = "lead_tag_assignments"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_tag_assignments_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_lead_tag_assignments_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    tag_id = Column(
        UUID(as_uuid=True),
        ForeignKey("lead_tags.id", name="fk_lead_tag_assignments_tag_id", ondelete="CASCADE"),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("lead_id", "tag_id", name="uq_lead_tag_assignments_lead_tag"),
        Index("ix_lead_tag_assignments_tenant_lead", "tenant_id", "lead_id"),
        Index("ix_lead_tag_assignments_tenant_tag", "tenant_id", "tag_id"),
        {"extend_existing": True},
    )


class LeadCatalogItem(BaseModel):
    """Join row linking a lead to a tenant product/service (optionally a variant)."""

    __tablename__ = "lead_catalog_items"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_catalog_items_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_lead_catalog_items_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("catalog_items.id", name="fk_lead_catalog_items_item_id", ondelete="CASCADE"),
        nullable=False,
    )
    variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_variants.id", name="fk_lead_catalog_items_variant_id", ondelete="CASCADE"
        ),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "uq_lead_catalog_items_lead_item",
            "lead_id",
            "item_id",
            unique=True,
            postgresql_where=text("variant_id IS NULL"),
        ),
        Index(
            "uq_lead_catalog_items_lead_variant",
            "lead_id",
            "item_id",
            "variant_id",
            unique=True,
            postgresql_where=text("variant_id IS NOT NULL"),
        ),
        Index("ix_lead_catalog_items_tenant_lead", "tenant_id", "lead_id"),
        Index("ix_lead_catalog_items_tenant_item", "tenant_id", "item_id"),
        {"extend_existing": True},
    )


class LeadNote(BaseModel):
    """One internal note on a lead."""

    __tablename__ = "lead_notes"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_notes_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_lead_notes_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    body = Column(Text, nullable=False)
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_lead_notes_created_by", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_lead_notes_updated_by", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint("length(btrim(body)) > 0", name="ck_lead_notes_body_not_blank"),
        Index(
            "ix_lead_notes_tenant_lead_created",
            "tenant_id",
            "lead_id",
            "created_at",
            "id",
        ),
        {"extend_existing": True},
    )


class LeadDocument(BaseModel):
    """Metadata for a file kept in Supabase Storage against a lead."""

    __tablename__ = "lead_documents"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_documents_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_lead_documents_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    document_type = Column(
        Enum(
            LeadDocumentType,
            values_callable=lambda obj: [e.value for e in obj],
            name="leaddocumenttype",
            native_enum=True,
        ),
        nullable=False,
        default=LeadDocumentType.DOCUMENT,
        server_default=text("'document'::leaddocumenttype"),
    )
    title = Column(String(255), nullable=True)
    file_name = Column(String(255), nullable=False)
    storage_path = Column(Text, nullable=False)
    mime_type = Column(String(120), nullable=True)
    size_bytes = Column(BigInteger, nullable=True)
    uploaded_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_lead_documents_uploaded_by", ondelete="SET NULL"),
        nullable=True,
    )
    # Links an auto-saved invoice PDF to its invoice so regenerating replaces it.
    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", name="fk_lead_documents_invoice_id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "storage_path", name="uq_lead_documents_tenant_storage_path"
        ),
        Index(
            "uq_lead_documents_lead_invoice",
            "tenant_id",
            "lead_id",
            "invoice_id",
            unique=True,
            postgresql_where=text("invoice_id IS NOT NULL"),
        ),
        CheckConstraint(
            "length(btrim(file_name)) > 0",
            name="ck_lead_documents_file_name_not_blank",
        ),
        CheckConstraint(
            "length(btrim(storage_path)) > 0",
            name="ck_lead_documents_storage_path_not_blank",
        ),
        CheckConstraint(
            "size_bytes IS NULL OR size_bytes > 0",
            name="ck_lead_documents_size_positive",
        ),
        Index(
            "ix_lead_documents_tenant_lead_created",
            "tenant_id",
            "lead_id",
            "created_at",
            "id",
        ),
        Index("ix_lead_documents_tenant_type", "tenant_id", "document_type"),
        {"extend_existing": True},
    )


class LeadEvent(BaseModel):
    """Append-only journey event for a lead."""

    __tablename__ = "lead_events"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_events_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_lead_events_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type = Column(String(80), nullable=False)
    event_source = Column(
        Enum(
            LeadEventSource,
            values_callable=lambda obj: [e.value for e in obj],
            name="leadeventsource",
            native_enum=True,
        ),
        nullable=False,
        default=LeadEventSource.CRM,
        server_default=text("'crm'::leadeventsource"),
    )
    actor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_lead_events_actor_id", ondelete="SET NULL"),
        nullable=True,
    )
    description = Column(Text, nullable=True)
    payload = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    external_id = Column(String(255), nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    occurred_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    __table_args__ = (
        CheckConstraint(
            "length(btrim(event_type)) > 0",
            name="ck_lead_events_event_type_not_blank",
        ),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_lead_events_duration_non_negative",
        ),
        Index(
            "ix_lead_events_tenant_lead_occurred",
            "tenant_id",
            "lead_id",
            "occurred_at",
            "id",
        ),
        Index(
            "ix_lead_events_tenant_type_occurred",
            "tenant_id",
            "event_type",
            "occurred_at",
        ),
        Index(
            "ix_lead_events_tenant_source_occurred",
            "tenant_id",
            "event_source",
            "occurred_at",
        ),
        Index(
            "ix_lead_events_tenant_actor_occurred",
            "tenant_id",
            "actor_id",
            "occurred_at",
            postgresql_where=text("actor_id IS NOT NULL"),
        ),
        Index(
            "ix_lead_events_tenant_external",
            "tenant_id",
            "external_id",
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        {"extend_existing": True},
    )


class LeadAttribution(BaseModel):
    """One attribution snapshot per lead (UTMs, click ids, campaign ids)."""

    __tablename__ = "lead_attributions"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_attributions_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_lead_attributions_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    landing_page_url = Column(Text, nullable=True)
    referrer_url = Column(Text, nullable=True)
    utm_source = Column(String(255), nullable=True)
    utm_medium = Column(String(255), nullable=True)
    utm_campaign = Column(String(255), nullable=True)
    utm_term = Column(String(255), nullable=True)
    utm_content = Column(String(255), nullable=True)
    utm_id = Column(String(255), nullable=True)
    gclid = Column(String(255), nullable=True)
    gbraid = Column(String(255), nullable=True)
    wbraid = Column(String(255), nullable=True)
    fbclid = Column(String(255), nullable=True)
    msclkid = Column(String(255), nullable=True)
    ttclid = Column(String(255), nullable=True)
    li_fat_id = Column(String(255), nullable=True)
    campaign_id = Column(String(255), nullable=True)
    adset_id = Column(String(255), nullable=True)
    ad_id = Column(String(255), nullable=True)
    extra_params = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    captured_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    __table_args__ = (
        UniqueConstraint("lead_id", name="uq_lead_attributions_lead_id"),
        Index(
            "ix_lead_attributions_tenant_source_campaign",
            "tenant_id",
            "utm_source",
            "utm_campaign",
        ),
        Index(
            "ix_lead_attributions_tenant_captured_at",
            "tenant_id",
            "captured_at",
        ),
        Index(
            "ix_lead_attributions_tenant_gclid",
            "tenant_id",
            "gclid",
            postgresql_where=text("gclid IS NOT NULL"),
        ),
        Index(
            "ix_lead_attributions_tenant_fbclid",
            "tenant_id",
            "fbclid",
            postgresql_where=text("fbclid IS NOT NULL"),
        ),
        Index(
            "ix_lead_attributions_extra_params_gin",
            "extra_params",
            postgresql_using="gin",
            postgresql_ops={"extra_params": "jsonb_path_ops"},
        ),
        {"extend_existing": True},
    )
