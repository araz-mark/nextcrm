"""Tenant model for the multi-tenant CRM.

A tenant is one customer company on the platform. Every back-office account
except the single platform owner (``superadmin``) belongs to exactly one tenant
through ``users.tenant_id``.
"""

from enum import Enum as PyEnum
from typing import Any, Dict, Mapping

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)

from backend.libs.contracts.models.base import BaseModel

# Columns every API response may expose.
TENANT_PUBLIC_COLUMNS = (
    "id, name, email, phone, industry, subscription_type, subscription_plan, "
    "status, subscription_started_at, subscription_expires_at, created_at, updated_at"
)

# Self-service company profile (Settings -> Company Profile and invoice header).
TENANT_PROFILE_COLUMNS = (
    "id, name, email, phone, industry, legal_name, address, website, "
    "default_currency, logo_url, terms_and_conditions, subscription_type, "
    "subscription_plan, status, created_at, updated_at"
)


class SubscriptionType(PyEnum):
    """Billing cadence for a tenant subscription."""

    MONTHLY = "monthly"
    YEARLY = "yearly"


class SubscriptionPlan(PyEnum):
    """Feature tier assigned to a tenant.

    The plan controls what the tenant can use inside the CRM (lead caps,
    chatbot/voice integrations, automation workflows, ...).
    """

    BASIC = "basic"
    SILVER = "silver"
    PREMIUM = "premium"


class TenantStatus(PyEnum):
    """Tenant lifecycle; deactivation replaces deletion."""

    ACTIVE = "active"
    INACTIVE = "inactive"


def serialize_tenant(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``tenants`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "industry": row["industry"],
        "subscription_type": str(row["subscription_type"]),
        "subscription_plan": str(row["subscription_plan"]),
        "status": str(row["status"]),
        "subscription_started_at": row["subscription_started_at"],
        "subscription_expires_at": row["subscription_expires_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_tenant_profile(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``tenants`` row to the company-profile API shape."""
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "industry": row["industry"],
        "legal_name": row["legal_name"],
        "address": row["address"],
        "website": row["website"],
        "default_currency": str(row["default_currency"]).strip(),
        "logo_url": row["logo_url"],
        "terms_and_conditions": row["terms_and_conditions"],
        "subscription_type": str(row["subscription_type"]),
        "subscription_plan": str(row["subscription_plan"]),
        "status": str(row["status"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class Tenant(BaseModel):
    """A customer company managed by the platform owner."""

    __tablename__ = "tenants"

    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    phone = Column(String(50), nullable=True)
    industry = Column(String(100), nullable=True)
    subscription_type = Column(
        Enum(
            SubscriptionType,
            values_callable=lambda obj: [e.value for e in obj],
            name="subscriptiontype",
            native_enum=True,
        ),
        nullable=False,
        default=SubscriptionType.MONTHLY,
        server_default=text("'monthly'::subscriptiontype"),
    )
    subscription_plan = Column(
        Enum(
            SubscriptionPlan,
            values_callable=lambda obj: [e.value for e in obj],
            name="subscriptionplan",
            native_enum=True,
        ),
        nullable=False,
        default=SubscriptionPlan.BASIC,
        server_default=text("'basic'::subscriptionplan"),
    )
    status = Column(
        String(20),
        nullable=False,
        default="active",
        server_default=text("'active'"),
    )
    subscription_started_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    subscription_expires_at = Column(DateTime(timezone=True), nullable=True)
    # Default currency inherited by new catalog items (mirrors 0006_catalog).
    default_currency = Column(
        CHAR(3),
        nullable=False,
        server_default=text("'PKR'"),
    )
    # Company identity printed on invoices and proposals (mirrors 0016).
    legal_name = Column(String(255), nullable=True)
    address = Column(String(512), nullable=True)
    website = Column(String(2048), nullable=True)
    logo_url = Column(Text, nullable=True)
    terms_and_conditions = Column(Text, nullable=True)

    __table_args__ = (
        # Tenants are stored lower-cased by the service; uniqueness is enforced
        # at the database level.
        UniqueConstraint("email", name="uq_tenants_email"),
        CheckConstraint(
            "default_currency IN ('PKR','USD','GBP','SAR','AED')",
            name="ck_tenants_default_currency_allowed",
        ),
        # Mirrors ``0001_baseline`` so autogenerate never drops the listing
        # indexes: status filter + newest-first paging, and renewal reporting.
        Index("ix_tenants_status_created_at", "status", "created_at", "id"),
        Index("ix_tenants_created_at_id", "created_at", "id"),
        Index("ix_tenants_subscription_type_status", "subscription_type", "status"),
        Index("ix_tenants_subscription_plan_status", "subscription_plan", "status"),
        {"extend_existing": True},
    )
