"""Lead pipeline stage schemas.

Stages belong to one tenant and are always returned as an ordered list; the
``position`` field is every stage's 1-based order number.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateStageRequest(BaseModel):
    """Tenant-admin payload for a new custom stage."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Display name, e.g. Email Sent",
    )
    position: Optional[int] = Field(
        None,
        ge=1,
        description="1-based order; defaults to just before Won when it is last, otherwise the end",
    )


class UpdateStageRequest(BaseModel):
    """Tenant-admin payload for editing a stage's name and/or order."""

    name: Optional[str] = Field(
        None,
        min_length=1,
        max_length=100,
        description="New display name; custom stages only",
    )
    position: Optional[int] = Field(
        None,
        ge=1,
        description="New 1-based order; allowed for every stage, including built-ins",
    )


class StageResponse(BaseModel):
    """A tenant lead stage."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Stage id")
    tenant_id: UUID = Field(..., description="Owning tenant id")
    name: str = Field(..., description="Display name")
    slug: str = Field(..., description="Stable identifier used by leads and integrations")
    position: int = Field(..., description="1-based order within the tenant pipeline")
    is_builtin: bool = Field(
        ..., description="True for the seeded New / Won stages"
    )
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListStagesResponse(BaseModel):
    """The tenant's stages, ordered by position."""

    items: List[StageResponse]


class DeleteStageResponse(BaseModel):
    """Result of deleting a custom stage."""

    message: str
    stage_id: str
