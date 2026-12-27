"""ElevenLabs integration admin routes.

Tenant admins only: configuration summary, credential save/verify, channel
mapping CRUD and the WhatsApp bot on/off switch. Business rules (encryption,
auto-provisioned webhook token, remote ElevenLabs calls) live in the service.
"""

from typing import Any, Dict
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.integrations.src.api.schemas import (
    CreateElevenLabsChannelRequest,
    DeleteChannelResponse,
    ElevenLabsChannelResponse,
    ElevenLabsConfigResponse,
    UpdateElevenLabsChannelRequest,
    UpdateElevenLabsConfigRequest,
    WhatsAppTemplateListResponse,
)
from backend.services.integrations.src.services.elevenlabs_service import (
    get_elevenlabs_service,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/v1/integrations/elevenlabs",
    tags=["Integrations"],
    redirect_slashes=False,
)

_ELEVENLABS_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Integrations belong to a tenant; the platform superadmin has no workspace."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Integrations are scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get(
    "",
    response_model=ElevenLabsConfigResponse,
    summary="Get ElevenLabs integration settings",
)
async def get_elevenlabs_config(
    current_user: Dict[str, Any] = Depends(_ELEVENLABS_ADMINS),
) -> ElevenLabsConfigResponse:
    """Return the tenant's ElevenLabs summary (masked secrets + channels)."""
    data = await get_elevenlabs_service().get_config_summary(
        tenant_id=_tenant_id(current_user)
    )
    return ElevenLabsConfigResponse(**data)


@router.put(
    "",
    response_model=ElevenLabsConfigResponse,
    summary="Save ElevenLabs credentials",
)
async def update_elevenlabs_config(
    payload: UpdateElevenLabsConfigRequest,
    current_user: Dict[str, Any] = Depends(_ELEVENLABS_ADMINS),
) -> ElevenLabsConfigResponse:
    """Save the API key, webhook signing secret and/or activation flag."""
    updates = payload.model_dump(exclude_unset=True)
    data = await get_elevenlabs_service().update_config(
        tenant_id=_tenant_id(current_user), updates=updates
    )
    return ElevenLabsConfigResponse(**data)


@router.post(
    "/verify",
    response_model=ElevenLabsConfigResponse,
    summary="Verify the stored ElevenLabs API key",
)
async def verify_elevenlabs_config(
    current_user: Dict[str, Any] = Depends(_ELEVENLABS_ADMINS),
) -> ElevenLabsConfigResponse:
    """Check the saved API key against ElevenLabs and update last_verified_at."""
    data = await get_elevenlabs_service().verify_api_key(
        tenant_id=_tenant_id(current_user)
    )
    return ElevenLabsConfigResponse(**data)


@router.get(
    "/whatsapp/templates",
    response_model=WhatsAppTemplateListResponse,
    summary="List approved WhatsApp templates from Meta",
)
async def list_whatsapp_templates(
    current_user: Dict[str, Any] = Depends(_ELEVENLABS_ADMINS),
) -> WhatsAppTemplateListResponse:
    """Fetch the WABA's approved templates for the outreach template picker."""
    templates = await get_elevenlabs_service().list_whatsapp_templates(
        tenant_id=_tenant_id(current_user)
    )
    return WhatsAppTemplateListResponse(templates=templates)


@router.post(
    "/channels",
    response_model=ElevenLabsChannelResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Add an ElevenLabs channel mapping",
)
async def create_elevenlabs_channel(
    payload: CreateElevenLabsChannelRequest,
    current_user: Dict[str, Any] = Depends(_ELEVENLABS_ADMINS),
) -> ElevenLabsChannelResponse:
    """Map an ElevenLabs agent (and WhatsApp number) to a CRM channel."""
    created = await get_elevenlabs_service().create_channel(
        tenant_id=_tenant_id(current_user), payload=payload.model_dump()
    )
    return ElevenLabsChannelResponse(**created)


@router.patch(
    "/channels/{channel_id}",
    response_model=ElevenLabsChannelResponse,
    summary="Edit an ElevenLabs channel mapping",
)
async def update_elevenlabs_channel(
    channel_id: UUID,
    payload: UpdateElevenLabsChannelRequest,
    current_user: Dict[str, Any] = Depends(_ELEVENLABS_ADMINS),
) -> ElevenLabsChannelResponse:
    """Edit a mapping; toggling bot_enabled on WhatsApp calls ElevenLabs first."""
    updated = await get_elevenlabs_service().update_channel(
        str(channel_id),
        tenant_id=_tenant_id(current_user),
        updates=payload.model_dump(exclude_unset=True),
    )
    return ElevenLabsChannelResponse(**updated)


@router.delete(
    "/channels/{channel_id}",
    response_model=DeleteChannelResponse,
    summary="Delete an ElevenLabs channel mapping",
)
async def delete_elevenlabs_channel(
    channel_id: UUID,
    current_user: Dict[str, Any] = Depends(_ELEVENLABS_ADMINS),
) -> DeleteChannelResponse:
    """Remove a mapping; previously ingested conversations are kept."""
    await get_elevenlabs_service().delete_channel(
        str(channel_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteChannelResponse(
        message="Channel mapping deleted", channel_id=str(channel_id)
    )
