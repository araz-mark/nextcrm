"""Shared DTOs for the website API.

Only cross-domain payloads live here. Each new domain (cms, forms, pricing,
site analytics, consent, marketing, chatbot context) adds its own module under
``libs/contracts/schemas/`` — schemas never import ORM models.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    """Base for response DTOs populated from ORM rows."""

    model_config = ConfigDict(from_attributes=True)


class UserSummary(ORMModel):
    """A staff account as returned by the API (never includes the hash)."""

    id: UUID = Field(..., description="User id")
    tenant_id: Optional[UUID] = Field(
        None, description="Tenant id; null only for the platform superadmin"
    )
    email: EmailStr = Field(..., description="Login email")
    name: Optional[str] = Field(None, description="Display name")
    role: str = Field(
        ..., description="superadmin | admin | manager | user | accountant"
    )
    status: str = Field(..., description="active | inactive")
    email_verified: bool = Field(
        False, description="Whether the login email has been verified"
    )
    last_login: Optional[datetime] = Field(None, description="Last successful login")
    created_at: Optional[datetime] = Field(None, description="Creation timestamp")
    updated_at: Optional[datetime] = Field(None, description="Last update timestamp")
