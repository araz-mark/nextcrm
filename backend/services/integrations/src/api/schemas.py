"""ElevenLabs integration schemas.

Credentials are write-only: responses expose only presence flags and masked
hints, never the stored API key or webhook signing secret.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OutreachTemplateParam(BaseModel):
    """One template body parameter mapped to a lead field.

    Positional templates ({{1}}, {{2}}) omit ``parameter_name``; named
    templates must set it. Order matters for positional parameters.
    """

    field: str = Field(
        ..., min_length=1, max_length=40,
        description="Lead field: name, first_name, phone, email, city or source",
    )
    parameter_name: Optional[str] = Field(
        None, max_length=120, description="Named template parameter; omit for positional"
    )


class ElevenLabsChannelResponse(BaseModel):
    """A configured agent/phone-number mapping."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Channel mapping id")
    tenant_id: UUID = Field(..., description="Owning tenant id")
    channel: str = Field(..., description="'whatsapp' or 'website'")
    agent_id: str = Field(..., description="ElevenLabs agent id")
    phone_number_id: Optional[str] = Field(
        None, description="WhatsApp phone number id (WhatsApp channels only)"
    )
    label: Optional[str] = Field(None, description="Optional display label")
    lead_source_id: Optional[UUID] = Field(
        None, description="Lead source override; null uses the automatic source"
    )
    lead_source_name: Optional[str] = Field(None, description="Mapped lead source name")
    lead_source_slug: Optional[str] = Field(None, description="Mapped lead source slug")
    bot_enabled: bool = Field(..., description="Whether the bot replies are enabled")
    is_active: bool = Field(..., description="Whether the mapping is active")
    outreach_enabled: bool = Field(
        False, description="Auto-send the welcome template to new non-chat leads"
    )
    outreach_template_name: Optional[str] = Field(
        None, description="Approved Meta template name used for outreach"
    )
    outreach_template_language: Optional[str] = Field(
        None, description="Approved template language code (e.g. en)"
    )
    outreach_template_params: List[OutreachTemplateParam] = Field(
        default_factory=list, description="Ordered template parameter mapping"
    )
    outreach_source_ids: List[UUID] = Field(
        default_factory=list,
        description="Lead sources outreach applies to; empty = every non-chat source",
    )
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ElevenLabsConfigResponse(BaseModel):
    """Workspace configuration summary with masked secrets and channels."""

    configured: bool = Field(
        ..., description="True when both the API key and webhook secret are saved"
    )
    api_key_set: bool = Field(..., description="Whether an API key is stored")
    api_key_hint: Optional[str] = Field(None, description="Masked API key hint")
    webhook_secret_set: bool = Field(..., description="Whether a webhook secret is stored")
    webhook_secret_hint: Optional[str] = Field(None, description="Masked webhook secret hint")
    webhook_token: str = Field(..., description="Unguessable token used in the webhook URL")
    webhook_path: str = Field(..., description="Webhook path to append to the API base URL")
    is_active: bool = Field(..., description="Whether webhook ingestion is enabled")
    last_verified_at: Optional[datetime] = Field(
        None, description="When the API key was last verified with ElevenLabs"
    )
    meta_waba_id: Optional[str] = Field(
        None, description="WhatsApp Business Account id used for template sync"
    )
    meta_token_set: bool = Field(
        False, description="Whether a Meta access token for template sync is stored"
    )
    meta_token_hint: Optional[str] = Field(
        None, description="Masked Meta access token hint"
    )
    channels: List[ElevenLabsChannelResponse] = Field(default_factory=list)


class UpdateElevenLabsConfigRequest(BaseModel):
    """Save credentials / activation. Omitted fields stay unchanged."""

    api_key: Optional[str] = Field(
        None,
        max_length=512,
        description="ElevenLabs API key (xi-api-key); empty string clears it",
    )
    webhook_secret: Optional[str] = Field(
        None,
        max_length=512,
        description="Webhook signing secret; empty string clears it",
    )
    is_active: Optional[bool] = Field(
        None, description="Enable or pause webhook ingestion"
    )
    meta_waba_id: Optional[str] = Field(
        None,
        max_length=120,
        description="WhatsApp Business Account id for template sync; empty string clears it",
    )
    meta_access_token: Optional[str] = Field(
        None,
        max_length=512,
        description="Meta token with whatsapp_business_management; empty string clears it",
    )


class WhatsAppTemplateResponse(BaseModel):
    """An approved Meta message template offered in the outreach picker."""

    name: str = Field(..., description="Template name as approved in Meta")
    language: str = Field(..., description="Template language code, e.g. en or en_US")
    category: Optional[str] = Field(None, description="Meta template category")
    body_text: str = Field("", description="Body text with {{...}} placeholders")
    parameter_names: List[str] = Field(
        default_factory=list,
        description="Named body parameters in order; empty for positional templates",
    )
    parameter_count: int = Field(
        0, description="Number of body parameters (named or positional)"
    )


class WhatsAppTemplateListResponse(BaseModel):
    """Approved templates fetched from the tenant's WABA."""

    templates: List[WhatsAppTemplateResponse] = Field(default_factory=list)


