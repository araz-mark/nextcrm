"""Lead source schemas.

Sources belong to one tenant and are always returned alphabetically by name.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateSourceRequest(BaseModel):
    """Tenant-admin payload for a new lead source."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Display name, e.g. Google",
    )


class UpdateSourceRequest(BaseModel):
    """Tenant-admin payload for renaming a lead source."""

    name: Optional[str] = Field(
        None,
        min_length=1,
        max_length=100,
        description="New display name",
    )


class SourceResponse(BaseModel):
    """A tenant lead source."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Source id")
    tenant_id: UUID = Field(..., description="Owning tenant id")
    name: str = Field(..., description="Display name")
    slug: str = Field(..., description="Stable identifier used by leads and integrations")
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListSourcesResponse(BaseModel):
    """The tenant's sources, ordered alphabetically by name."""

    items: List[SourceResponse]


class DeleteSourceResponse(BaseModel):
    """Result of deleting a lead source."""

    message: str
    source_id: str
