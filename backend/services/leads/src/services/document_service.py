"""Lead document service.

Uploads, lists, deletes and signs share links for files attached to a lead
(``lead_documents``). Bytes live in the private Supabase Storage bucket; the
table stores the object path and metadata. Invoice PDFs are attached with an
``invoice_id`` so regenerating the same invoice replaces its previous document
instead of piling up duplicates.

Writes commit here — routers stay thin and never touch the database directly.
"""

import mimetypes
from typing import Any, Dict, List, Mapping, Optional
from uuid import UUID, uuid4

from psycopg import errors as psycopg_errors

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.leads.src.adapters.supabase_document_storage import (
    SupabaseDocumentStorageAdapter,
    build_document_storage_adapter,
)
from backend.services.leads.src.services.lead_service import LeadService

logger = get_logger(__name__)

_MAX_FILE_BYTES = 25 * 1024 * 1024
_FILE_NAME_MAX_LENGTH = 255
_TITLE_MAX_LENGTH = 255
_MIME_MAX_LENGTH = 120
_DOCUMENT_TYPE_VALUES = (
    "document",
    "invoice",
    "quotation",
    "contract",
    "receipt",
    "other",
)

_DOCUMENT_COLUMNS = (
    "d.id, d.lead_id, d.document_type, d.title, d.file_name, d.storage_path, "
    "d.mime_type, d.size_bytes, d.uploaded_by, u.name AS uploaded_by_name, "
    "d.invoice_id, d.created_at, d.updated_at"
)
_DOCUMENT_FROM_SQL = (
    "FROM lead_documents d LEFT JOIN users u ON u.id = d.uploaded_by"
)


def _enum_value(value: Any) -> Any:
    """Return the plain string for enum-typed columns."""
    return value.value if hasattr(value, "value") else value


