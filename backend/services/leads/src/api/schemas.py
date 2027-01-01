"""Lead schemas.

Leads belong to one tenant and reference that tenant's stages, sources, tags,
active staff (owner + followers) and catalog products/services with optional
variants. Responses embed the referenced rows plus the lead's attribution
snapshot so the detail drawer needs no extra lookups. Journey events are
exposed separately through ``GET /leads/{lead_id}/events``.
"""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

LeadPriorityLiteral = Literal["low", "medium", "high"]
LeadStatusLiteral = Literal["open", "closed"]
LeadEventSourceLiteral = Literal["crm", "whatsapp", "api", "system", "import"]
LeadDocumentTypeLiteral = Literal[
    "document", "invoice", "quotation", "contract", "receipt", "other"
]


class AttributionInput(BaseModel):
    """Tracking payload captured at lead intake.

    Accepts structured fields, landing/referrer URLs (query params are parsed
    server-side), WhatsApp message text / referral objects and provider
    specific params. Unknown keys are preserved in ``extra_params``.
    """

    model_config = ConfigDict(extra="allow")

    landing_page_url: Optional[str] = Field(None, description="Landing/source page URL")
    referrer_url: Optional[str] = Field(None, description="Referral page URL")
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    utm_term: Optional[str] = None
    utm_content: Optional[str] = None
    utm_id: Optional[str] = None
    gclid: Optional[str] = None
    gbraid: Optional[str] = None
    wbraid: Optional[str] = None
    fbclid: Optional[str] = None
    msclkid: Optional[str] = None
    ttclid: Optional[str] = None
    li_fat_id: Optional[str] = None
    campaign_id: Optional[str] = None
    adset_id: Optional[str] = None
    ad_id: Optional[str] = None
    extra_params: Dict[str, Any] = Field(
        default_factory=dict, description="Provider specific tracking params"
    )
    # Convenience inputs parsed by the attribution helper.
    source_page: Optional[str] = Field(None, description="Alias of landing_page_url")
    referral_page: Optional[str] = Field(None, description="Alias of referrer_url")
    ctwa_clid: Optional[str] = Field(
        None, description="Meta click-to-WhatsApp click id (stored in extra_params)"
    )
    message: Optional[str] = Field(
        None, description="WhatsApp/first message text to scan for tracking params"
    )
    whatsapp_referral: Optional[Dict[str, Any]] = Field(
        None, description="Meta WhatsApp referral object (source_url, ctwa_clid, ...)"
    )


class CatalogSelectionInput(BaseModel):
    """A tenant product/service (and optional variant) attached to a lead."""

    item_id: UUID = Field(..., description="catalog_items.id in the caller's tenant")
    variant_id: Optional[UUID] = Field(
        None, description="catalog_variants.id belonging to the item"
    )


class CreateLeadRequest(BaseModel):
    """Payload to create a lead from the CRM form or an integration."""

    name: str = Field(..., min_length=1, max_length=200, description="Lead name")
    email: Optional[EmailStr] = Field(None, description="Contact email")
    phone: Optional[str] = Field(None, max_length=50, description="Contact phone")
    city: Optional[str] = Field(None, max_length=120, description="City")
    address: Optional[str] = Field(None, description="Street address")
    source_id: Optional[UUID] = Field(None, description="Tenant lead source")
    stage_id: Optional[UUID] = Field(
        None, description="Pipeline stage; defaults to the tenant's New stage"
    )
    priority: LeadPriorityLiteral = Field("medium", description="low | medium | high")
    active_status: LeadStatusLiteral = Field("open", description="open | closed")
    followup_at: Optional[datetime] = Field(None, description="Follow-up date/time")
    initial_notes: Optional[str] = Field(None, description="Notes captured at intake")
    tag_ids: List[UUID] = Field(default_factory=list, description="Tag ids to attach")
    owner_id: Optional[UUID] = Field(
        None, description="Active tenant user who owns the lead"
    )
    follower_ids: List[UUID] = Field(
        default_factory=list, description="Active tenant users following the lead"
    )
    catalog_items: List[CatalogSelectionInput] = Field(
        default_factory=list, description="Attached products/services (and variants)"
    )
    attribution: Optional[AttributionInput] = Field(
        None, description="Tracking info (UTMs, click ids, campaign ids, pages)"
    )


