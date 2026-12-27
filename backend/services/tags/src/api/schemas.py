"""Lead tag schemas.

Tags belong to one tenant and are always returned alphabetically by name.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateTagRequest(BaseModel):
    """Tenant-admin payload for a new lead tag."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Display name, e.g. VIP",
    )


class UpdateTagRequest(BaseModel):
    """Tenant-admin payload for renaming a lead tag."""

    name: Optional[str] = Field(
        None,
        min_length=1,
        max_length=100,
        description="New display name",
    )


class TagResponse(BaseModel):
    """A tenant lead tag."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Tag id")
    tenant_id: UUID = Field(..., description="Owning tenant id")
    name: str = Field(..., description="Display name")
    slug: str = Field(..., description="Stable identifier used by leads and integrations")
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListTagsResponse(BaseModel):
    """The tenant's tags, ordered alphabetically by name."""

    items: List[TagResponse]


class DeleteTagResponse(BaseModel):
    """Result of deleting a lead tag."""

    message: str
    tag_id: str
