"""Redis cache helpers for accounting reads (last-60-days overview).

Uses the revision-counter pattern documented in ``backend/libs/cache/store.py``:
writes bump ``...:<tenant>:rev`` with one ``INCR``; cached reads embed the
counter in their key so an invalidation costs no key enumeration. Every helper
degrades to ``None``/``False`` when Redis is unavailable — callers then read
the database directly.
"""

from typing import Any, Optional

from backend.libs.cache import store as cache_store

_PREFIX = "accounting"
_OVERVIEW_TTL_SECONDS = 900


def revision_key(tenant_id: str) -> str:
    """Key holding the tenant's accounting cache revision counter."""
    return cache_store.key(_PREFIX, tenant_id, "rev")


def overview_key(tenant_id: str, revision: int, days: int) -> str:
    """Cache key for the tenant's overview window."""
    return cache_store.key(_PREFIX, tenant_id, revision, "overview", days)


async def get_revision(tenant_id: str) -> Optional[int]:
    """Return the current revision, seeding it to 1 when absent.

    ``None`` means the cache is unavailable and callers must skip caching.
    """
    revision = await cache_store.get_int(revision_key(tenant_id))
    if revision is not None:
        return revision
    return await cache_store.increment(revision_key(tenant_id))


async def bump_revision(tenant_id: str) -> None:
    """Invalidate every cached accounting read for one tenant (best effort)."""
    await cache_store.increment(revision_key(tenant_id))


async def get_overview(tenant_id: str, days: int) -> Optional[Any]:
    """Read the cached overview payload for a tenant window, if present."""
    revision = await get_revision(tenant_id)
    if revision is None:
        return None
    return await cache_store.get_json(overview_key(tenant_id, revision, days))


async def set_overview(tenant_id: str, days: int, payload: Any) -> None:
    """Store the overview payload under the tenant's current revision."""
    revision = await get_revision(tenant_id)
    if revision is None:
        return
    await cache_store.set_json(
        overview_key(tenant_id, revision, days), payload, _OVERVIEW_TTL_SECONDS
    )