class UpdateLeadRequest(BaseModel):
    """Partial lead patch; explicit nulls clear nullable fields.

    ``tag_ids``, ``owner_id``, ``follower_ids`` and ``catalog_items`` replace
    the lead's current links when present (``null`` clears them). Attribution,
    when present and meaningful, is merged into the lead's attribution row.
    """

    name: Optional[str] = Field(None, min_length=1, max_length=200)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=50)
    city: Optional[str] = Field(None, max_length=120)
    address: Optional[str] = None
    source_id: Optional[UUID] = None
    stage_id: Optional[UUID] = None
    priority: Optional[LeadPriorityLiteral] = None
    active_status: Optional[LeadStatusLiteral] = None
    followup_at: Optional[datetime] = None
    initial_notes: Optional[str] = None
    tag_ids: Optional[List[UUID]] = Field(
        None, description="Replaces the lead's tags when present; null clears them"
    )
    owner_id: Optional[UUID] = Field(
        None, description="Replaces the primary owner when present; null clears it"
    )
    follower_ids: Optional[List[UUID]] = Field(
        None, description="Replaces the lead's followers when present; null clears them"
    )
    catalog_items: Optional[List[CatalogSelectionInput]] = Field(
        None, description="Replaces attached products/services when present"
    )
    attribution: Optional[AttributionInput] = Field(
        None, description="Tracking info to merge into the attribution snapshot"
    )


class LeadStageRef(BaseModel):
    id: UUID
    name: str
    slug: str


class LeadSourceRef(BaseModel):
    id: UUID
    name: str
    slug: Optional[str] = None


class LeadAssigneeRef(BaseModel):
    id: UUID
    name: Optional[str] = None
    email: str


class LeadTagRef(BaseModel):
    id: UUID
    name: str
    slug: str


class LeadCatalogItemRef(BaseModel):
    """A product/service attached to a lead."""

    item_id: UUID
    item_name: str
    item_type: str
    variant_id: Optional[UUID] = None
    variant_title: Optional[str] = None
    label: str


class LeadAttributionResponse(BaseModel):
    """One ``lead_attributions`` snapshot."""

    id: UUID
    lead_id: UUID
    landing_page_url: Optional[str] = None
    referrer_url: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    utm_term: Optional[str] = None
    utm_content: Optional[str] = None
    utm_id: Optional[str] = None
    gclid: Optional[str] = None
    gbraid: Optional[str] = None
    wbraid: Optional[str] = None
    fbclid: Optional[str] = None
    msclkid: Optional[str] = None
    ttclid: Optional[str] = None
    li_fat_id: Optional[str] = None
    campaign_id: Optional[str] = None
    adset_id: Optional[str] = None
    ad_id: Optional[str] = None
    extra_params: Dict[str, Any] = Field(default_factory=dict)
    captured_at: datetime


class LeadResponse(BaseModel):
    """A tenant lead with embedded references, links and attribution."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Lead id")
    tenant_id: UUID = Field(..., description="Owning tenant id")
    name: str = Field(..., description="Lead name")
    email: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None
    source_id: Optional[UUID] = None
    source: Optional[LeadSourceRef] = None
    stage_id: Optional[UUID] = None
    stage: Optional[LeadStageRef] = None
    priority: str = Field(..., description="low | medium | high")
    followup_at: Optional[datetime] = None
    initial_notes: Optional[str] = None
    active_status: str = Field(..., description="open | closed")
    won_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    created_by: Optional[UUID] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    tags: List[LeadTagRef] = Field(default_factory=list)
    owner_id: Optional[UUID] = None
    owner: Optional[LeadAssigneeRef] = None
    follower_ids: List[UUID] = Field(default_factory=list)
    followers: List[LeadAssigneeRef] = Field(default_factory=list)
    catalog_items: List[LeadCatalogItemRef] = Field(default_factory=list)
    attribution: Optional[LeadAttributionResponse] = None


class PaginationMeta(BaseModel):
    """Page metadata for paginated lead lists."""

    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_prev: bool


class ListLeadsResponse(BaseModel):
    """Paginated lead list."""

    items: List[LeadResponse]
    meta: PaginationMeta


class LeadAssigneeResponse(BaseModel):
    """An active tenant member who can own or follow leads."""

    id: UUID
    name: Optional[str] = None
    email: str
    role: str


class ListLeadAssigneesResponse(BaseModel):
    """Active tenant members available as leads' owner/followers."""

    items: List[LeadAssigneeResponse]


