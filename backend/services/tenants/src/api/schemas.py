"""Tenant management schemas.

Superadmin creates a tenant together with its first administrator account;
the admin's initial password is chosen in the same payload and can be changed
later by that admin from their profile.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.libs.contracts.models.tenant import (
    SubscriptionPlan,
    SubscriptionType,
    TenantStatus,
)


class CreateTenantRequest(BaseModel):
    """Superadmin payload for a new tenant and its first administrator."""

    name: str = Field(..., min_length=1, max_length=255, description="Tenant company name")
    email: EmailStr = Field(..., description="Tenant contact email (unique)")
    phone: Optional[str] = Field(None, max_length=50, description="Tenant phone number")
    industry: Optional[str] = Field(None, max_length=100, description="Tenant industry")
    subscription_type: SubscriptionType = Field(
        SubscriptionType.MONTHLY, description="monthly | yearly"
    )
    subscription_plan: SubscriptionPlan = Field(
        SubscriptionPlan.BASIC, description="basic | silver | premium"
    )
    subscription_started_at: Optional[datetime] = Field(
        None, description="Defaults to now() when omitted"
    )
    subscription_expires_at: Optional[datetime] = Field(
        None, description="Optional end of the subscription window"
    )
    admin_name: Optional[str] = Field(None, max_length=150, description="Tenant admin display name")
    admin_email: Optional[EmailStr] = Field(
        None, description="Tenant admin login email; defaults to the tenant email"
    )
    admin_password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description="Temporary password for the tenant admin account",
    )


class UpdateTenantRequest(BaseModel):
    """Superadmin payload for editing tenant details or subscription."""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=50)
    industry: Optional[str] = Field(None, max_length=100)
    subscription_type: Optional[SubscriptionType] = None
    subscription_plan: Optional[SubscriptionPlan] = None
    status: Optional[TenantStatus] = None
    subscription_expires_at: Optional[datetime] = None


class TenantResponse(BaseModel):
    """A customer tenant without any admin credentials."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Tenant id")
    name: str = Field(..., description="Tenant company name")
    email: EmailStr = Field(..., description="Tenant contact email")
    phone: Optional[str] = None
    industry: Optional[str] = None
    subscription_type: str = Field(..., description="monthly | yearly")
    subscription_plan: str = Field(..., description="basic | silver | premium")
    status: str = Field(..., description="active | inactive")
    subscription_started_at: Optional[datetime] = None
    subscription_expires_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TenantAdminResponse(BaseModel):
    """The administrator account provisioned with a new tenant."""

    id: UUID = Field(..., description="Admin user id")
    tenant_id: Optional[UUID] = None
    email: EmailStr = Field(..., description="Admin login email")
    name: Optional[str] = None
    role: str = Field(..., description="Always admin for a tenant's first account")
    status: str = Field(..., description="active | inactive")
    last_login: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CreateTenantResponse(BaseModel):
    """Result of creating a tenant and its first administrator."""

    tenant: TenantResponse
    admin: TenantAdminResponse


class TenantPaginationMeta(BaseModel):
    """Page metadata for the tenant list."""

    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_prev: bool


class ListTenantsResponse(BaseModel):
    """Paginated tenant list."""

    items: List[TenantResponse]
    meta: TenantPaginationMeta


class CompanyProfileResponse(BaseModel):
    """Company identity printed on invoices and proposals."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Tenant id")
    name: str = Field(..., description="Company display name")
    email: EmailStr = Field(..., description="Company contact email")
    phone: Optional[str] = None
    industry: Optional[str] = None
    legal_name: Optional[str] = Field(None, description="Registered legal name")
    address: Optional[str] = None
    website: Optional[str] = None
    default_currency: str = Field(..., description="PKR | USD | GBP | SAR | AED")
    logo_url: Optional[str] = None
    terms_and_conditions: Optional[str] = None
    subscription_type: str = Field(..., description="monthly | yearly")
    subscription_plan: str = Field(..., description="basic | silver | premium")
    status: str = Field(..., description="active | inactive")
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class UpdateCompanyProfileRequest(BaseModel):
    """Admin payload for editing the tenant's company profile.

    Omitted fields stay untouched; explicit nulls clear optional fields.
    """

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=50)
    industry: Optional[str] = Field(None, max_length=100)
    legal_name: Optional[str] = Field(None, max_length=255)
    address: Optional[str] = Field(None, max_length=512)
    website: Optional[str] = Field(None, max_length=2048)
    default_currency: Optional[str] = Field(
        None,
        min_length=3,
        max_length=3,
        description="PKR | USD | GBP | SAR | AED",
    )
    logo_url: Optional[str] = Field(
        None, max_length=4096, description="Public URL of the company logo"
    )
    terms_and_conditions: Optional[str] = Field(
        None,
        max_length=5000,
        description="Terms and conditions printed on invoices and proposals",
    )

    @field_validator("default_currency")
    @classmethod
    def _normalize_currency(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        code = value.strip().upper()
        if code not in {"PKR", "USD", "GBP", "SAR", "AED"}:
            raise ValueError("must be one of PKR, USD, GBP, SAR, AED")
        return code