class CreateElevenLabsChannelRequest(BaseModel):
    """Add an agent/phone-number mapping."""

    channel: str = Field(
        ..., min_length=1, max_length=20, description="'whatsapp' or 'website'"
    )
    agent_id: str = Field(..., min_length=1, max_length=120, description="ElevenLabs agent id")
    phone_number_id: Optional[str] = Field(
        None, max_length=120, description="Required for WhatsApp channels"
    )
    label: Optional[str] = Field(None, max_length=120, description="Optional display label")
    lead_source_id: Optional[UUID] = Field(
        None, description="Optional lead source override"
    )
    bot_enabled: Optional[bool] = Field(
        None, description="WhatsApp bot replies; website channels are always false"
    )
    is_active: Optional[bool] = Field(None, description="Whether the mapping is active")
    outreach_enabled: Optional[bool] = Field(
        None, description="Auto WhatsApp outreach for new non-chat leads (WhatsApp only)"
    )
    outreach_template_name: Optional[str] = Field(
        None, max_length=200, description="Approved Meta template name"
    )
    outreach_template_language: Optional[str] = Field(
        None, max_length=20, description="Approved template language code"
    )
    outreach_template_params: Optional[List[OutreachTemplateParam]] = Field(
        None, description="Ordered template parameter mapping"
    )
    outreach_source_ids: Optional[List[UUID]] = Field(
        None, description="Restrict outreach to these lead sources; empty = all non-chat"
    )


class UpdateElevenLabsChannelRequest(BaseModel):
    """Edit an agent/phone-number mapping. Omitted fields stay unchanged."""

    agent_id: Optional[str] = Field(None, min_length=1, max_length=120)
    phone_number_id: Optional[str] = Field(None, max_length=120)
    label: Optional[str] = Field(None, max_length=120)
    lead_source_id: Optional[UUID] = Field(None)
    bot_enabled: Optional[bool] = Field(None)
    is_active: Optional[bool] = Field(None)
    outreach_enabled: Optional[bool] = Field(None)
    outreach_template_name: Optional[str] = Field(None, max_length=200)
    outreach_template_language: Optional[str] = Field(None, max_length=20)
    outreach_template_params: Optional[List[OutreachTemplateParam]] = Field(None)
    outreach_source_ids: Optional[List[UUID]] = Field(None)


class DeleteChannelResponse(BaseModel):
    """Result of removing a channel mapping."""

    message: str
    channel_id: str


class ElevenLabsWebhookResponse(BaseModel):
    """Acknowledgement returned to ElevenLabs."""

    status: str = Field(..., description="'processed', 'duplicate' or 'ignored'")
    event_type: Optional[str] = Field(None, description="Webhook event type")
    conversation_id: Optional[UUID] = Field(None, description="Ingested conversation id")
    lead_id: Optional[UUID] = Field(None, description="Matched or created lead id")


class FacebookConfigResponse(BaseModel):
    """Facebook Lead Ads workspace summary with masked secrets."""

    configured: bool = Field(
        ..., description="True when a page access token is saved"
    )
    page_access_token_set: bool = Field(
        ..., description="Whether a page access token is stored"
    )
    page_access_token_hint: Optional[str] = Field(
        None, description="Masked page access token hint"
    )
    app_secret_set: bool = Field(
        False, description="Whether a per-tenant Meta app secret is stored"
    )
    app_secret_hint: Optional[str] = Field(
        None, description="Masked app secret hint"
    )
    page_id: Optional[str] = Field(None, description="Configured Facebook page id")
    webhook_token: str = Field(..., description="Unguessable token used in the webhook URL")
    verify_token: str = Field(..., description="Token to paste as Meta's verify token")
    webhook_path: str = Field(..., description="Webhook path to append to the API base URL")
    is_active: bool = Field(..., description="Whether webhook ingestion is enabled")
    last_verified_at: Optional[datetime] = Field(
        None, description="When the page access token was last verified"
    )
    lead_source_id: Optional[UUID] = Field(
        None, description="Mapped 'Facebook Form' lead source id"
    )
    lead_source_name: Optional[str] = Field(None, description="Mapped lead source name")
    lead_source_slug: Optional[str] = Field(None, description="Mapped lead source slug")


class UpdateFacebookConfigRequest(BaseModel):
    """Save page token / page id / app secret / activation. Omitted fields stay unchanged."""

    page_access_token: Optional[str] = Field(
        None,
        max_length=512,
        description="Facebook page access token; empty string clears it",
    )
    page_id: Optional[str] = Field(
        None, max_length=120, description="Optional Facebook page id"
    )
    app_secret: Optional[str] = Field(
        None,
        max_length=512,
        description="Tenant's own Meta app secret for webhook signatures; empty string clears it",
    )
    is_active: Optional[bool] = Field(
        None, description="Enable or pause webhook ingestion"
    )


class FacebookWebhookResponse(BaseModel):
    """Acknowledgement returned to Meta / forwarding bridges."""

    status: str = Field(..., description="'processed', 'duplicate' or 'ignored'")
    event_type: Optional[str] = Field(None, description="Webhook event type")
    lead_id: Optional[UUID] = Field(None, description="Matched or created lead id")
    processed: int = Field(0, description="Number of leads ingested")
