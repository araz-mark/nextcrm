"""Public integration webhook receivers.

No bearer auth or CSRF: authenticity comes from the per-tenant
``webhook_token`` in the path plus the provider signature over the raw body
(verified in the service before the payload is parsed). Audio sync is
scheduled after the response.
"""

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Query, Request
from fastapi.responses import PlainTextResponse

from backend.libs.common.logging import get_logger
from backend.services.integrations.src.adapters.elevenlabs import SIGNATURE_HEADER
from backend.services.integrations.src.adapters.facebook import (
    SIGNATURE_HEADER as FACEBOOK_SIGNATURE_HEADER,
)
from backend.services.integrations.src.api.schemas import (
    ElevenLabsWebhookResponse,
    FacebookWebhookResponse,
)
from backend.services.integrations.src.services.audio_service import (
    sync_conversation_audio_safe,
)
from backend.services.integrations.src.services.facebook_leads_service import (
    get_facebook_service,
)
from backend.services.integrations.src.services.ingestion_service import (
    get_ingestion_service,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/v1/webhooks", tags=["Webhooks"], redirect_slashes=False
)


@router.post(
    "/elevenlabs/{webhook_token}",
    response_model=ElevenLabsWebhookResponse,
    summary="Receive an ElevenLabs post-call webhook",
)
async def receive_elevenlabs_webhook(
    webhook_token: str,
    request: Request,
    background_tasks: BackgroundTasks,
) -> ElevenLabsWebhookResponse:
    """Verify, deduplicate and ingest an ElevenLabs webhook delivery."""
    raw_body = await request.body()
    signature_header = request.headers.get(SIGNATURE_HEADER)
    result = await get_ingestion_service().process_webhook(
        webhook_token=webhook_token,
        raw_body=raw_body,
        signature_header=signature_header,
    )
    if result.get("status") == "processed" and result.get("audio_pending"):
        background_tasks.add_task(
            sync_conversation_audio_safe,
            result["tenant_id"],
            result["conversation_id"],
        )
    return ElevenLabsWebhookResponse(
        status=result["status"],
        event_type=result.get("event_type"),
        conversation_id=result.get("conversation_id"),
        lead_id=result.get("lead_id"),
    )


@router.get(
    "/facebook/{webhook_token}",
    summary="Verify the Facebook Lead Ads webhook subscription",
)
async def verify_facebook_webhook(
    webhook_token: str,
    hub_mode: Optional[str] = Query(None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(None, alias="hub.challenge"),
) -> PlainTextResponse:
    """Answer Meta's webhook verification handshake with the challenge."""
    challenge = await get_facebook_service().verify_subscription(
        webhook_token=webhook_token,
        mode=hub_mode,
        verify_token=hub_verify_token,
        challenge=hub_challenge,
    )
    return PlainTextResponse(challenge)


@router.post(
    "/facebook/{webhook_token}",
    response_model=FacebookWebhookResponse,
    summary="Receive a Facebook Lead Ads webhook",
)
async def receive_facebook_webhook(
    webhook_token: str,
    request: Request,
) -> FacebookWebhookResponse:
    """Verify, deduplicate and ingest Facebook Lead Ads deliveries."""
    raw_body = await request.body()
    signature_header = request.headers.get(FACEBOOK_SIGNATURE_HEADER)
    result = await get_facebook_service().process_webhook(
        webhook_token=webhook_token,
        raw_body=raw_body,
        signature_header=signature_header,
    )
    return FacebookWebhookResponse(
        status=result["status"],
        event_type=result.get("event_type"),
        lead_id=result.get("lead_id"),
        processed=result.get("processed", 0),
    )
