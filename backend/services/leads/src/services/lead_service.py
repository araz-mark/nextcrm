"""Lead management service.

Every tenant owns its leads. A lead can reference the tenant's pipeline stage,
source, tags, an active staff owner plus followers (``lead_assignments``),
catalog products/services with optional variants (``lead_catalog_items``) and
one tracking snapshot (``lead_attributions``). Every create/update appends to
``lead_events`` so the History tab can show exactly what changed, who changed
it and when. Future WhatsApp / Facebook / Google integrations reuse the same
service entry points (``event_source`` + ``attribution``) and
``record_event`` for notes, documents, messages and calls.

Writes commit here — routers stay thin and never touch the database directly.
"""

import json
import math
from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from uuid import UUID

from psycopg import errors as psycopg_errors
from psycopg.types.json import Jsonb

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.lead import (
    ATTRIBUTION_VALUE_COLUMNS,
    LEAD_FROM_SQL,
    LEAD_PUBLIC_COLUMNS,
    serialize_assignee,
    serialize_attribution,
    serialize_catalog_item,
    serialize_event,
    serialize_lead,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.leads.src.services.attribution import (
    AttributionData,
    detect_attribution_platform,
    parse_attribution,
)

logger = get_logger(__name__)

_NAME_MAX_LENGTH = 200
_EMAIL_MAX_LENGTH = 255
_PHONE_MAX_LENGTH = 50
_CITY_MAX_LENGTH = 120

_PRIORITY_VALUES = ("low", "medium", "high")
_STATUS_VALUES = ("open", "closed")
_EVENT_SOURCE_VALUES = ("crm", "whatsapp", "api", "system", "import")

# Snapshot keys compared on update; order drives chronological change lists.
_SNAPSHOT_FIELDS = (
    "name",
    "email",
    "phone",
    "city",
    "address",
    "source",
    "stage",
    "priority",
    "active_status",
    "followup_at",
    "initial_notes",
    "tags",
    "owner",
    "followers",
    "catalog_items",
)
_ASSIGNMENT_FIELDS = frozenset({"owner", "followers"})

_FIELD_LABELS: Dict[str, str] = {
    "name": "Name",
    "email": "Email",
    "phone": "Phone",
    "city": "City",
    "address": "Address",
    "source": "Source",
    "stage": "Stage",
    "priority": "Priority",
    "active_status": "Open status",
    "followup_at": "Follow-up",
    "initial_notes": "Initial notes",
    "tags": "Tags",
    "owner": "Owner",
    "followers": "Followers",
    "catalog_items": "Products & services",
    "won_at": "Won at",
    "closed_at": "Closed at",
    "landing_page_url": "Landing page URL",
    "referrer_url": "Referrer URL",
    "utm_source": "utm_source",
    "utm_medium": "utm_medium",
    "utm_campaign": "utm_campaign",
    "utm_term": "utm_term",
    "utm_content": "utm_content",
    "utm_id": "utm_id",
    "gclid": "gclid",
    "gbraid": "gbraid",
    "wbraid": "wbraid",
    "fbclid": "fbclid",
    "msclkid": "msclkid",
    "ttclid": "ttclid",
    "li_fat_id": "li_fat_id",
    "campaign_id": "Campaign ID",
    "adset_id": "Adset ID",
    "ad_id": "Ad ID",
    "extra_params": "Extra tracking params",
}

_ATTRIBUTION_INSERT_SQL = (
    "INSERT INTO lead_attributions (tenant_id, lead_id, "
    + ", ".join(ATTRIBUTION_VALUE_COLUMNS)
    + ", captured_at) VALUES (%s, %s, "
    + ", ".join(["%s"] * len(ATTRIBUTION_VALUE_COLUMNS))
    + ", %s)"
)
_ATTRIBUTION_UPDATE_SQL = (
    "UPDATE lead_attributions SET "
    + ", ".join(f"{column} = %s" for column in ATTRIBUTION_VALUE_COLUMNS)
    + ", captured_at = %s, updated_at = now() WHERE id = %s AND tenant_id = %s"
)

_EVENT_SELECT_COLUMNS = (
    "e.id, e.lead_id, e.event_type, e.event_source, e.actor_id, "
    "e.description, e.payload, e.external_id, e.duration_seconds, "
    "e.occurred_at, e.created_at, u.name AS actor_name"
)
_EVENT_FROM_SQL = (
    "FROM lead_events e LEFT JOIN users u ON u.id = e.actor_id"
)


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------


def _enum_value(value: Any) -> Any:
    """Return the plain string for enum-typed columns."""
    if isinstance(value, PyEnum):
        return value.value
    return value


def _normalize_name(name: Any) -> str:
    """Trim, collapse internal whitespace and validate a lead name."""
    cleaned = " ".join(str(name or "").split())
    if not cleaned:
        raise ValidationException("Lead name is required")
    if len(cleaned) > _NAME_MAX_LENGTH:
        raise ValidationException(
            f"Lead name must be {_NAME_MAX_LENGTH} characters or fewer"
        )
    return cleaned


def _optional_text(
    value: Any, *, label: str, max_length: Optional[int] = None
) -> Optional[str]:
    """Trim optional text; an empty string clears the field to NULL."""
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    if max_length is not None and len(cleaned) > max_length:
        raise ValidationException(f"{label} must be {max_length} characters or fewer")
    return cleaned


def _normalize_email(value: Any) -> Optional[str]:
    cleaned = _optional_text(value, label="Email", max_length=_EMAIL_MAX_LENGTH)
    return cleaned.lower() if cleaned else None


def _to_datetime(value: Any, *, label: str) -> Optional[datetime]:
    """Coerce a datetime / ISO string to an aware UTC timestamp."""
    if value is None:
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValidationException(
                f"{label} must be a valid ISO-8601 timestamp"
            ) from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def _like_pattern(value: str) -> str:
    """Escape LIKE wildcards for a ``%value%`` ILIKE pattern."""
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _coerce_uuid(value: Any, *, label: str = "Identifier") -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationException(f"{label} is not a valid id") from exc


def _dedupe_uuids(values: Sequence[Any], *, label: str = "Identifier") -> List[UUID]:
    unique: List[UUID] = []
    seen: set = set()
    for item in values or []:
        if item is None:
            continue
        value = _coerce_uuid(item, label=label)
        if value not in seen:
            seen.add(value)
            unique.append(value)
    return unique


def _uuid_list(values: Sequence[Any]) -> List[UUID]:
    """Coerce a sequence of ids to UUID objects for ``ANY(%s)`` parameters."""
    return [_coerce_uuid(value) for value in values]


def _validate_priority(value: Any) -> str:
    text = str(value).strip().lower() if value is not None else ""
    if text not in _PRIORITY_VALUES:
        raise ValidationException("Priority must be low, medium or high")
    return text


def _validate_status(value: Any) -> str:
    text = str(value).strip().lower() if value is not None else ""
    if text not in _STATUS_VALUES:
        raise ValidationException("Open status must be open or closed")
    return text


def _validate_event_source(value: Any) -> str:
    text = str(value).strip().lower() if value is not None else "crm"
    if text not in _EVENT_SOURCE_VALUES:
        raise ValidationException(
            "Event source must be crm, whatsapp, api, system or import"
        )
    return text


def _field_label(field: str) -> str:
    return _FIELD_LABELS.get(field, field.replace("_", " ").title())


def _user_label(ref: Optional[Mapping[str, Any]]) -> Optional[str]:
    if not ref:
        return None
    return ref.get("name") or ref.get("email")


def _join_labels(items: Sequence[Mapping[str, Any]], *, key: Optional[str] = None) -> Optional[str]:
    labels: List[str] = []
    for item in items or []:
        label = item.get(key) if key else _user_label(item)
        if label:
            labels.append(str(label))
    return ", ".join(labels) if labels else None


def _build_snapshot(
    row: Mapping[str, Any],
    tags: Sequence[Mapping[str, Any]],
    owner: Optional[Mapping[str, Any]],
    followers: Sequence[Mapping[str, Any]],
    catalog_items: Sequence[Mapping[str, Any]],
) -> Dict[str, Optional[str]]:
    """Comparable view of a lead and its links used to diff updates."""
    return {
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "city": row["city"],
        "address": row["address"],
        "source": row["source_name"],
        "stage": row["stage_name"],
        "priority": _enum_value(row["priority"]),
        "active_status": _enum_value(row["active_status"]),
        "followup_at": _iso(row["followup_at"]),
        "initial_notes": row["initial_notes"],
        "tags": _join_labels(tags, key="name"),
        "owner": _user_label(owner),
        "followers": _join_labels(followers),
        "catalog_items": _join_labels(catalog_items, key="label"),
    }


def _diff_snapshots(
    before: Mapping[str, Optional[str]], after: Mapping[str, Optional[str]]
) -> List[Dict[str, Any]]:
    changes: List[Dict[str, Any]] = []
    for field in _SNAPSHOT_FIELDS:
        old_value = before.get(field) or None
        new_value = after.get(field) or None
        if old_value != new_value:
            changes.append({"field": field, "from": old_value, "to": new_value})
    return changes


def _describe_fields(changes: Sequence[Mapping[str, Any]]) -> str:
    labels = [_field_label(str(change["field"])) for change in changes]
    return ", ".join(labels)


# ---------------------------------------------------------------------------
# Attribution helpers
# ---------------------------------------------------------------------------


def _attribution_params(columns: Mapping[str, Any]) -> List[Any]:
    params: List[Any] = []
    for column in ATTRIBUTION_VALUE_COLUMNS:
        value = columns.get(column)
        if column == "extra_params":
            params.append(Jsonb(dict(value or {})))
        else:
            params.append(value)
    return params


_PLATFORM_CLICK_FAMILIES: Dict[str, tuple] = {
    "google": ("gclid", "gbraid", "wbraid"),
    "meta": ("fbclid",),
}
_PLATFORM_FAMILY: Dict[str, str] = {
    "google": "google",
    "google_ads": "google",
    "facebook": "meta",
    "instagram": "meta",
}
_AD_SCOPE_COLUMNS = frozenset({"campaign_id", "adset_id", "ad_id"})


def _attribution_family(platform: Optional[str]) -> Optional[str]:
    return _PLATFORM_FAMILY.get(str(platform or "").lower())


def _is_meta_extra_key(key: Any) -> bool:
    text = str(key or "")
    return text == "ctwa_clid" or text == "referral" or text.startswith("referral_")


def _stale_attribution_columns(
    existing: Mapping[str, Any], incoming_platform: Optional[str]
) -> set:
    """Click ids (and ad ids) that belong to a different platform than incoming."""
    incoming_family = _attribution_family(incoming_platform)
    if not incoming_family:
        return set()
    stale = {
        column
        for family, columns in _PLATFORM_CLICK_FAMILIES.items()
        if family != incoming_family
        for column in columns
    }
    has_opposite_click = any(
        existing.get(column)
        for family, columns in _PLATFORM_CLICK_FAMILIES.items()
        if family != incoming_family
        for column in columns
    )
    existing_platform = detect_attribution_platform(existing)
    if has_opposite_click or (
        existing_platform
        and _attribution_family(existing_platform)
        and _attribution_family(existing_platform) != incoming_family
    ):
        stale.update(_AD_SCOPE_COLUMNS)
    return stale


def _merge_attribution(
    existing: Optional[Mapping[str, Any]], data: AttributionData
) -> Dict[str, Any]:
    """Merge incoming tracking data over an existing attribution snapshot.

    Incoming non-null values win, but click ids / ad ids from a different ad
    platform are dropped so a new Google Ads click does not keep a stale
    ``fbclid`` from an earlier Meta visit (and vice versa).
    """
    incoming = data.to_columns()
    if not existing:
        return incoming
    incoming_family = _attribution_family(detect_attribution_platform(data))
    stale_columns = _stale_attribution_columns(existing, detect_attribution_platform(data))
    clear_meta_extras = bool(incoming_family and incoming_family != "meta")
    merged: Dict[str, Any] = {}
    for column in ATTRIBUTION_VALUE_COLUMNS:
        if column == "extra_params":
            combined = dict(existing.get("extra_params") or {})
            if clear_meta_extras:
                combined = {
                    key: value
                    for key, value in combined.items()
                    if not _is_meta_extra_key(key)
                }
            combined.update(incoming.get("extra_params") or {})
            merged[column] = combined
            continue
        value = incoming.get(column)
        if value is None and column in stale_columns:
            merged[column] = None
        else:
            merged[column] = value if value is not None else existing.get(column)
    return merged


def _attribution_changes(
    existing: Optional[Mapping[str, Any]], new_columns: Mapping[str, Any]
) -> List[Dict[str, Any]]:
    old = existing or {}
    changes: List[Dict[str, Any]] = []
    for column in ATTRIBUTION_VALUE_COLUMNS:
        old_value = old.get(column)
        new_value = new_columns.get(column)
        if column == "extra_params":
            old_extra = dict(old_value or {})
            new_extra = dict(new_value or {})
            if old_extra != new_extra:
                changes.append(
                    {
                        "field": column,
                        "from": json.dumps(old_extra, sort_keys=True)
                        if old_extra
                        else None,
                        "to": json.dumps(new_extra, sort_keys=True)
                        if new_extra
                        else None,
                    }
                )
            continue
        old_scalar = old_value if old_value not in ("", None) else None
        new_scalar = new_value if new_value not in ("", None) else None
        if old_scalar != new_scalar:
            changes.append({"field": column, "from": old_scalar, "to": new_scalar})
    return changes


class LeadService:
    """CRUD, options, attribution and journey events for a tenant's leads."""

    # ------------------------------------------------------------------
    # Tenant-scoped reference validation
    # ------------------------------------------------------------------

    @staticmethod
    async def _ensure_stage(
        cur: Any, tenant_id: str, stage_id: str
    ) -> Mapping[str, Any]:
        await cur.execute(
            "SELECT id, name, slug FROM lead_stages WHERE id = %s AND tenant_id = %s",
            (stage_id, tenant_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise ValidationException("Stage not found in this tenant")
        return row

    @staticmethod
    async def _resolve_default_stage(
        cur: Any, tenant_id: str
    ) -> Optional[Mapping[str, Any]]:
        """Prefer the built-in New stage; fall back to the first by position."""
        await cur.execute(
            """
            SELECT id, name, slug FROM lead_stages
            WHERE tenant_id = %s
            ORDER BY (slug = 'new') DESC, position ASC, id ASC
            LIMIT 1
            """,
            (tenant_id,),
        )
        return await cur.fetchone()

    @staticmethod
    async def _ensure_source(
        cur: Any, tenant_id: str, source_id: str
    ) -> Mapping[str, Any]:
        await cur.execute(
            "SELECT id, name, slug FROM lead_sources WHERE id = %s AND tenant_id = %s",
            (source_id, tenant_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise ValidationException("Source not found in this tenant")
        return row

    @staticmethod
    async def _ensure_active_users(
        cur: Any, tenant_id: str, user_ids: Sequence[Any]
    ) -> List[UUID]:
        unique = _dedupe_uuids(user_ids, label="Assignee id")
        if not unique:
            return []
        await cur.execute(
            "SELECT id FROM users WHERE tenant_id = %s AND status = 'active' AND id = ANY(%s)",
            (tenant_id, unique),
        )
        found = {row["id"] for row in await cur.fetchall()}
        if len(found) != len(unique):
            raise ValidationException(
                "Owner and followers must be active users in this tenant"
            )
        return unique

    @staticmethod
    async def _ensure_tags(
        cur: Any, tenant_id: str, tag_ids: Sequence[Any]
    ) -> List[UUID]:
        """Validate and de-duplicate tag ids, preserving order."""
        unique = _dedupe_uuids(tag_ids, label="Tag id")
        if not unique:
            return []
        await cur.execute(
            "SELECT id FROM lead_tags WHERE tenant_id = %s AND id = ANY(%s)",
            (tenant_id, unique),
        )
        found = {row["id"] for row in await cur.fetchall()}
        if len(found) != len(unique):
            raise ValidationException("One or more tags were not found in this tenant")
        return unique

    @staticmethod
    async def _ensure_catalog_selections(
        cur: Any, tenant_id: str, selections: Sequence[Any]
    ) -> List[Tuple[UUID, Optional[UUID]]]:
        """Validate product/service + variant selections and de-duplicate them."""
        pairs: List[Tuple[UUID, Optional[UUID]]] = []
        seen: set = set()
        for entry in selections or []:
            if isinstance(entry, Mapping):
                raw_item = entry.get("item_id")
                raw_variant = entry.get("variant_id")
            else:
                raw_item = getattr(entry, "item_id", None)
                raw_variant = getattr(entry, "variant_id", None)
            if raw_item is None:
                raise ValidationException("Each catalog selection requires an item_id")
            item_id = _coerce_uuid(raw_item, label="Catalog item id")
            variant_id = (
                _coerce_uuid(raw_variant, label="Catalog variant id")
                if raw_variant
                else None
            )
            key = (item_id, variant_id)
            if key not in seen:
                seen.add(key)
                pairs.append(key)
        if not pairs:
            return []

        item_ids = list({pair[0] for pair in pairs})
        await cur.execute(
            "SELECT id FROM catalog_items WHERE tenant_id = %s AND id = ANY(%s)",
            (tenant_id, item_ids),
        )
        found_items = {row["id"] for row in await cur.fetchall()}
        if len(found_items) != len(item_ids):
            raise ValidationException(
                "One or more products/services were not found in this tenant"
            )

        variant_pairs = [(item_id, variant_id) for item_id, variant_id in pairs if variant_id]
        if variant_pairs:
            variant_ids = list({variant_id for _, variant_id in variant_pairs})
            await cur.execute(
                "SELECT id, item_id FROM catalog_variants WHERE tenant_id = %s AND id = ANY(%s)",
                (tenant_id, variant_ids),
            )
            variant_parents = {row["id"]: row["item_id"] for row in await cur.fetchall()}
            for item_id, variant_id in variant_pairs:
                if variant_parents.get(variant_id) != item_id:
                    raise ValidationException(
                        "Variant not found for the selected product/service"
                    )
        return pairs

    # ------------------------------------------------------------------
    # Read helpers
    # ------------------------------------------------------------------

    async def _fetch_lead_row(
        self,
        cur: Any,
        tenant_id: str,
        lead_id: str,
        *,
        for_update: bool = False,
    ) -> Optional[Mapping[str, Any]]:
        lock = " FOR UPDATE OF l" if for_update else ""
        await cur.execute(
            f"""
            SELECT {LEAD_PUBLIC_COLUMNS}
            {LEAD_FROM_SQL}
            WHERE l.id = %s AND l.tenant_id = %s{lock}
            """,
            (lead_id, tenant_id),
        )
        return await cur.fetchone()

    async def _fetch_tags(
        self, cur: Any, tenant_id: str, lead_ids: Sequence[str]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Return ``{lead_id: [tag refs]}`` ordered alphabetically by name."""
        result: Dict[str, List[Dict[str, Any]]] = {}
        if not lead_ids:
            return result
        await cur.execute(
            """
            SELECT lta.lead_id, t.id, t.name, t.slug
            FROM lead_tag_assignments lta
            JOIN lead_tags t ON t.id = lta.tag_id AND t.tenant_id = lta.tenant_id
            WHERE lta.tenant_id = %s AND lta.lead_id = ANY(%s)
            ORDER BY lower(t.name) ASC, t.id ASC
            """,
            (tenant_id, _uuid_list(lead_ids)),
        )
        for row in await cur.fetchall():
            result.setdefault(str(row["lead_id"]), []).append(
                {"id": str(row["id"]), "name": row["name"], "slug": row["slug"]}
            )
        return result

    async def _fetch_assignments(
        self, cur: Any, tenant_id: str, lead_ids: Sequence[str]
    ) -> Dict[str, Dict[str, Any]]:
        """Return ``{lead_id: {"owner": ref|None, "followers": [refs]}}``."""
        result: Dict[str, Dict[str, Any]] = {}
        if not lead_ids:
            return result
        await cur.execute(
            """
            SELECT la.lead_id, la.is_owner, u.id, u.name, u.email
            FROM lead_assignments la
            JOIN users u ON u.id = la.user_id
            WHERE la.tenant_id = %s AND la.lead_id = ANY(%s)
            ORDER BY la.is_owner DESC, lower(coalesce(u.name, u.email)) ASC, u.id ASC
            """,
            (tenant_id, _uuid_list(lead_ids)),
        )
        for row in await cur.fetchall():
            entry = result.setdefault(
                str(row["lead_id"]), {"owner": None, "followers": []}
            )
            ref = serialize_assignee(row)
            if bool(row["is_owner"]) and entry["owner"] is None:
                entry["owner"] = ref
            elif not bool(row["is_owner"]):
                entry["followers"].append(ref)
        return result

    async def _fetch_catalog_items(
        self, cur: Any, tenant_id: str, lead_ids: Sequence[str]
    ) -> Dict[str, List[Dict[str, Any]]]:
        result: Dict[str, List[Dict[str, Any]]] = {}
        if not lead_ids:
            return result
        await cur.execute(
            """
            SELECT lci.lead_id, lci.item_id, ci.name AS item_name,
                   ci.item_type, lci.variant_id, cv.title AS variant_title
            FROM lead_catalog_items lci
            JOIN catalog_items ci
              ON ci.id = lci.item_id AND ci.tenant_id = lci.tenant_id
            LEFT JOIN catalog_variants cv
              ON cv.id = lci.variant_id AND cv.tenant_id = lci.tenant_id
            WHERE lci.tenant_id = %s AND lci.lead_id = ANY(%s)
            ORDER BY lower(ci.name) ASC, lci.variant_id NULLS FIRST,
                     lower(cv.title) ASC, lci.id ASC
            """,
            (tenant_id, _uuid_list(lead_ids)),
        )
        for row in await cur.fetchall():
            result.setdefault(str(row["lead_id"]), []).append(
                serialize_catalog_item(row)
            )
        return result

    async def _fetch_attributions(
        self, cur: Any, tenant_id: str, lead_ids: Sequence[str]
    ) -> Dict[str, Dict[str, Any]]:
        result: Dict[str, Dict[str, Any]] = {}
        if not lead_ids:
            return result
        await cur.execute(
            "SELECT * FROM lead_attributions WHERE tenant_id = %s AND lead_id = ANY(%s)",
            (tenant_id, _uuid_list(lead_ids)),
        )
        for row in await cur.fetchall():
            result[str(row["lead_id"])] = serialize_attribution(row)
        return result

    async def _assemble_lead(
        self, cur: Any, tenant_id: str, lead_id: str
    ) -> Dict[str, Any]:
        """Load a lead and all of its joined references inside one cursor."""
        row = await self._fetch_lead_row(cur, tenant_id, lead_id)
        if row is None:
            raise BusinessLogicException(
                "Lead not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        tags_by_lead = await self._fetch_tags(cur, tenant_id, [lead_id])
        assign_by_lead = await self._fetch_assignments(cur, tenant_id, [lead_id])
        catalog_by_lead = await self._fetch_catalog_items(cur, tenant_id, [lead_id])
        attribution_by_lead = await self._fetch_attributions(cur, tenant_id, [lead_id])
        assignment = assign_by_lead.get(lead_id, {"owner": None, "followers": []})
        return serialize_lead(
            row,
            tags=tags_by_lead.get(lead_id),
            owner=assignment["owner"],
            followers=assignment["followers"],
            catalog_items=catalog_by_lead.get(lead_id),
            attribution=attribution_by_lead.get(lead_id),
        )

    # ------------------------------------------------------------------
    # Write helpers
    # ------------------------------------------------------------------

    @staticmethod
    async def _insert_assignments(
        cur: Any,
        tenant_id: str,
        lead_id: str,
        owner_id: Optional[UUID],
        follower_ids: Sequence[UUID],
    ) -> None:
        if owner_id is not None:
            await cur.execute(
                """
                INSERT INTO lead_assignments (tenant_id, lead_id, user_id, is_owner)
                VALUES (%s, %s, %s, true)
                """,
                (tenant_id, lead_id, owner_id),
            )
        for user_id in follower_ids:
            if owner_id is not None and user_id == owner_id:
                continue
            await cur.execute(
                """
                INSERT INTO lead_assignments (tenant_id, lead_id, user_id, is_owner)
                VALUES (%s, %s, %s, false)
                """,
                (tenant_id, lead_id, user_id),
            )

    @staticmethod
    async def _sync_assignments(
        cur: Any,
        tenant_id: str,
        lead_id: str,
        owner_id: Optional[UUID],
        follower_ids: Sequence[UUID],
    ) -> None:
        """Replace a lead's owner/followers while preserving retained ``assigned_at``."""
        desired: List[Tuple[UUID, bool]] = []
        if owner_id is not None:
            desired.append((owner_id, True))
        seen = {owner_id} if owner_id is not None else set()
        for user_id in follower_ids:
            if user_id in seen:
                continue
            seen.add(user_id)
            desired.append((user_id, False))

        # Demote existing owner rows first so the partial unique index never trips.
        await cur.execute(
            """
            UPDATE lead_assignments SET is_owner = false
            WHERE tenant_id = %s AND lead_id = %s AND is_owner
            """,
            (tenant_id, lead_id),
        )
        desired_ids = [user_id for user_id, _ in desired]
        if desired_ids:
            await cur.execute(
                """
                DELETE FROM lead_assignments
                WHERE tenant_id = %s AND lead_id = %s AND NOT (user_id = ANY(%s))
                """,
                (tenant_id, lead_id, desired_ids),
            )
        else:
            await cur.execute(
                "DELETE FROM lead_assignments WHERE tenant_id = %s AND lead_id = %s",
                (tenant_id, lead_id),
            )
        for user_id, is_owner in desired:
            await cur.execute(
                """
                INSERT INTO lead_assignments (tenant_id, lead_id, user_id, is_owner)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (lead_id, user_id)
                DO UPDATE SET is_owner = EXCLUDED.is_owner
                """,
                (tenant_id, lead_id, user_id, is_owner),
            )

    @staticmethod
    async def _insert_attribution(
        cur: Any,
        tenant_id: str,
        lead_id: str,
        columns: Mapping[str, Any],
        captured_at: datetime,
    ) -> None:
        await cur.execute(
            _ATTRIBUTION_INSERT_SQL,
            (tenant_id, lead_id, *_attribution_params(columns), captured_at),
        )

    @staticmethod
    async def _update_attribution(
        cur: Any,
        tenant_id: str,
        attribution_id: str,
        columns: Mapping[str, Any],
        captured_at: datetime,
    ) -> None:
        await cur.execute(
            _ATTRIBUTION_UPDATE_SQL,
            (*_attribution_params(columns), captured_at, attribution_id, tenant_id),
        )

    @staticmethod
    async def _insert_event(
        cur: Any,
        tenant_id: str,
        lead_id: str,
        event_type: str,
        *,
        event_source: str = "crm",
        actor_id: Optional[str] = None,
        description: Optional[str] = None,
        payload: Optional[Mapping[str, Any]] = None,
        external_id: Optional[str] = None,
        duration_seconds: Optional[int] = None,
        occurred_at: Optional[datetime] = None,
    ) -> str:
        await cur.execute(
            """
            INSERT INTO lead_events (
                tenant_id, lead_id, event_type, event_source, actor_id,
                description, payload, external_id, duration_seconds, occurred_at
            )
            VALUES (%s, %s, %s, %s::leadeventsource, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                tenant_id,
                lead_id,
                event_type,
                event_source,
                actor_id,
                description,
                Jsonb(dict(payload or {})),
                external_id,
                duration_seconds,
                occurred_at or datetime.now(timezone.utc),
            ),
        )
        inserted = await cur.fetchone()
        return str(inserted["id"])

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def list_leads(
        self,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 20,
        q: Optional[str] = None,
        stage_id: Optional[str] = None,
        source_id: Optional[str] = None,
        tag_id: Optional[str] = None,
        assignee_id: Optional[str] = None,
        priority: Optional[str] = None,
        active_status: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return a newest-first page of the tenant's leads with embedded refs."""
        clauses: List[str] = ["l.tenant_id = %s"]
        params: List[Any] = [tenant_id]

        if stage_id:
            clauses.append("l.stage_id = %s")
            params.append(stage_id)
        if source_id:
            clauses.append("l.source_id = %s")
            params.append(source_id)
        if active_status:
            clauses.append("l.active_status = %s::leadstatus")
            params.append(_validate_status(active_status))
        if priority:
            clauses.append("l.priority = %s::leadpriority")
            params.append(_validate_priority(priority))
        if assignee_id:
            clauses.append(
                "EXISTS (SELECT 1 FROM lead_assignments la "
                "WHERE la.lead_id = l.id AND la.tenant_id = l.tenant_id "
                "AND la.user_id = %s)"
            )
            params.append(assignee_id)
        if tag_id:
            clauses.append(
                "EXISTS (SELECT 1 FROM lead_tag_assignments lta "
                "WHERE lta.lead_id = l.id AND lta.tenant_id = l.tenant_id "
                "AND lta.tag_id = %s)"
            )
            params.append(tag_id)
        if q and q.strip():
            pattern = _like_pattern(q.strip())
            clauses.append(
                "(l.name ILIKE %s OR l.email ILIKE %s OR l.phone ILIKE %s "
                "OR l.city ILIKE %s)"
            )
            params.extend([pattern, pattern, pattern, pattern])

        where_sql = f"WHERE {' AND '.join(clauses)}"

        async def _query() -> tuple[int, List[Mapping[str, Any]], Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT count(*) AS total FROM leads l {where_sql}",
                        tuple(params),
                    )
                    total_row = await cur.fetchone()
                    total = int(total_row["total"]) if total_row else 0

                    await cur.execute(
                        f"""
                        SELECT {LEAD_PUBLIC_COLUMNS}
                        {LEAD_FROM_SQL}
                        {where_sql}
                        ORDER BY l.created_at DESC, l.id DESC
                        LIMIT %s OFFSET %s
                        """,
                        tuple(params) + (page_size, (page - 1) * page_size),
                    )
                    rows = list(await cur.fetchall())
                    lead_ids = [str(row["id"]) for row in rows]
                    related = {
                        "tags": await self._fetch_tags(cur, tenant_id, lead_ids),
                        "assignments": await self._fetch_assignments(
                            cur, tenant_id, lead_ids
                        ),
                        "catalog": await self._fetch_catalog_items(
                            cur, tenant_id, lead_ids
                        ),
                        "attribution": await self._fetch_attributions(
                            cur, tenant_id, lead_ids
                        ),
                    }
            return total, rows, related

        total, rows, related = await with_connection_retry(_query)
        total_pages = math.ceil(total / page_size) if page_size else 0
        items: List[Dict[str, Any]] = []
        for row in rows:
            lead_id = str(row["id"])
            assignment = related["assignments"].get(
                lead_id, {"owner": None, "followers": []}
            )
            items.append(
                serialize_lead(
                    row,
                    tags=related["tags"].get(lead_id),
                    owner=assignment["owner"],
                    followers=assignment["followers"],
                    catalog_items=related["catalog"].get(lead_id),
                    attribution=related["attribution"].get(lead_id),
                )
            )
        return {
            "items": items,
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
        }

    async def get_lead(self, lead_id: str, *, tenant_id: str) -> Dict[str, Any]:
        """Return one lead with its embedded references and attribution."""

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    return await self._assemble_lead(cur, tenant_id, lead_id)

        return await with_connection_retry(_query)

    async def get_form_options(self, *, tenant_id: str) -> Dict[str, Any]:
        """Tenant-scoped dropdown data for the Lead Detail form.

        Returns stages (in pipeline order), sources, tags, active users
        (owners/followers) and non-archived catalog products/services with
        their active variants.
        """

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT id, name, slug FROM lead_stages
                        WHERE tenant_id = %s
                        ORDER BY position ASC, created_at ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    stages = [
                        {"id": str(row["id"]), "name": row["name"], "slug": row["slug"]}
                        for row in await cur.fetchall()
                    ]

                    await cur.execute(
                        """
                        SELECT id, name, slug FROM lead_sources
                        WHERE tenant_id = %s
                        ORDER BY lower(name) ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    sources = [
                        {"id": str(row["id"]), "name": row["name"], "slug": row["slug"]}
                        for row in await cur.fetchall()
                    ]

                    await cur.execute(
                        """
                        SELECT id, name, slug FROM lead_tags
                        WHERE tenant_id = %s
                        ORDER BY lower(name) ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    tags = [
                        {"id": str(row["id"]), "name": row["name"], "slug": row["slug"]}
                        for row in await cur.fetchall()
                    ]

                    await cur.execute(
                        """
                        SELECT id, name, email, role FROM users
                        WHERE tenant_id = %s AND status = 'active'
                        ORDER BY lower(coalesce(name, email)) ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    users = [
                        {
                            "id": str(row["id"]),
                            "name": row["name"],
                            "email": row["email"],
                            "role": _enum_value(row["role"]),
                        }
                        for row in await cur.fetchall()
                    ]

                    await cur.execute(
                        """
                        SELECT id, name, item_type FROM catalog_items
                        WHERE tenant_id = %s
                          AND status <> 'archived'::catalogitemstatus
                        ORDER BY lower(name) ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    item_rows = list(await cur.fetchall())
                    item_ids = [row["id"] for row in item_rows]
                    variants_by_item: Dict[str, List[Dict[str, str]]] = {}
                    if item_ids:
                        await cur.execute(
                            """
                            SELECT id, item_id, title FROM catalog_variants
                            WHERE tenant_id = %s AND item_id = ANY(%s)
                              AND is_active = true
                            ORDER BY position ASC, lower(title) ASC, id ASC
                            """,
                            (tenant_id, item_ids),
                        )
                        for row in await cur.fetchall():
                            variants_by_item.setdefault(
                                str(row["item_id"]), []
                            ).append({"id": str(row["id"]), "title": row["title"]})

                    catalog_items = [
                        {
                            "id": str(row["id"]),
                            "name": row["name"],
                            "item_type": _enum_value(row["item_type"]),
                            "variants": variants_by_item.get(str(row["id"]), []),
                        }
                        for row in item_rows
                    ]
            return {
                "stages": stages,
                "sources": sources,
                "tags": tags,
                "users": users,
                "catalog_items": catalog_items,
            }

        return await with_connection_retry(_query)

    async def list_assignees(self, *, tenant_id: str) -> List[Dict[str, Any]]:
        """Return active tenant members ordered by name/email."""

        async def _query() -> List[Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT id, name, email, role
                        FROM users
                        WHERE tenant_id = %s AND status = 'active'
                        ORDER BY lower(coalesce(name, email)) ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    return list(await cur.fetchall())

        rows = await with_connection_retry(_query)
        return [
            {
                "id": str(row["id"]),
                "name": row["name"],
                "email": row["email"],
                "role": _enum_value(row["role"]),
            }
            for row in rows
        ]

    async def create_lead(
        self,
        *,
        tenant_id: str,
        created_by: Optional[str],
        payload: Mapping[str, Any],
        event_source: str = "crm",
        actor_id: Optional[str] = None,
        occurred_at: Optional[datetime] = None,
        auto_outreach: bool = True,
    ) -> Dict[str, Any]:
        """Create a lead with its links, attribution snapshot and created event.

        ``auto_outreach`` schedules the tenant's WhatsApp welcome template for
        non-chat leads; widget/WhatsApp chat ingestion passes False because
        those leads already started the conversation themselves.
        """
        source_kind = _validate_event_source(event_source)
        name = _normalize_name(payload.get("name", ""))
        email = _normalize_email(payload.get("email"))
        phone = _optional_text(
            payload.get("phone"), label="Phone", max_length=_PHONE_MAX_LENGTH
        )
        city = _optional_text(
            payload.get("city"), label="City", max_length=_CITY_MAX_LENGTH
        )
        address = _optional_text(payload.get("address"), label="Address")
        initial_notes = _optional_text(
            payload.get("initial_notes"), label="Initial notes"
        )
        priority = _validate_priority(payload.get("priority") or "medium")
        active_status = _validate_status(payload.get("active_status") or "open")
        followup_at = _to_datetime(payload.get("followup_at"), label="Follow-up")

        stage_id = payload.get("stage_id")
        source_id = payload.get("source_id")
        tag_ids = payload.get("tag_ids") or []
        owner_raw = payload.get("owner_id")
        follower_raw = payload.get("follower_ids") or []
        catalog_raw = payload.get("catalog_items") or []
        attribution_data = parse_attribution(payload.get("attribution"))

        resolved_owner = _coerce_uuid(owner_raw, label="Owner id") if owner_raw else None
        resolved_followers = [
            user_id
            for user_id in _dedupe_uuids(follower_raw, label="Follower id")
            if resolved_owner is None or user_id != resolved_owner
        ]

        created_by_id = str(created_by) if created_by else None
        acting_user_id = (
            str(actor_id) if actor_id is not None else created_by_id
        )
        now = datetime.now(timezone.utc)
        event_time = _to_datetime(occurred_at, label="Occurred at") or now

        async def _create() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    if stage_id:
                        stage_row = await self._ensure_stage(
                            cur, tenant_id, str(stage_id)
                        )
                    else:
                        stage_row = await self._resolve_default_stage(cur, tenant_id)
                    resolved_stage_id = str(stage_row["id"]) if stage_row else None
                    stage_name = stage_row["name"] if stage_row else None
                    stage_slug = stage_row["slug"] if stage_row else None

                    source_row = None
                    if source_id:
                        source_row = await self._ensure_source(
                            cur, tenant_id, str(source_id)
                        )
                    resolved_source_id = str(source_row["id"]) if source_row else None
                    source_name = source_row["name"] if source_row else None

                    if resolved_owner is not None:
                        await self._ensure_active_users(cur, tenant_id, [resolved_owner])
                    if resolved_followers:
                        await self._ensure_active_users(cur, tenant_id, resolved_followers)
                    resolved_tags = await self._ensure_tags(cur, tenant_id, tag_ids)
                    resolved_catalog = await self._ensure_catalog_selections(
                        cur, tenant_id, catalog_raw
                    )

                    won_at = now if stage_slug == "won" else None
                    closed_at = now if active_status == "closed" else None

                    await cur.execute(
                        """
                        INSERT INTO leads (
                            tenant_id, name, email, phone, city, address,
                            source_id, stage_id, priority, followup_at,
                            initial_notes, active_status, won_at, closed_at,
                            created_by
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s::leadpriority, %s,
                            %s, %s::leadstatus, %s, %s,
                            %s
                        )
                        RETURNING id
                        """,
                        (
                            tenant_id,
                            name,
                            email,
                            phone,
                            city,
                            address,
                            resolved_source_id,
                            resolved_stage_id,
                            priority,
                            followup_at,
                            initial_notes,
                            active_status,
                            won_at,
                            closed_at,
                            created_by_id,
                        ),
                    )
                    created_row = await cur.fetchone()
                    lead_id = str(created_row["id"])

                    if resolved_tags:
                        await cur.execute(
                            """
                            INSERT INTO lead_tag_assignments (tenant_id, lead_id, tag_id)
                            SELECT %s, %s, tag_id
                            FROM unnest(%s::uuid[]) AS tag_id
                            """,
                            (tenant_id, lead_id, resolved_tags),
                        )

                    await self._insert_assignments(
                        cur, tenant_id, lead_id, resolved_owner, resolved_followers
                    )

                    for item_id, variant_id in resolved_catalog:
                        await cur.execute(
                            """
                            INSERT INTO lead_catalog_items (tenant_id, lead_id, item_id, variant_id)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (tenant_id, lead_id, item_id, variant_id),
                        )

                    if attribution_data is not None:
                        await self._insert_attribution(
                            cur,
                            tenant_id,
                            lead_id,
                            attribution_data.to_columns(),
                            now,
                        )

                    event_payload: Dict[str, Any] = {}
                    if stage_name:
                        event_payload["stage"] = stage_name
                    if source_name:
                        event_payload["source"] = source_name
                    if resolved_owner is not None:
                        event_payload["owner_id"] = str(resolved_owner)
                    if resolved_followers:
                        event_payload["follower_ids"] = [
                            str(user_id) for user_id in resolved_followers
                        ]
                    if attribution_data is not None:
                        columns = attribution_data.to_columns()
                        summary = {
                            column: value
                            for column, value in columns.items()
                            if column != "extra_params" and value
                        }
                        if columns.get("extra_params"):
                            summary["extra_params"] = columns["extra_params"]
                        event_payload["attribution"] = summary

                    await self._insert_event(
                        cur,
                        tenant_id,
                        lead_id,
                        "lead.created",
                        event_source=source_kind,
                        actor_id=acting_user_id,
                        description="Lead created",
                        payload=event_payload,
                        occurred_at=event_time,
                    )

                    lead = await self._assemble_lead(cur, tenant_id, lead_id)
                await conn.commit()
            return lead

        try:
            created = await with_connection_retry(_create)
        except psycopg_errors.ForeignKeyViolation as exc:
            raise ValidationException(
                "A referenced stage, source, user, tag or catalog item no longer exists"
            ) from exc
        except psycopg_errors.UniqueViolation as exc:
            raise ValidationException("Duplicate lead link") from exc
        except psycopg_errors.CheckViolation as exc:
            raise ValidationException("Lead data violates a database constraint") from exc

        logger.info("Lead created: tenant_id=%s lead_id=%s", tenant_id, created["id"])

        if auto_outreach:
            try:
                # Local import: integrations already depends on the leads domain.
                from backend.services.integrations.src.services.whatsapp_outreach_service import (
                    schedule_outreach_for_new_lead,
                )

                schedule_outreach_for_new_lead(tenant_id, str(created["id"]))
            except Exception:  # noqa: BLE001 - outreach must never break creation
                logger.exception(
                    "Failed to schedule WhatsApp outreach: lead_id=%s", created["id"]
                )
        return created

    async def update_lead(
        self,
        lead_id: str,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
        actor_id: Optional[str] = None,
        event_source: str = "crm",
        occurred_at: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Patch a lead's General tab fields and append journey events for changes."""
        source_kind = _validate_event_source(event_source)
        acting_user_id = str(actor_id) if actor_id else None
        now = datetime.now(timezone.utc)
        event_time = _to_datetime(occurred_at, label="Occurred at") or now

        prepared: Dict[str, Any] = {}
        if "name" in payload:
            if payload["name"] is None:
                raise ValidationException("Lead name is required")
            prepared["name"] = _normalize_name(payload["name"])
        if "email" in payload:
            prepared["email"] = _normalize_email(payload["email"])
        if "phone" in payload:
            prepared["phone"] = _optional_text(
                payload["phone"], label="Phone", max_length=_PHONE_MAX_LENGTH
            )
        if "city" in payload:
            prepared["city"] = _optional_text(
                payload["city"], label="City", max_length=_CITY_MAX_LENGTH
            )
        if "address" in payload:
            prepared["address"] = _optional_text(payload["address"], label="Address")
        if "initial_notes" in payload:
            prepared["initial_notes"] = _optional_text(
                payload["initial_notes"], label="Initial notes"
            )
        if "priority" in payload:
            if payload["priority"] is None:
                raise ValidationException("Priority is required")
            prepared["priority"] = _validate_priority(payload["priority"])
        if "active_status" in payload:
            if payload["active_status"] is None:
                raise ValidationException("Open status is required")
            prepared["active_status"] = _validate_status(payload["active_status"])
        if "followup_at" in payload:
            prepared["followup_at"] = _to_datetime(
                payload["followup_at"], label="Follow-up"
            )

        has_stage = "stage_id" in payload
        has_source = "source_id" in payload
        has_tags = "tag_ids" in payload
        has_owner = "owner_id" in payload
        has_followers = "follower_ids" in payload
        has_catalog = "catalog_items" in payload
        has_attribution = "attribution" in payload
        attribution_data = (
            parse_attribution(payload.get("attribution")) if has_attribution else None
        )

        related_requested = (
            has_tags
            or has_owner
            or has_followers
            or has_catalog
            or attribution_data is not None
        )
        if not prepared and not has_stage and not has_source and not related_requested:
            return await self.get_lead(lead_id, tenant_id=tenant_id)

        async def _update() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    old_row = await self._fetch_lead_row(
                        cur, tenant_id, lead_id, for_update=True
                    )
                    if old_row is None:
                        raise BusinessLogicException(
                            "Lead not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )

                    old_tags = (
                        await self._fetch_tags(cur, tenant_id, [lead_id])
                    ).get(lead_id, [])
                    old_assign = (
                        await self._fetch_assignments(cur, tenant_id, [lead_id])
                    ).get(lead_id, {"owner": None, "followers": []})
                    old_catalog = (
                        await self._fetch_catalog_items(cur, tenant_id, [lead_id])
                    ).get(lead_id, [])
                    old_attr = (
                        await self._fetch_attributions(cur, tenant_id, [lead_id])
                    ).get(lead_id)
                    old_snapshot = _build_snapshot(
                        old_row,
                        old_tags,
                        old_assign["owner"],
                        old_assign["followers"],
                        old_catalog,
                    )

                    # --- Stage / source ------------------------------------
                    stage_changed = False
                    new_stage_id_value: Optional[str] = None
                    new_stage_row: Optional[Mapping[str, Any]] = None
                    if has_stage:
                        requested_stage = payload.get("stage_id")
                        if requested_stage:
                            new_stage_row = await self._ensure_stage(
                                cur, tenant_id, str(requested_stage)
                            )
                            new_stage_id_value = str(new_stage_row["id"])
                        else:
                            new_stage_id_value = None
                        old_stage_value = (
                            str(old_row["stage_id"]) if old_row["stage_id"] else None
                        )
                        stage_changed = new_stage_id_value != old_stage_value

                    old_stage_slug = old_row["stage_slug"]
                    if not stage_changed:
                        new_stage_slug = old_stage_slug
                    elif new_stage_row is not None:
                        new_stage_slug = new_stage_row["slug"]
                    else:
                        new_stage_slug = None

                    source_changed = False
                    new_source_id_value: Optional[str] = None
                    if has_source:
                        requested_source = payload.get("source_id")
                        if requested_source:
                            source_row = await self._ensure_source(
                                cur, tenant_id, str(requested_source)
                            )
                            new_source_id_value = str(source_row["id"])
                        else:
                            new_source_id_value = None
                        old_source_value = (
                            str(old_row["source_id"]) if old_row["source_id"] else None
                        )
                        source_changed = new_source_id_value != old_source_value

                    # --- Ownership -----------------------------------------
                    old_owner_id = (
                        old_assign["owner"]["id"] if old_assign["owner"] else None
                    )
                    old_follower_ids = [
                        follower["id"] for follower in old_assign["followers"]
                    ]
                    new_owner_id = old_owner_id
                    new_follower_ids = list(old_follower_ids)
                    if has_owner:
                        requested_owner = payload.get("owner_id")
                        if requested_owner:
                            new_owner_id = str(
                                _coerce_uuid(requested_owner, label="Owner id")
                            )
                        else:
                            new_owner_id = None
                    if has_followers:
                        requested_followers = payload.get("follower_ids") or []
                        new_follower_ids = [
                            str(user_id)
                            for user_id in _dedupe_uuids(
                                requested_followers, label="Follower id"
                            )
                            if str(user_id) != new_owner_id
                        ]
                    elif new_owner_id:
                        new_follower_ids = [
                            user_id
                            for user_id in new_follower_ids
                            if user_id != new_owner_id
                        ]

                    users_to_validate: List[UUID] = []
                    if new_owner_id and new_owner_id != old_owner_id:
                        users_to_validate.append(UUID(new_owner_id))
                    for user_id in new_follower_ids:
                        if (
                            user_id not in old_follower_ids
                            and user_id != old_owner_id
                        ):
                            users_to_validate.append(UUID(user_id))
                    if users_to_validate:
                        await self._ensure_active_users(cur, tenant_id, users_to_validate)

                    assignments_changed = (
                        new_owner_id != old_owner_id
                        or set(new_follower_ids) != set(old_follower_ids)
                    )
                    new_owner_uuid = UUID(new_owner_id) if new_owner_id else None
                    new_follower_uuids = [UUID(uid) for uid in new_follower_ids]

                    # --- Tags / catalog links -------------------------------
                    resolved_tags: Optional[List[UUID]] = None
                    if has_tags:
                        resolved_tags = await self._ensure_tags(
                            cur, tenant_id, payload.get("tag_ids") or []
                        )
                    resolved_catalog: Optional[List[Tuple[UUID, Optional[UUID]]]] = None
                    if has_catalog:
                        resolved_catalog = await self._ensure_catalog_selections(
                            cur, tenant_id, payload.get("catalog_items") or []
                        )

                    # --- Attribution merge ----------------------------------
                    attribution_columns: Optional[Dict[str, Any]] = None
                    if attribution_data is not None:
                        attribution_columns = _merge_attribution(
                            old_attr, attribution_data
                        )

                    # --- Lead scalar updates --------------------------------
                    fields: List[str] = []
                    values: List[Any] = []
                    for column in ("name", "email", "phone", "city", "address", "initial_notes"):
                        if column in prepared:
                            fields.append(f"{column} = %s")
                            values.append(prepared[column])
                    if "priority" in prepared:
                        fields.append("priority = %s::leadpriority")
                        values.append(prepared["priority"])
                    if "followup_at" in prepared:
                        fields.append("followup_at = %s")
                        values.append(prepared["followup_at"])
                    if stage_changed:
                        fields.append("stage_id = %s")
                        values.append(new_stage_id_value)
                    if source_changed:
                        fields.append("source_id = %s")
                        values.append(new_source_id_value)

                    old_won_at = old_row["won_at"]
                    new_won_at = old_won_at
                    if stage_changed:
                        if new_stage_slug == "won" and old_stage_slug != "won":
                            new_won_at = now
                        elif old_stage_slug == "won" and new_stage_slug != "won":
                            new_won_at = None
                    if new_won_at != old_won_at:
                        fields.append("won_at = %s")
                        values.append(new_won_at)

                    old_status = _enum_value(old_row["active_status"])
                    new_status = prepared.get("active_status", old_status)
                    old_closed_at = old_row["closed_at"]
                    new_closed_at = old_closed_at
                    if new_status != old_status:
                        new_closed_at = now if new_status == "closed" else None
                        fields.append("active_status = %s::leadstatus")
                        values.append(new_status)
                    if new_closed_at != old_closed_at:
                        fields.append("closed_at = %s")
                        values.append(new_closed_at)

                    if fields:
                        await cur.execute(
                            f"UPDATE leads SET {', '.join(fields)} "
                            "WHERE id = %s AND tenant_id = %s",
                            tuple(values) + (lead_id, tenant_id),
                        )
                    elif related_requested:
                        await cur.execute(
                            "UPDATE leads SET updated_at = now() "
                            "WHERE id = %s AND tenant_id = %s",
                            (lead_id, tenant_id),
                        )

                    # --- Sync links ----------------------------------------
                    if resolved_tags is not None:
                        await cur.execute(
                            "DELETE FROM lead_tag_assignments "
                            "WHERE lead_id = %s AND tenant_id = %s",
                            (lead_id, tenant_id),
                        )
                        if resolved_tags:
                            await cur.execute(
                                """
                                INSERT INTO lead_tag_assignments (tenant_id, lead_id, tag_id)
                                SELECT %s, %s, tag_id
                                FROM unnest(%s::uuid[]) AS tag_id
                                """,
                                (tenant_id, lead_id, resolved_tags),
                            )

                    if assignments_changed:
                        await self._sync_assignments(
                            cur,
                            tenant_id,
                            lead_id,
                            new_owner_uuid,
                            new_follower_uuids,
                        )

                    if resolved_catalog is not None:
                        old_pairs = {
                            (
                                UUID(item["item_id"]),
                                UUID(item["variant_id"]) if item["variant_id"] else None,
                            )
                            for item in old_catalog
                        }
                        if old_pairs != set(resolved_catalog):
                            await cur.execute(
                                "DELETE FROM lead_catalog_items "
                                "WHERE lead_id = %s AND tenant_id = %s",
                                (lead_id, tenant_id),
                            )
                            for item_id, variant_id in resolved_catalog:
                                await cur.execute(
                                    """
                                    INSERT INTO lead_catalog_items
                                        (tenant_id, lead_id, item_id, variant_id)
                                    VALUES (%s, %s, %s, %s)
                                    """,
                                    (tenant_id, lead_id, item_id, variant_id),
                                )

                    attr_changes: List[Dict[str, Any]] = []
                    if attribution_columns is not None:
                        attr_changes = _attribution_changes(
                            old_attr, attribution_columns
                        )
                        if attr_changes:
                            if old_attr:
                                await self._update_attribution(
                                    cur,
                                    tenant_id,
                                    old_attr["id"],
                                    attribution_columns,
                                    now,
                                )
                            else:
                                await self._insert_attribution(
                                    cur,
                                    tenant_id,
                                    lead_id,
                                    attribution_columns,
                                    now,
                                )

                    # --- Diff + journey events -----------------------------
                    new_row = await self._fetch_lead_row(cur, tenant_id, lead_id)
                    new_tags = (
                        await self._fetch_tags(cur, tenant_id, [lead_id])
                    ).get(lead_id, [])
                    new_assign = (
                        await self._fetch_assignments(cur, tenant_id, [lead_id])
                    ).get(lead_id, {"owner": None, "followers": []})
                    new_catalog = (
                        await self._fetch_catalog_items(cur, tenant_id, [lead_id])
                    ).get(lead_id, [])
                    new_snapshot = _build_snapshot(
                        new_row,
                        new_tags,
                        new_assign["owner"],
                        new_assign["followers"],
                        new_catalog,
                    )
                    changes = _diff_snapshots(old_snapshot, new_snapshot)

                    won_transition = (
                        stage_changed
                        and new_stage_slug == "won"
                        and old_stage_slug != "won"
                    )
                    won_change = (
                        {
                            "field": "won_at",
                            "from": _iso(old_won_at),
                            "to": _iso(new_won_at),
                        }
                        if old_won_at != new_won_at
                        else None
                    )
                    closed_change = (
                        {
                            "field": "closed_at",
                            "from": _iso(old_closed_at),
                            "to": _iso(new_closed_at),
                        }
                        if old_closed_at != new_closed_at
                        else None
                    )

                    rest_changes: List[Dict[str, Any]] = []
                    assigned_changes: List[Dict[str, Any]] = []
                    status_changes: List[Dict[str, Any]] = []
                    won_stage_change: Optional[Dict[str, Any]] = None
                    for change in changes:
                        field = change["field"]
                        if field in _ASSIGNMENT_FIELDS:
                            assigned_changes.append(change)
                        elif field == "active_status":
                            status_changes.append(change)
                        elif field == "stage" and won_transition:
                            won_stage_change = change
                        else:
                            rest_changes.append(change)

                    common_event = {
                        "event_source": source_kind,
                        "actor_id": acting_user_id,
                        "occurred_at": event_time,
                    }

                    if won_transition:
                        won_changes: List[Dict[str, Any]] = []
                        if won_stage_change:
                            won_changes.append(won_stage_change)
                        if won_change:
                            won_changes.append(won_change)
                        if won_changes:
                            await self._insert_event(
                                cur,
                                tenant_id,
                                lead_id,
                                "lead.won",
                                description="Lead marked as won",
                                payload={"changes": won_changes},
                                **common_event,
                            )
                        won_change = None
                    if won_change is not None:
                        rest_changes.append(won_change)

                    if status_changes:
                        status_event_changes = list(status_changes)
                        if closed_change:
                            status_event_changes.append(closed_change)
                        was_closed = new_status == "closed"
                        await self._insert_event(
                            cur,
                            tenant_id,
                            lead_id,
                            "lead.closed" if was_closed else "lead.reopened",
                            description=(
                                "Lead marked as closed"
                                if was_closed
                                else "Lead reopened"
                            ),
                            payload={"changes": status_event_changes},
                            **common_event,
                        )
                    elif closed_change is not None:
                        rest_changes.append(closed_change)

                    if assigned_changes:
                        assigned_fields = {change["field"] for change in assigned_changes}
                        if assigned_fields == {"owner", "followers"}:
                            assignment_description = "Owner and followers updated"
                        elif "owner" in assigned_fields:
                            assignment_description = "Owner updated"
                        else:
                            assignment_description = "Followers updated"
                        await self._insert_event(
                            cur,
                            tenant_id,
                            lead_id,
                            "lead.assigned",
                            description=assignment_description,
                            payload={"changes": assigned_changes},
                            **common_event,
                        )

                    if rest_changes:
                        await self._insert_event(
                            cur,
                            tenant_id,
                            lead_id,
                            "lead.updated",
                            description=(
                                "Updated " + _describe_fields(rest_changes)
                            ),
                            payload={"changes": rest_changes},
                            **common_event,
                        )

                    if attr_changes:
                        await self._insert_event(
                            cur,
                            tenant_id,
                            lead_id,
                            "attribution.captured",
                            description=(
                                "Tracking attribution captured"
                                if old_attr is None
                                else "Tracking attribution updated"
                            ),
                            payload={"changes": attr_changes},
                            **common_event,
                        )

                    lead = await self._assemble_lead(cur, tenant_id, lead_id)
                await conn.commit()
            return lead

        try:
            updated = await with_connection_retry(_update)
        except psycopg_errors.ForeignKeyViolation as exc:
            raise ValidationException(
                "A referenced stage, source, user, tag or catalog item no longer exists"
            ) from exc
        except psycopg_errors.UniqueViolation as exc:
            raise ValidationException("Duplicate lead link") from exc
        except psycopg_errors.CheckViolation as exc:
            raise ValidationException("Lead data violates a database constraint") from exc

        logger.info("Lead updated: tenant_id=%s lead_id=%s", tenant_id, lead_id)
        return updated

    async def delete_lead(self, lead_id: str, *, tenant_id: str) -> None:
        """Delete a lead (all child rows cascade)."""
        if not lead_id:
            raise ValidationException("Lead id is required")

        async def _delete() -> int:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "DELETE FROM leads WHERE id = %s AND tenant_id = %s",
                        (lead_id, tenant_id),
                    )
                    count = cur.rowcount
                await conn.commit()
            return count

        deleted = await with_connection_retry(_delete)
        if not deleted:
            raise BusinessLogicException(
                "Lead not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        logger.info("Lead deleted: tenant_id=%s lead_id=%s", tenant_id, lead_id)

    async def list_events(
        self,
        lead_id: str,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """Return a newest-first page of the lead's journey events."""

        async def _query() -> tuple[int, List[Mapping[str, Any]]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT 1 FROM leads WHERE id = %s AND tenant_id = %s",
                        (lead_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Lead not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    await cur.execute(
                        "SELECT count(*) AS total FROM lead_events "
                        "WHERE tenant_id = %s AND lead_id = %s",
                        (tenant_id, lead_id),
                    )
                    total_row = await cur.fetchone()
                    total = int(total_row["total"]) if total_row else 0
                    await cur.execute(
                        f"""
                        SELECT {_EVENT_SELECT_COLUMNS}
                        {_EVENT_FROM_SQL}
                        WHERE e.tenant_id = %s AND e.lead_id = %s
                        ORDER BY e.occurred_at DESC, e.created_at DESC, e.id DESC
                        LIMIT %s OFFSET %s
                        """,
                        (tenant_id, lead_id, page_size, (page - 1) * page_size),
                    )
                    rows = list(await cur.fetchall())
            return total, rows

        total, rows = await with_connection_retry(_query)
        total_pages = math.ceil(total / page_size) if page_size else 0
        return {
            "items": [serialize_event(row) for row in rows],
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
        }

    async def record_event(
        self,
        lead_id: str,
        *,
        tenant_id: str,
        event_type: str,
        event_source: str = "system",
        actor_id: Optional[str] = None,
        description: Optional[str] = None,
        payload: Optional[Mapping[str, Any]] = None,
        external_id: Optional[str] = None,
        duration_seconds: Optional[int] = None,
        occurred_at: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Append one journey event to a lead.

        Reusable hook for future tabs and integrations: notes
        (``note.added`` / ``note.updated`` / ``note.deleted``), documents
        (``document.uploaded`` / ``document.deleted``), WhatsApp messages
        (``whatsapp.conversation_started`` / ``whatsapp.message``) and calls
        (``call.completed`` with ``duration_seconds`` + ``external_id``).
        """
        clean_type = str(event_type).strip() if event_type else ""
        if not clean_type:
            raise ValidationException("Event type is required")
        if len(clean_type) > 80:
            raise ValidationException("Event type must be 80 characters or fewer")
        source_kind = _validate_event_source(event_source)

        duration: Optional[int] = None
        if duration_seconds is not None:
            try:
                duration = int(duration_seconds)
            except (TypeError, ValueError) as exc:
                raise ValidationException(
                    "Duration must be a whole number of seconds"
                ) from exc
            if duration < 0:
                raise ValidationException("Duration cannot be negative")

        ext_id = _optional_text(external_id, label="External id", max_length=255)
        clean_description = _optional_text(description, label="Description")
        occurred = _to_datetime(occurred_at, label="Occurred at") or datetime.now(
            timezone.utc
        )
        event_payload = dict(payload) if isinstance(payload, Mapping) else {}
        actor = str(actor_id) if actor_id else None

        async def _insert() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM leads WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (lead_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Lead not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    event_id = await self._insert_event(
                        cur,
                        tenant_id,
                        lead_id,
                        clean_type,
                        event_source=source_kind,
                        actor_id=actor,
                        description=clean_description,
                        payload=event_payload,
                        external_id=ext_id,
                        duration_seconds=duration,
                        occurred_at=occurred,
                    )
                    await cur.execute(
                        f"""
                        SELECT {_EVENT_SELECT_COLUMNS}
                        {_EVENT_FROM_SQL}
                        WHERE e.id = %s AND e.tenant_id = %s
                        """,
                        (event_id, tenant_id),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return serialize_event(row)

        try:
            event = await with_connection_retry(_insert)
        except psycopg_errors.ForeignKeyViolation as exc:
            raise ValidationException(
                "Event references a user or lead that no longer exists"
            ) from exc
        except psycopg_errors.CheckViolation as exc:
            raise ValidationException("Event data violates a database constraint") from exc

        logger.info(
            "Lead event recorded: tenant_id=%s lead_id=%s event_type=%s",
            tenant_id,
            lead_id,
            clean_type,
        )
        return event


_lead_service: Optional[LeadService] = None


def get_lead_service() -> LeadService:
    """Return the process-wide lead service."""
    global _lead_service
    if _lead_service is None:
        _lead_service = LeadService()
    return _lead_service
