"""Lead source service.

Every tenant owns a list of lead sources (Google, Facebook, ...) that record
where a lead came from. Sources are fully editable and deletable; their slug
is generated once at create and stays stable across renames. Writes commit
here — routers stay thin and never touch the database directly.
"""

import re
from typing import Any, Dict, List, Mapping, Optional

from psycopg import errors as psycopg_errors

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.source import (
    SOURCE_PUBLIC_COLUMNS,
    serialize_source,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)

_SLUG_CLEANUP = re.compile(r"[^a-z0-9]+")


def _normalize_name(name: str) -> str:
    """Trim, collapse internal whitespace and validate a source name."""
    cleaned = " ".join(name.split())
    if not cleaned:
        raise ValidationException("Source name is required")
    if len(cleaned) > 100:
        raise ValidationException("Source name must be 100 characters or fewer")
    return cleaned


def _slugify(name: str) -> str:
    """Derive a lower_snake_case key from a source name."""
    slug = _SLUG_CLEANUP.sub("_", name.strip().lower()).strip("_")
    return slug[:90].strip("_") or "source"


def _raise_unique_violation(exc: psycopg_errors.UniqueViolation) -> None:
    """Translate the two unique constraints on ``lead_sources`` into domain errors."""
    constraint = getattr(exc.diag, "constraint_name", None)
    if constraint == "uq_lead_sources_tenant_name":
        raise BusinessLogicException(
            "A source with that name already exists",
            error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
        )
    raise BusinessLogicException(
        "A source with that identifier already exists",
        error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
    )


class SourceService:
    """CRUD for a tenant's lead sources."""

    async def _load_rows(
        self, cur: Any, tenant_id: str, *, for_update: bool = False
    ) -> List[Dict[str, Any]]:
        lock_clause = " FOR UPDATE" if for_update else ""
        await cur.execute(
            f"""
            SELECT {SOURCE_PUBLIC_COLUMNS}
            FROM lead_sources
            WHERE tenant_id = %s
            ORDER BY lower(name) ASC, created_at ASC
            {lock_clause}
            """,
            (tenant_id,),
        )
        return list(await cur.fetchall())

    @staticmethod
    def _find_source(rows: List[Dict[str, Any]], source_id: str) -> Optional[Dict[str, Any]]:
        return next((row for row in rows if str(row["id"]) == source_id), None)

    @staticmethod
    def _assert_name_free(
        rows: List[Dict[str, Any]], name: str, *, exclude_id: Optional[str] = None
    ) -> None:
        wanted = name.casefold()
        for row in rows:
            if exclude_id is not None and str(row["id"]) == exclude_id:
                continue
            if str(row["name"]).casefold() == wanted:
                raise BusinessLogicException(
                    f'A source named "{name}" already exists',
                    error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
                )

    @staticmethod
    def _unique_slug(rows: List[Dict[str, Any]], name: str) -> str:
        base = _slugify(name)
        taken = {str(row["slug"]) for row in rows}
        if base not in taken:
            return base
        suffix = 2
        while f"{base}_{suffix}" in taken:
            suffix += 1
        return f"{base}_{suffix}"

    async def list_sources(self, *, tenant_id: str) -> List[Dict[str, Any]]:
        """Return the tenant's sources ordered alphabetically by name."""

        async def _query() -> List[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    return await self._load_rows(cur, tenant_id)

        rows = await with_connection_retry(_query)
        return [serialize_source(row) for row in rows]

    async def create_source(self, *, tenant_id: str, name: str) -> Dict[str, Any]:
        """Create a source for the tenant."""
        clean_name = _normalize_name(name)

        async def _create() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    rows = await self._load_rows(cur, tenant_id, for_update=True)
                    self._assert_name_free(rows, clean_name)
                    slug = self._unique_slug(rows, clean_name)
                    await cur.execute(
                        f"""
                        INSERT INTO lead_sources (tenant_id, name, slug)
                        VALUES (%s, %s, %s)
                        RETURNING {SOURCE_PUBLIC_COLUMNS}
                        """,
                        (tenant_id, clean_name, slug),
                    )
                    created = await cur.fetchone()
                await conn.commit()
            return created

        try:
            row = await with_connection_retry(_create)
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)

        logger.info("Source created: tenant_id=%s source_id=%s", tenant_id, row["id"])
        return serialize_source(row)

    async def update_source(
        self, source_id: str, *, tenant_id: str, name: Optional[str] = None
    ) -> Dict[str, Any]:
        """Rename a source; its slug stays stable."""
        clean_name = _normalize_name(name) if name is not None else None

        async def _update() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    rows = await self._load_rows(cur, tenant_id, for_update=True)
                    target = self._find_source(rows, source_id)
                    if target is None:
                        raise BusinessLogicException(
                            "Source not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )

                    if clean_name is not None:
                        self._assert_name_free(rows, clean_name, exclude_id=source_id)
                        await cur.execute(
                            "UPDATE lead_sources SET name = %s WHERE id = %s AND tenant_id = %s",
                            (clean_name, source_id, tenant_id),
                        )

                    await cur.execute(
                        f"""
                        SELECT {SOURCE_PUBLIC_COLUMNS}
                        FROM lead_sources
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (source_id, tenant_id),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_update)
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)

        logger.info("Source updated: tenant_id=%s source_id=%s", tenant_id, source_id)
        return serialize_source(row)

    async def delete_source(self, source_id: str, *, tenant_id: str) -> None:
        """Delete a source from the tenant's list."""
        if not source_id:
            raise ValidationException("Source id is required")

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    rows = await self._load_rows(cur, tenant_id, for_update=True)
                    target = self._find_source(rows, source_id)
                    if target is None:
                        raise BusinessLogicException(
                            "Source not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    await cur.execute(
                        "DELETE FROM lead_sources WHERE id = %s AND tenant_id = %s",
                        (source_id, tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_delete)
        logger.info("Source deleted: tenant_id=%s source_id=%s", tenant_id, source_id)


_source_service: Optional[SourceService] = None


def get_source_service() -> SourceService:
    """Return the process-wide source service."""
    global _source_service
    if _source_service is None:
        _source_service = SourceService()
    return _source_service