def _as_uuid(value: Any, label: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationException(f"{label} is required") from exc


def _clean_file_name(raw: Optional[str]) -> str:
    """Keep only the base name and strip characters unsafe for storage keys."""
    name = (raw or "").replace("\\", "/").split("/")[-1].strip()
    name = "".join(
        char for char in name if char.isprintable() and char not in '"<>:|?*'
    )
    if not name:
        raise ValidationException("File name is required")
    if len(name) <= _FILE_NAME_MAX_LENGTH:
        return name
    stem, dot, ext = name.rpartition(".")
    if dot and len(ext) <= 20:
        keep = max(1, _FILE_NAME_MAX_LENGTH - len(ext) - 1)
        return f"{stem[:keep]}.{ext}"
    return name[:_FILE_NAME_MAX_LENGTH]


def _file_extension(file_name: str) -> str:
    if "." not in file_name:
        return ""
    ext = file_name.rsplit(".", 1)[-1].lower()
    cleaned = "".join(char for char in ext if char.isalnum())
    return f".{cleaned[:12]}" if cleaned else ""


def _resolve_mime_type(declared: Optional[str], file_name: str) -> str:
    cleaned = (declared or "").split(";")[0].strip().lower()
    if cleaned and cleaned != "application/octet-stream":
        return cleaned[:_MIME_MAX_LENGTH]
    guessed = mimetypes.guess_type(file_name)[0] or "application/octet-stream"
    return guessed[:_MIME_MAX_LENGTH]


def _clean_title(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    if cleaned == "":
        return None
    if len(cleaned) > _TITLE_MAX_LENGTH:
        raise ValidationException(
            f"Document title must be {_TITLE_MAX_LENGTH} characters or fewer"
        )
    return cleaned


def _validate_document_type(value: Optional[str]) -> str:
    cleaned = str(value or "document").strip().lower()
    if cleaned not in _DOCUMENT_TYPE_VALUES:
        raise ValidationException(
            "Document type must be one of: " + ", ".join(_DOCUMENT_TYPE_VALUES)
        )
    return cleaned


def serialize_document(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a joined ``lead_documents`` row to the public API shape."""
    uploaded_by = row.get("uploaded_by")
    invoice_id = row.get("invoice_id")
    return {
        "id": str(row["id"]),
        "lead_id": str(row["lead_id"]),
        "document_type": _enum_value(row["document_type"]),
        "title": row["title"],
        "file_name": row["file_name"],
        "storage_path": row["storage_path"],
        "mime_type": row["mime_type"],
        "size_bytes": row["size_bytes"],
        "uploaded_by": str(uploaded_by) if uploaded_by else None,
        "uploaded_by_name": row.get("uploaded_by_name"),
        "invoice_id": str(invoice_id) if invoice_id else None,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class LeadDocumentService:
    """Tenant-scoped document storage and metadata for a lead."""

    def __init__(
        self, storage: Optional[SupabaseDocumentStorageAdapter] = None
    ) -> None:
        self._storage = storage

    @property
    def storage(self) -> SupabaseDocumentStorageAdapter:
        if self._storage is None:
            self._storage = build_document_storage_adapter()
        return self._storage

    async def _fetch_document(
        self, cur: Any, tenant_id: str, document_id: str
    ) -> Optional[Mapping[str, Any]]:
        await cur.execute(
            f"""
            SELECT {_DOCUMENT_COLUMNS}
            {_DOCUMENT_FROM_SQL}
            WHERE d.id = %s AND d.tenant_id = %s
            """,
            (document_id, tenant_id),
        )
        return await cur.fetchone()

    async def list_documents(
        self, lead_id: str, *, tenant_id: str
    ) -> Dict[str, Any]:
        """Newest-first documents attached to one lead."""
        clean_lead_id = _as_uuid(lead_id, "Lead id")

        async def _query() -> List[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT 1 FROM leads WHERE id = %s AND tenant_id = %s",
                        (clean_lead_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Lead not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    await cur.execute(
                        f"""
                        SELECT {_DOCUMENT_COLUMNS}
                        {_DOCUMENT_FROM_SQL}
                        WHERE d.tenant_id = %s AND d.lead_id = %s
                        ORDER BY d.created_at DESC, d.id DESC
                        """,
                        (tenant_id, clean_lead_id),
                    )
                    return list(await cur.fetchall())

        rows = await with_connection_retry(_query)
        return {"items": [serialize_document(row) for row in rows]}

    async def upload_document(
        self,
        lead_id: str,
        *,
        tenant_id: str,
        actor_id: Optional[str],
        filename: Optional[str],
        content_type: Optional[str],
        data: bytes,
        document_type: str = "document",
        title: Optional[str] = None,
        invoice_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Store a document (or replace the invoice PDF for ``invoice_id``)."""
        clean_lead_id = _as_uuid(lead_id, "Lead id")
        clean_invoice_id = (
            _as_uuid(invoice_id, "Invoice id") if invoice_id else None
        )
        clean_name = _clean_file_name(filename)
        if not data:
            raise ValidationException("File is empty")
        if len(data) > _MAX_FILE_BYTES:
            raise ValidationException("File exceeds the 25 MB limit")
        clean_type = _validate_document_type(document_type)
        clean_title = _clean_title(title)
        mime_type = _resolve_mime_type(content_type, clean_name)
        actor = str(actor_id) if actor_id else None

        storage = self.storage
        suffix = _file_extension(clean_name)
        storage_path = (
            f"leads/{tenant_id}/{clean_lead_id}/{uuid4().hex}{suffix}"
        )
        await storage.upload(storage_path, data, mime_type)

        async def _persist() -> tuple:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM leads WHERE id = %s AND tenant_id = %s "
                        "FOR UPDATE",
                        (clean_lead_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Lead not found",
                            error_code=ErrorCode.RESOURCE_NOT_FOUND,
                        )

                    invoice_number: Optional[str] = None
                    if clean_invoice_id is not None:
                        await cur.execute(
                            "SELECT invoice_number, lead_id FROM invoices "
                            "WHERE id = %s AND tenant_id = %s",
                            (clean_invoice_id, tenant_id),
                        )
                        invoice_row = await cur.fetchone()
                        if (
                            invoice_row is None
                            or str(invoice_row["lead_id"] or "") != clean_lead_id
                        ):
                            raise ValidationException(
                                "Invoice not found for this lead"
                            )
                        invoice_number = invoice_row["invoice_number"]

                    existing: Optional[Mapping[str, Any]] = None
                    if clean_invoice_id is not None:
                        await cur.execute(
                            "SELECT id, storage_path FROM lead_documents "
                            "WHERE tenant_id = %s AND lead_id = %s "
                            "AND invoice_id = %s FOR UPDATE",
                            (tenant_id, clean_lead_id, clean_invoice_id),
                        )
                        existing = await cur.fetchone()

                    event_payload: Dict[str, Any] = {
                        "file_name": clean_name,
                        "document_type": clean_type,
                    }
                    if clean_invoice_id is not None:
                        event_payload["invoice_id"] = clean_invoice_id
                        event_payload["invoice_number"] = invoice_number

                    previous_path: Optional[str] = None
                    if existing is not None:
                        document_id = existing["id"]
                        previous_path = existing["storage_path"]
                        await cur.execute(
                            """
                            UPDATE lead_documents
                            SET document_type = %s::leaddocumenttype,
                                title = %s,
                                file_name = %s,
                                storage_path = %s,
                                mime_type = %s,
                                size_bytes = %s,
                                uploaded_by = %s,
                                updated_at = now()
                            WHERE id = %s AND tenant_id = %s
                            """,
                            (
                                clean_type,
                                clean_title,
                                clean_name,
                                storage_path,
                                mime_type,
                                len(data),
                                actor,
                                document_id,
                                tenant_id,
                            ),
                        )
                        event_payload["document_id"] = str(document_id)
                        description = (
                            f"Invoice PDF updated: {clean_name}"
                            if clean_type == "invoice"
                            else f"Document updated: {clean_name}"
                        )
                        await LeadService._insert_event(  # noqa: SLF001 - same service package
                            cur,
                            tenant_id,
                            clean_lead_id,
                            "document.updated",
                            event_source="crm",
                            actor_id=actor,
                            description=description,
                            payload=event_payload,
                        )
                    else:
                        await cur.execute(
                            """
                            INSERT INTO lead_documents (
                                tenant_id, lead_id, document_type, title,
                                file_name, storage_path, mime_type, size_bytes,
                                uploaded_by, invoice_id
                            )
                            VALUES (
                                %s, %s, %s::leaddocumenttype, %s, %s, %s,
                                %s, %s, %s, %s
                            )
                            RETURNING id
                            """,
                            (
                                tenant_id,
                                clean_lead_id,
                                clean_type,
                                clean_title,
                                clean_name,
                                storage_path,
                                mime_type,
                                len(data),
                                actor,
                                clean_invoice_id,
                            ),
                        )
                        inserted = await cur.fetchone()
                        document_id = inserted["id"]
                        event_payload["document_id"] = str(document_id)
                        description = (
                            f"Invoice PDF saved: {clean_name}"
                            if clean_type == "invoice"
                            else f"Document uploaded: {clean_name}"
                        )
                        await LeadService._insert_event(  # noqa: SLF001 - same service package
                            cur,
                            tenant_id,
                            clean_lead_id,
                            "document.uploaded",
                            event_source="crm",
                            actor_id=actor,
                            description=description,
                            payload=event_payload,
                        )

                    row = await self._fetch_document(
                        cur, tenant_id, str(document_id)
                    )
                await conn.commit()
            return row, previous_path

        try:
            row, previous_path = await with_connection_retry(_persist)
        except psycopg_errors.ForeignKeyViolation as exc:
            await storage.delete(storage_path)
            raise ValidationException(
                "Document references a lead, invoice or user that no longer exists"
            ) from exc
        except psycopg_errors.CheckViolation as exc:
            await storage.delete(storage_path)
            raise ValidationException(
                "Document data violates a database constraint"
            ) from exc
        except Exception:
            await storage.delete(storage_path)
            raise

        if not row:
            raise BusinessLogicException(
                "Document not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        if previous_path and previous_path != storage_path:
            await storage.delete(previous_path)

        logger.info(
            "Lead document saved: tenant_id=%s lead_id=%s document_id=%s type=%s",
            tenant_id,
            clean_lead_id,
            row["id"],
            clean_type,
        )
        return serialize_document(row)

    async def delete_document(
        self,
        lead_id: str,
        document_id: str,
        *,
        tenant_id: str,
        actor_id: Optional[str],
    ) -> Dict[str, Any]:
        """Delete the document row and best-effort remove its stored object."""
        clean_lead_id = _as_uuid(lead_id, "Lead id")
        clean_document_id = _as_uuid(document_id, "Document id")
        actor = str(actor_id) if actor_id else None

        async def _delete() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id, document_type, file_name, storage_path "
                        "FROM lead_documents WHERE id = %s AND lead_id = %s "
                        "AND tenant_id = %s FOR UPDATE",
                        (clean_document_id, clean_lead_id, tenant_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise BusinessLogicException(
                            "Document not found",
                            error_code=ErrorCode.RESOURCE_NOT_FOUND,
                        )
                    await cur.execute(
                        "DELETE FROM lead_documents WHERE id = %s "
                        "AND tenant_id = %s",
                        (clean_document_id, tenant_id),
                    )
                    await LeadService._insert_event(  # noqa: SLF001 - same service package
                        cur,
                        tenant_id,
                        clean_lead_id,
                        "document.deleted",
                        event_source="crm",
                        actor_id=actor,
                        description=f"Document removed: {row['file_name']}",
                        payload={
                            "document_id": str(row["id"]),
                            "file_name": row["file_name"],
                            "document_type": _enum_value(row["document_type"]),
                        },
                    )
                await conn.commit()
            return row

        row = await with_connection_retry(_delete)
        await self.storage.delete(row["storage_path"])
        logger.info(
            "Lead document deleted: tenant_id=%s lead_id=%s document_id=%s",
            tenant_id,
            clean_lead_id,
            clean_document_id,
        )
        return {"message": "Document deleted", "document_id": clean_document_id}

    async def get_document_link(
        self,
        lead_id: str,
        document_id: str,
        *,
        tenant_id: str,
        expires_in: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Create a short-lived signed URL for sharing or opening a document."""
        clean_lead_id = _as_uuid(lead_id, "Lead id")
        clean_document_id = _as_uuid(document_id, "Document id")

        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {_DOCUMENT_COLUMNS}
                        {_DOCUMENT_FROM_SQL}
                        WHERE d.id = %s AND d.lead_id = %s
                          AND d.tenant_id = %s
                        """,
                        (clean_document_id, clean_lead_id, tenant_id),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_query)
        if row is None:
            raise BusinessLogicException(
                "Document not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

        url = await self.storage.create_signed_url(
            row["storage_path"], expires_in
        )
        ttl = int(expires_in or self.storage.default_expiry_seconds)
        return {
            "url": url,
            "expires_in": ttl,
            "file_name": row["file_name"],
            "mime_type": row["mime_type"],
        }


_document_service: Optional[LeadDocumentService] = None


def get_document_service() -> LeadDocumentService:
    """Return the process-wide lead document service."""
    global _document_service
    if _document_service is None:
        _document_service = LeadDocumentService()
    return _document_service
