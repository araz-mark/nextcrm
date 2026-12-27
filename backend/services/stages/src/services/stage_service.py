"""Lead pipeline stage service.

Every tenant owns an ordered list of stages with contiguous 1-based positions.
``new`` and ``won`` are built-in: they can be reordered but never renamed or
deleted. Custom stages are editable, reorderable and deletable. Writes commit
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
from backend.libs.contracts.models.stage import (
    BUILTIN_STAGE_SLUGS,
    STAGE_PUBLIC_COLUMNS,
    serialize_stage,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)

_SLUG_CLEANUP = re.compile(r"[^a-z0-9]+")
_BUILTIN_NAMES: Dict[str, str] = {"new": "New", "won": "Won"}


def _normalize_name(name: str) -> str:
    """Trim, collapse internal whitespace and validate a stage name."""
    cleaned = " ".join(name.split())
    if not cleaned:
        raise ValidationException("Stage name is required")
    if len(cleaned) > 100:
        raise ValidationException("Stage name must be 100 characters or fewer")
    return cleaned


def _slugify(name: str) -> str:
    """Derive a lower_snake_case key from a stage name."""
    slug = _SLUG_CLEANUP.sub("_", name.strip().lower()).strip("_")
    return slug[:90].strip("_") or "stage"


def _raise_unique_violation(exc: psycopg_errors.UniqueViolation) -> None:
    """Translate the two unique constraints on ``lead_stages`` into domain errors."""
    constraint = getattr(exc.diag, "constraint_name", None)
    if constraint == "uq_lead_stages_tenant_name":
        raise BusinessLogicException(
            "A stage with that name already exists",
            error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
        )
    raise BusinessLogicException(
        "A stage with that identifier already exists",
        error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
    )


class StageService:
    """CRUD and ordering for a tenant's lead pipeline stages."""

    async def _load_rows(
        self, cur: Any, tenant_id: str, *, for_update: bool = False
    ) -> List[Dict[str, Any]]:
        lock_clause = " FOR UPDATE" if for_update else ""
        await cur.execute(
            f"""
            SELECT {STAGE_PUBLIC_COLUMNS}
            FROM lead_stages
            WHERE tenant_id = %s
            ORDER BY position ASC, created_at ASC
            {lock_clause}
            """,
            (tenant_id,),
        )
        return list(await cur.fetchall())

    async def _ensure_builtin_stages(
        self,
        conn: Any,
        cur: Any,
        tenant_id: str,
        rows: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Defensively seed New / Won for a tenant that predates the pipeline.

        The migration backfills existing tenants and ``create_tenant`` inserts
        the pair atomically, so this only runs if a tenant was created outside
        both paths.
        """
        existing = {str(row["slug"]) for row in rows}
        missing = [slug for slug in BUILTIN_STAGE_SLUGS if slug not in existing]
        if not missing:
            return rows

        if "new" in missing:
            # New is always the entry stage: make room at position 1.
            await cur.execute(
                "UPDATE lead_stages SET position = position + 1 WHERE tenant_id = %s",
                (tenant_id,),
            )
            await cur.execute(
                """
                INSERT INTO lead_stages (tenant_id, name, slug, position, is_builtin)
                VALUES (%s, %s, 'new', 1, true)
                """,
                (tenant_id, _BUILTIN_NAMES["new"]),
            )
        if "won" in missing:
            await cur.execute(
                """
                INSERT INTO lead_stages (tenant_id, name, slug, position, is_builtin)
                VALUES (
                    %s, %s, 'won',
                    (SELECT COALESCE(MAX(position), 0) + 1 FROM lead_stages WHERE tenant_id = %s),
                    true
                )
                """,
                (tenant_id, _BUILTIN_NAMES["won"], tenant_id),
            )
        return await self._load_rows(cur, tenant_id)

    @staticmethod
    def _find_stage(rows: List[Dict[str, Any]], stage_id: str) -> Optional[Dict[str, Any]]:
        return next((row for row in rows if str(row["id"]) == stage_id), None)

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
                    f'A stage named "{name}" already exists',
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

    @staticmethod
    def _resolve_create_position(
        rows: List[Dict[str, Any]], requested: Optional[int]
    ) -> int:
        total = len(rows)
        if total == 0:
            return 1
        if requested is None:
            # Default keeps New first and Won last: slot in before Won while it
            # is the last stage, otherwise append to the end.
            last = rows[-1]
            if str(last["slug"]) == "won":
                return int(last["position"])
            return total + 1
        return max(1, min(int(requested), total + 1))

    @staticmethod
    async def _shift_positions_from(cur: Any, tenant_id: str, position: int) -> None:
        await cur.execute(
            """
            UPDATE lead_stages
            SET position = position + 1
            WHERE tenant_id = %s AND position >= %s
            """,
            (tenant_id, position),
        )

    @staticmethod
    async def _apply_order(
        cur: Any, tenant_id: str, ordered_rows: List[Mapping[str, Any]]
    ) -> None:
        """Renumber rows to contiguous 1..N positions, touching changed rows only."""
        for index, row in enumerate(ordered_rows, start=1):
            if int(row["position"]) != index:
                await cur.execute(
                    "UPDATE lead_stages SET position = %s WHERE id = %s AND tenant_id = %s",
                    (index, row["id"], tenant_id),
                )

    async def list_stages(self, *, tenant_id: str) -> List[Dict[str, Any]]:
        """Return the tenant's stages ordered by position."""

        async def _query() -> List[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    rows = await self._load_rows(cur, tenant_id)
                    existing = {str(row["slug"]) for row in rows}
                    if all(slug in existing for slug in BUILTIN_STAGE_SLUGS):
                        return rows
                    rows = await self._ensure_builtin_stages(conn, cur, tenant_id, rows)
                await conn.commit()
            return rows

        rows = await with_connection_retry(_query)
        return [serialize_stage(row) for row in rows]

    async def create_stage(
        self, *, tenant_id: str, name: str, position: Optional[int] = None
    ) -> Dict[str, Any]:
        """Create a custom stage and place it at ``position`` (default: before Won)."""
        clean_name = _normalize_name(name)

        try:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    rows = await self._load_rows(cur, tenant_id, for_update=True)
                    rows = await self._ensure_builtin_stages(conn, cur, tenant_id, rows)
                    self._assert_name_free(rows, clean_name)
                    target_position = self._resolve_create_position(rows, position)
                    slug = self._unique_slug(rows, clean_name)
                    await self._shift_positions_from(cur, tenant_id, target_position)
                    await cur.execute(
                        f"""
                        INSERT INTO lead_stages (tenant_id, name, slug, position, is_builtin)
                        VALUES (%s, %s, %s, %s, false)
                        RETURNING {STAGE_PUBLIC_COLUMNS}
                        """,
                        (tenant_id, clean_name, slug, target_position),
                    )
                    row = await cur.fetchone()
                await conn.commit()
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)

        logger.info("Stage created: tenant_id=%s stage_id=%s", tenant_id, row["id"])
        return serialize_stage(row)

    async def update_stage(
        self,
        stage_id: str,
        *,
        tenant_id: str,
        name: Optional[str] = None,
        position: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Rename a custom stage and/or move any stage (built-ins included) to a new order."""
        clean_name = _normalize_name(name) if name is not None else None

        async def _update() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    rows = await self._load_rows(cur, tenant_id, for_update=True)
                    target = self._find_stage(rows, stage_id)
                    if target is None:
                        raise BusinessLogicException(
                            "Stage not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )

                    if bool(target["is_builtin"]) and clean_name is not None:
                        raise BusinessLogicException(
                            "Built-in stages cannot be renamed",
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )

                    if clean_name is not None:
                        self._assert_name_free(rows, clean_name, exclude_id=stage_id)
                        await cur.execute(
                            "UPDATE lead_stages SET name = %s WHERE id = %s AND tenant_id = %s",
                            (clean_name, stage_id, tenant_id),
                        )

                    total = len(rows)
                    current_index = next(
                        index
                        for index, row in enumerate(rows)
                        if str(row["id"]) == stage_id
                    )
                    desired_index = current_index
                    if position is not None:
                        desired_index = max(1, min(int(position), total)) - 1

                    reordered = [row for row in rows if str(row["id"]) != stage_id]
                    reordered.insert(desired_index, target)
                    await self._apply_order(cur, tenant_id, reordered)

                    await cur.execute(
                        f"""
                        SELECT {STAGE_PUBLIC_COLUMNS}
                        FROM lead_stages
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (stage_id, tenant_id),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_update)
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)

        logger.info("Stage updated: tenant_id=%s stage_id=%s", tenant_id, stage_id)
        return serialize_stage(row)

    async def delete_stage(self, stage_id: str, *, tenant_id: str) -> None:
        """Delete a custom stage and close the gap its removal leaves."""
        if not stage_id:
            raise ValidationException("Stage id is required")

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    rows = await self._load_rows(cur, tenant_id, for_update=True)
                    target = self._find_stage(rows, stage_id)
                    if target is None:
                        raise BusinessLogicException(
                            "Stage not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    if bool(target["is_builtin"]):
                        raise BusinessLogicException(
                            "Built-in stages cannot be deleted",
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )
                    await cur.execute(
                        "DELETE FROM lead_stages WHERE id = %s AND tenant_id = %s",
                        (stage_id, tenant_id),
                    )
                    remaining = [row for row in rows if str(row["id"]) != stage_id]
                    await self._apply_order(cur, tenant_id, remaining)
                await conn.commit()

        await with_connection_retry(_delete)
        logger.info("Stage deleted: tenant_id=%s stage_id=%s", tenant_id, stage_id)


_stage_service: Optional[StageService] = None


def get_stage_service() -> StageService:
    """Return the process-wide stage service."""
    global _stage_service
    if _stage_service is None:
        _stage_service = StageService()
    return _stage_service
