"""Accounting master data: chart of accounts, money accounts and contacts.

Every tenant owns its own chart of accounts, receiving/payment modes
(``financial_accounts``) and customer/vendor directory. Creating a money
account lazily creates the asset ledger account that backs it, so the journal
can post receipts and payments straight to the channel the money moved
through.
"""

from typing import Any, Dict, List, Mapping, Optional
from uuid import UUID

from psycopg import errors as psycopg_errors

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.accounting import (
    ACCOUNT_TYPES,
    CONTACT_COLUMNS,
    CONTACT_TYPES,
    DEFAULT_CURRENCY,
    FINANCIAL_ACCOUNT_COLUMNS,
    FINANCIAL_ACCOUNT_KINDS,
    LEDGER_ACCOUNT_COLUMNS,
    SUPPORTED_CURRENCIES,
    serialize_contact,
    serialize_financial_account,
    serialize_ledger_account,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.accounting.src.services.cache import bump_revision
from backend.services.accounting.src.services.helpers import (
    normalize_text,
    optional_uuid,
)
from backend.services.accounting.src.services.journal import (
    ensure_system_accounts,
)

logger = get_logger(__name__)

_KIND_LABELS = {
    "cash": "Cash",
    "bank": "Bank",
    "mobile_wallet": "Mobile wallet",
    "card": "Card",
    "other": "Other",
}


def _parse_bool(value: Any, label: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    raise ValidationException(f"{label} must be true or false")


def _parse_choice(value: Any, label: str, choices: tuple, *, default: Optional[str] = None) -> str:
    if value is None or value == "":
        if default is not None:
            return default
        raise ValidationException(f"{label} is required")
    cleaned = str(value).strip().lower()
    if cleaned not in choices:
        raise ValidationException(f"{label} must be one of: " + ", ".join(choices))
    return cleaned


def _parse_currency(value: Any) -> str:
    currency = str(value).strip().upper() if value else DEFAULT_CURRENCY
    if currency not in SUPPORTED_CURRENCIES:
        raise ValidationException(
            "Currency must be one of: " + ", ".join(SUPPORTED_CURRENCIES)
        )
    return currency


class MasterDataService:
    """CRUD for the accounting reference tables."""

    # ------------------------------------------------------------------
    # Ledger accounts (chart of accounts)
    # ------------------------------------------------------------------

    async def list_ledger_accounts(
        self,
        *,
        tenant_id: str,
        account_type: Optional[str] = None,
        include_inactive: bool = False,
    ) -> Dict[str, Any]:
        """Return the tenant's chart of accounts with lifetime balances."""
        filters = ["la.tenant_id = %s"]
        params: List[Any] = [tenant_id]
        if not include_inactive:
            filters.append("la.is_active = true")
        if account_type:
            parsed_type = _parse_choice(account_type, "Account type", ACCOUNT_TYPES)
            filters.append("la.account_type::text = %s")
            params.append(parsed_type)
        where_sql = " AND ".join(filters)

        async def _query() -> List[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await ensure_system_accounts(cur, tenant_id)
                    await cur.execute(
                        f"""
                        SELECT la.id, la.tenant_id, la.code, la.name,
                               la.account_type::text AS account_type,
                               la.account_subtype, la.system_key, la.description,
                               la.is_active, la.created_at, la.updated_at,
                               COALESCE(SUM(jl.debit), 0) AS debit_total,
                               COALESCE(SUM(jl.credit), 0) AS credit_total,
                               CASE
                                   WHEN la.account_type IN ('liability', 'equity', 'income')
                                       THEN COALESCE(SUM(jl.credit - jl.debit), 0)
                                   ELSE COALESCE(SUM(jl.debit - jl.credit), 0)
                               END AS balance
                        FROM ledger_accounts la
                        LEFT JOIN journal_lines jl
                               ON jl.ledger_account_id = la.id
                              AND jl.tenant_id = la.tenant_id
                        WHERE {where_sql}
                        GROUP BY la.id
                        ORDER BY la.code ASC, la.name ASC
                        """,
                        params,
                    )
                    rows = list(await cur.fetchall())
                await conn.commit()
            return rows

        rows = await with_connection_retry(_query)
        return {"items": [serialize_ledger_account(row) for row in rows]}

    async def create_ledger_account(
        self, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Add a manual ledger account to the tenant's chart."""
        code = normalize_text(payload.get("code"), "Account code", max_length=20, required=True)
        name = normalize_text(payload.get("name"), "Account name", max_length=120, required=True)
        account_type = _parse_choice(
            payload.get("account_type"), "Account type", ACCOUNT_TYPES
        )
        account_subtype = (
            normalize_text(payload.get("account_subtype"), "Account subtype", max_length=40)
            or "general"
        )
        description = normalize_text(payload.get("description"), "Description", max_length=2000)
        is_active = True if payload.get("is_active") is None else _parse_bool(
            payload.get("is_active"), "Active flag"
        )

        async def _create() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await ensure_system_accounts(cur, tenant_id)
                    await cur.execute(
                        f"""
                        INSERT INTO ledger_accounts (
                            tenant_id, code, name, account_type, account_subtype,
                            system_key, description, is_active
                        )
                        VALUES (%s, %s, %s, %s::ledgeraccounttype, %s, NULL, %s, %s)
                        RETURNING {LEDGER_ACCOUNT_COLUMNS}
                        """,
                        (
                            tenant_id,
                            code,
                            name,
                            account_type,
                            account_subtype,
                            description,
                            is_active,
                        ),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_create)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                f"A ledger account with code '{code}' already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )
        await bump_revision(tenant_id)
        return serialize_ledger_account(row)

    async def update_ledger_account(
        self,
        ledger_account_id: str,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Patch the editable fields of one ledger account."""
        await self._assert_ledger_account(ledger_account_id, tenant_id)

        assignments: List[str] = []
        params: List[Any] = []
        if "name" in payload:
            name = normalize_text(
                payload.get("name"), "Account name", max_length=120, required=True
            )
            assignments.append("name = %s")
            params.append(name)
        if "account_subtype" in payload:
            assignments.append("account_subtype = %s")
            params.append(
                normalize_text(payload.get("account_subtype"), "Account subtype", max_length=40)
                or "general"
            )
        if "description" in payload:
            assignments.append("description = %s")
            params.append(
                normalize_text(payload.get("description"), "Description", max_length=2000)
            )
        if "is_active" in payload:
            assignments.append("is_active = %s")
            params.append(_parse_bool(payload.get("is_active"), "Active flag"))

        async def _update() -> Optional[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    if assignments:
                        await cur.execute(
                            f"""
                            UPDATE ledger_accounts SET {", ".join(assignments)}
                            WHERE id = %s AND tenant_id = %s
                            RETURNING {LEDGER_ACCOUNT_COLUMNS}
                            """,
                            (*params, ledger_account_id, tenant_id),
                        )
                        row = await cur.fetchone()
                    else:
                        await cur.execute(
                            f"""
                            SELECT {LEDGER_ACCOUNT_COLUMNS}
                            FROM ledger_accounts
                            WHERE id = %s AND tenant_id = %s
                            """,
                            (ledger_account_id, tenant_id),
                        )
                        row = await cur.fetchone()
                await conn.commit()
            return row

        row = await with_connection_retry(_update)
        if row is None:
            raise BusinessLogicException(
                "Ledger account not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        await bump_revision(tenant_id)
        return serialize_ledger_account(row)

    @staticmethod
    async def _assert_ledger_account(ledger_account_id: str, tenant_id: str) -> None:
        try:
            UUID(str(ledger_account_id))
        except (ValueError, AttributeError, TypeError):
            raise ValidationException("Ledger account id is invalid")

        async def _check() -> bool:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM ledger_accounts WHERE id = %s AND tenant_id = %s",
                        (ledger_account_id, tenant_id),
                    )
                    return await cur.fetchone() is not None

        if not await with_connection_retry(_check):
            raise BusinessLogicException(
                "Ledger account not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

    # ------------------------------------------------------------------
    # Money accounts (receiving / payment modes)
    # ------------------------------------------------------------------

    @staticmethod
    async def _financial_accounts_query(
        cur: Any,
        tenant_id: str,
        *,
        include_inactive: bool,
        financial_account_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        filters = ["fa.tenant_id = %s"]
        params: List[Any] = [tenant_id]
        if not include_inactive:
            filters.append("fa.is_active = true")
        if financial_account_id:
            filters.append("fa.id = %s")
            params.append(financial_account_id)
        where_sql = " AND ".join(filters)
        await cur.execute(
            f"""
            SELECT fa.id, fa.tenant_id, fa.name, fa.kind::text AS kind,
                   fa.provider, fa.account_number, fa.currency,
                   fa.ledger_account_id, fa.is_active, fa.notes,
                   fa.created_at, fa.updated_at,
                   la.code AS ledger_account_code,
                   CASE
                       WHEN la.account_type IN ('liability', 'equity', 'income')
                           THEN COALESCE(SUM(jl.credit - jl.debit), 0)
                       ELSE COALESCE(SUM(jl.debit - jl.credit), 0)
                   END AS balance
            FROM financial_accounts fa
            JOIN ledger_accounts la
              ON la.id = fa.ledger_account_id
             AND la.tenant_id = fa.tenant_id
            LEFT JOIN journal_lines jl
                   ON jl.ledger_account_id = fa.ledger_account_id
                  AND jl.tenant_id = fa.tenant_id
            WHERE {where_sql}
            GROUP BY fa.id, la.code, la.account_type
            ORDER BY fa.is_active DESC, lower(fa.name) ASC, fa.id ASC
            """,
            params,
        )
        return list(await cur.fetchall())

    async def list_financial_accounts(
        self, *, tenant_id: str, include_inactive: bool = False
    ) -> Dict[str, Any]:
        """Return the tenant's bank/cash/wallet accounts with their balances."""

        async def _query() -> List[Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    return await self._financial_accounts_query(
                        cur, tenant_id, include_inactive=include_inactive
                    )

        rows = await with_connection_retry(_query)
        return {"items": [serialize_financial_account(row) for row in rows]}

    async def create_financial_account(
        self, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Create a money account and its backing asset ledger account."""
        name = normalize_text(payload.get("name"), "Account name", max_length=120, required=True)
        kind = _parse_choice(
            payload.get("kind"), "Account kind", FINANCIAL_ACCOUNT_KINDS, default="bank"
        )
        provider = normalize_text(payload.get("provider"), "Provider", max_length=120)
        account_number = normalize_text(
            payload.get("account_number"), "Account number", max_length=60
        )
        currency = _parse_currency(payload.get("currency"))
        notes = normalize_text(payload.get("notes"), "Notes", max_length=2000)
        is_active = True if payload.get("is_active") is None else _parse_bool(
            payload.get("is_active"), "Active flag"
        )

        async def _create() -> str:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await ensure_system_accounts(cur, tenant_id)
                    await cur.execute(
                        """
                        SELECT COALESCE(MAX(CAST(code AS INTEGER)), 1000) + 10 AS next_code
                        FROM ledger_accounts
                        WHERE tenant_id = %s AND code ~ '^10[0-9]{2}$'
                        """,
                        (tenant_id,),
                    )
                    code_row = await cur.fetchone()
                    ledger_code = f"{int(code_row['next_code']):04d}"
                    label = _KIND_LABELS.get(kind, "Money")
                    description = f"{label} account" + (f" · {provider}" if provider else "")
                    await cur.execute(
                        """
                        INSERT INTO ledger_accounts (
                            tenant_id, code, name, account_type, account_subtype,
                            system_key, description, is_active
                        )
                        VALUES (%s, %s, %s, 'asset'::ledgeraccounttype, %s, NULL, %s, %s)
                        RETURNING id
                        """,
                        (
                            tenant_id,
                            ledger_code,
                            name[:120],
                            kind,
                            description[:2000],
                            is_active,
                        ),
                    )
                    ledger_row = await cur.fetchone()
                    await cur.execute(
                        f"""
                        INSERT INTO financial_accounts (
                            tenant_id, name, kind, provider, account_number,
                            currency, ledger_account_id, is_active, notes
                        )
                        VALUES (%s, %s, %s::financialaccountkind, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            tenant_id,
                            name,
                            kind,
                            provider,
                            account_number,
                            currency,
                            ledger_row["id"],
                            is_active,
                            notes,
                        ),
                    )
                    created = await cur.fetchone()
                await conn.commit()
            return str(created["id"])

        try:
            created_id = await with_connection_retry(_create)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                f"A money account named '{name}' already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )
        await bump_revision(tenant_id)
        return await self.get_financial_account(created_id, tenant_id=tenant_id)

    async def get_financial_account(
        self, financial_account_id: str, *, tenant_id: str
    ) -> Dict[str, Any]:
        """Return one money account with its ledger balance."""

        async def _query() -> Optional[Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    rows = await self._financial_accounts_query(
                        cur,
                        tenant_id,
                        include_inactive=True,
                        financial_account_id=financial_account_id,
                    )
                    return rows[0] if rows else None

        row = await with_connection_retry(_query)
        if row is None:
            raise BusinessLogicException(
                "Money account not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return serialize_financial_account(row)

    async def update_financial_account(
        self,
        financial_account_id: str,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Patch a money account; renaming keeps its ledger account label in sync."""
        assignments: List[str] = []
        params: List[Any] = []
        ledger_name: Optional[str] = None
        if "name" in payload:
            name = normalize_text(
                payload.get("name"), "Account name", max_length=120, required=True
            )
            assignments.append("name = %s")
            params.append(name)
            ledger_name = name
        if "kind" in payload:
            assignments.append("kind = %s::financialaccountkind")
            params.append(
                _parse_choice(payload.get("kind"), "Account kind", FINANCIAL_ACCOUNT_KINDS)
            )
        if "provider" in payload:
            assignments.append("provider = %s")
            params.append(normalize_text(payload.get("provider"), "Provider", max_length=120))
        if "account_number" in payload:
            assignments.append("account_number = %s")
            params.append(
                normalize_text(
                    payload.get("account_number"), "Account number", max_length=60
                )
            )
        if "currency" in payload:
            assignments.append("currency = %s")
            params.append(_parse_currency(payload.get("currency")))
        if "notes" in payload:
            assignments.append("notes = %s")
            params.append(normalize_text(payload.get("notes"), "Notes", max_length=2000))
        if "is_active" in payload:
            assignments.append("is_active = %s")
            params.append(_parse_bool(payload.get("is_active"), "Active flag"))

        async def _update() -> Optional[str]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id, ledger_account_id FROM financial_accounts "
                        "WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (financial_account_id, tenant_id),
                    )
                    existing = await cur.fetchone()
                    if existing is None:
                        return None
                    if assignments:
                        await cur.execute(
                            f"""
                            UPDATE financial_accounts SET {", ".join(assignments)}
                            WHERE id = %s AND tenant_id = %s
                            """,
                            (*params, financial_account_id, tenant_id),
                        )
                    if ledger_name is not None:
                        await cur.execute(
                            "UPDATE ledger_accounts SET name = %s "
                            "WHERE id = %s AND tenant_id = %s",
                            (ledger_name[:120], existing["ledger_account_id"], tenant_id),
                        )
                await conn.commit()
            return financial_account_id

        try:
            updated_id = await with_connection_retry(_update)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                "A money account with that name already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )
        if updated_id is None:
            raise BusinessLogicException(
                "Money account not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        await bump_revision(tenant_id)
        return await self.get_financial_account(updated_id, tenant_id=tenant_id)

    async def delete_financial_account(
        self, financial_account_id: str, *, tenant_id: str
    ) -> None:
        """Delete an unused money account; accounts with history must be deactivated."""

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id, ledger_account_id FROM financial_accounts "
                        "WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (financial_account_id, tenant_id),
                    )
                    existing = await cur.fetchone()
                    if existing is None:
                        raise BusinessLogicException(
                            "Money account not found",
                            error_code=ErrorCode.RESOURCE_NOT_FOUND,
                        )
                    await cur.execute(
                        "SELECT COUNT(*) AS total FROM accounting_payments "
                        "WHERE tenant_id = %s AND financial_account_id = %s",
                        (tenant_id, financial_account_id),
                    )
                    payments = int((await cur.fetchone())["total"])
                    await cur.execute(
                        "SELECT COUNT(*) AS total FROM journal_lines "
                        "WHERE tenant_id = %s AND ledger_account_id = %s",
                        (tenant_id, existing["ledger_account_id"]),
                    )
                    lines = int((await cur.fetchone())["total"])
                    if payments > 0 or lines > 0:
                        raise BusinessLogicException(
                            "This money account has recorded transactions. "
                            "Deactivate it instead of deleting.",
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )
                    await cur.execute(
                        "DELETE FROM financial_accounts WHERE id = %s AND tenant_id = %s",
                        (financial_account_id, tenant_id),
                    )
                    await cur.execute(
                        "DELETE FROM ledger_accounts WHERE id = %s AND tenant_id = %s",
                        (existing["ledger_account_id"], tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_delete)
        await bump_revision(tenant_id)

    # ------------------------------------------------------------------
    # Contacts (customers / vendors)
    # ------------------------------------------------------------------

    async def list_contacts(
        self,
        *,
        tenant_id: str,
        contact_type: Optional[str] = None,
        q: Optional[str] = None,
        include_inactive: bool = False,
    ) -> Dict[str, Any]:
        """Return the tenant's accounting contacts."""
        filters = ["tenant_id = %s"]
        params: List[Any] = [tenant_id]
        if not include_inactive:
            filters.append("is_active = true")
        if contact_type:
            parsed = _parse_choice(contact_type, "Contact type", CONTACT_TYPES)
            filters.append("(contact_type::text = %s OR contact_type = 'both'::contacttype)")
            params.append(parsed)
        term = (q or "").strip()
        if term:
            pattern = f"%{term}%"
            filters.append("(name ILIKE %s OR email ILIKE %s OR phone ILIKE %s)")
            params.extend([pattern, pattern, pattern])
        where_sql = " AND ".join(filters)

        async def _query() -> List[Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {CONTACT_COLUMNS}
                        FROM accounting_contacts
                        WHERE {where_sql}
                        ORDER BY lower(name) ASC, id ASC
                        """,
                        params,
                    )
                    return list(await cur.fetchall())

        rows = await with_connection_retry(_query)
        return {"items": [serialize_contact(row) for row in rows]}

    async def create_contact(
        self, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Create a customer/vendor contact."""
        name = normalize_text(payload.get("name"), "Contact name", max_length=200, required=True)
        contact_type = _parse_choice(
            payload.get("contact_type"),
            "Contact type",
            CONTACT_TYPES,
            default="customer",
        )
        email = normalize_text(payload.get("email"), "Email", max_length=255)
        phone = normalize_text(payload.get("phone"), "Phone", max_length=50)
        address = normalize_text(payload.get("address"), "Address", max_length=2000)
        notes = normalize_text(payload.get("notes"), "Notes", max_length=2000)
        is_active = True if payload.get("is_active") is None else _parse_bool(
            payload.get("is_active"), "Active flag"
        )

        async def _create() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        INSERT INTO accounting_contacts (
                            tenant_id, name, contact_type, email, phone,
                            address, notes, is_active
                        )
                        VALUES (%s, %s, %s::contacttype, %s, %s, %s, %s, %s)
                        RETURNING {CONTACT_COLUMNS}
                        """,
                        (
                            tenant_id,
                            name,
                            contact_type,
                            email,
                            phone,
                            address,
                            notes,
                            is_active,
                        ),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_create)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                f"A contact named '{name}' already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )
        await bump_revision(tenant_id)
        return serialize_contact(row)

    async def update_contact(
        self, contact_id: str, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Patch a contact."""
        assignments: List[str] = []
        params: List[Any] = []
        if "name" in payload:
            assignments.append("name = %s")
            params.append(
                normalize_text(payload.get("name"), "Contact name", max_length=200, required=True)
            )
        if "contact_type" in payload:
            assignments.append("contact_type = %s::contacttype")
            params.append(_parse_choice(payload.get("contact_type"), "Contact type", CONTACT_TYPES))
        if "email" in payload:
            assignments.append("email = %s")
            params.append(normalize_text(payload.get("email"), "Email", max_length=255))
        if "phone" in payload:
            assignments.append("phone = %s")
            params.append(normalize_text(payload.get("phone"), "Phone", max_length=50))
        if "address" in payload:
            assignments.append("address = %s")
            params.append(normalize_text(payload.get("address"), "Address", max_length=2000))
        if "notes" in payload:
            assignments.append("notes = %s")
            params.append(normalize_text(payload.get("notes"), "Notes", max_length=2000))
        if "is_active" in payload:
            assignments.append("is_active = %s")
            params.append(_parse_bool(payload.get("is_active"), "Active flag"))

        async def _update() -> Optional[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    if assignments:
                        await cur.execute(
                            f"""
                            UPDATE accounting_contacts SET {", ".join(assignments)}
                            WHERE id = %s AND tenant_id = %s
                            RETURNING {CONTACT_COLUMNS}
                            """,
                            (*params, contact_id, tenant_id),
                        )
                        row = await cur.fetchone()
                    else:
                        await cur.execute(
                            f"""
                            SELECT {CONTACT_COLUMNS} FROM accounting_contacts
                            WHERE id = %s AND tenant_id = %s
                            """,
                            (contact_id, tenant_id),
                        )
                        row = await cur.fetchone()
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_update)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                "A contact with that name already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )
        if row is None:
            raise BusinessLogicException(
                "Contact not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        await bump_revision(tenant_id)
        return serialize_contact(row)

    async def delete_contact(self, contact_id: str, *, tenant_id: str) -> None:
        """Delete an unused contact; contacts with documents must be deactivated."""

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM accounting_contacts WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (contact_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Contact not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    await cur.execute(
                        """
                        SELECT
                            (SELECT COUNT(*) FROM vendor_bills
                              WHERE tenant_id = %s AND vendor_id = %s) AS bills,
                            (SELECT COUNT(*) FROM accounting_payments
                              WHERE tenant_id = %s AND contact_id = %s) AS payments,
                            (SELECT COUNT(*) FROM journal_lines
                              WHERE tenant_id = %s AND contact_id = %s) AS lines
                        """,
                        (tenant_id, contact_id, tenant_id, contact_id, tenant_id, contact_id),
                    )
                    counts = await cur.fetchone()
                    if counts["bills"] or counts["payments"] or counts["lines"]:
                        raise BusinessLogicException(
                            "This contact is used on existing documents. "
                            "Deactivate it instead of deleting.",
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )
                    await cur.execute(
                        "DELETE FROM accounting_contacts WHERE id = %s AND tenant_id = %s",
                        (contact_id, tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_delete)
        await bump_revision(tenant_id)