class LeadStageOption(BaseModel):
    id: UUID
    name: str
    slug: str


class LeadSourceOption(BaseModel):
    id: UUID
    name: str
    slug: str


class LeadTagOption(BaseModel):
    id: UUID
    name: str
    slug: str


class LeadUserOption(BaseModel):
    id: UUID
    name: Optional[str] = None
    email: str
    role: str


class LeadCatalogVariantOption(BaseModel):
    id: UUID
    title: str


class LeadCatalogItemOption(BaseModel):
    id: UUID
    name: str
    item_type: str
    variants: List[LeadCatalogVariantOption] = Field(default_factory=list)


class LeadFormOptionsResponse(BaseModel):
    """Everything the Lead Detail form needs for its General tab dropdowns."""

    stages: List[LeadStageOption] = Field(default_factory=list)
    sources: List[LeadSourceOption] = Field(default_factory=list)
    tags: List[LeadTagOption] = Field(default_factory=list)
    users: List[LeadUserOption] = Field(default_factory=list)
    catalog_items: List[LeadCatalogItemOption] = Field(default_factory=list)


class LeadEventResponse(BaseModel):
    """One ``lead_events`` row (the append-only lead journey)."""

    id: UUID
    lead_id: UUID
    event_type: str
    event_source: str
    actor_id: Optional[UUID] = None
    actor_name: Optional[str] = None
    description: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    external_id: Optional[str] = None
    duration_seconds: Optional[int] = None
    occurred_at: datetime
    created_at: Optional[datetime] = None


class ListLeadEventsResponse(BaseModel):
    """Paginated newest-first journey events for one lead."""

    items: List[LeadEventResponse]
    meta: PaginationMeta


class DeleteLeadResponse(BaseModel):
    """Result of deleting a lead."""

    message: str
    lead_id: str


class LeadDocumentResponse(BaseModel):
    """One ``lead_documents`` row (metadata of a stored file)."""

    id: UUID
    lead_id: UUID
    document_type: LeadDocumentTypeLiteral
    title: Optional[str] = None
    file_name: str
    storage_path: str
    mime_type: Optional[str] = None
    size_bytes: Optional[int] = None
    uploaded_by: Optional[UUID] = None
    uploaded_by_name: Optional[str] = None
    invoice_id: Optional[UUID] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class ListLeadDocumentsResponse(BaseModel):
    """Newest-first documents attached to one lead."""

    items: List[LeadDocumentResponse] = Field(default_factory=list)


class DeleteLeadDocumentResponse(BaseModel):
    """Result of deleting a lead document."""

    message: str
    document_id: str


class LeadDocumentLinkResponse(BaseModel):
    """Short-lived signed URL for sharing or opening a document."""

    url: str
    expires_in: int
    file_name: str
    mime_type: Optional[str] = None


LeadDashboardGranularityLiteral = Literal["hour", "day", "week", "month"]


class LeadDashboardKpiResponse(BaseModel):
    """One headline card: the value in the window plus its previous-window change."""

    id: str = Field(..., description="leads | active | sales | lost")
    label: str
    value: int
    previous_value: Optional[int] = None
    delta: Optional[float] = Field(
        None, description="Percent change vs the previous window; null without a baseline"
    )
    hint: str


class LeadDashboardTrendPointResponse(BaseModel):
    """One zero-filled bucket of the leads created vs sales and lost series."""

    period_start: datetime
    leads: int
    sales: int
    lost: int


class LeadDashboardFunnelRowResponse(BaseModel):
    """One stage row of the open-lead funnel (or the Unassigned bucket)."""

    key: str
    name: str
    count: int
    percent: float = Field(..., description="Share of all open leads, 0..100")


class LeadDashboardResponse(BaseModel):
    """Everything the dashboard screen renders, from one read."""

    start_at: datetime
    end_at: datetime
    granularity: LeadDashboardGranularityLiteral
    kpis: List[LeadDashboardKpiResponse] = Field(default_factory=list)
    trend: List[LeadDashboardTrendPointResponse] = Field(default_factory=list)
    funnel: List[LeadDashboardFunnelRowResponse] = Field(default_factory=list)
