"""Staff identity model for the multi-tenant CRM.

A platform owner (``superadmin``) sits above every customer company and is the
only account without a tenant. All other roles belong to exactly one
``tenants`` row through ``tenant_id``; a CHECK constraint enforces the pairing
and a partial unique index allows only one superadmin.

There is no public signup: an administrator creates accounts and sets the
initial password. Users may change their own password from their profile.
"""

from enum import Enum as PyEnum
from typing import Any, Dict, Mapping

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from backend.libs.contracts.models.base import BaseModel

# Columns every API response may expose. ``password_hash`` is deliberately absent.
USER_PUBLIC_COLUMNS = (
    "id, tenant_id, email, name, role, status, email_verified, "
    "last_login, created_at, updated_at"
)


def serialize_user(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``users`` row to the public API shape.

    Shared by the auth and user services so the two can never drift on which
    fields (or which enum casts) leave the process.
    """
    tenant_id = row["tenant_id"]
    return {
        "id": str(row["id"]),
        "tenant_id": str(tenant_id) if tenant_id is not None else None,
        "email": row["email"],
        "name": row["name"],
        "role": str(row["role"]),
        "status": str(row["status"]),
        "email_verified": bool(row["email_verified"]),
        "last_login": row["last_login"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class UserRole(PyEnum):
    """Platform and tenant roles."""

    SUPERADMIN = "superadmin"  # single platform owner, not tied to a tenant
    ADMIN = "admin"  # tenant administrator
    MANAGER = "manager"  # tenant team manager
    USER = "user"  # standard tenant user
    ACCOUNTANT = "accountant"  # tenant accounting user


# Roles that must belong to a tenant. The DB CHECK constraint enforces the
# same rule; services use this to fail fast with a typed validation error.
TENANT_ROLES = frozenset(
    {UserRole.ADMIN, UserRole.MANAGER, UserRole.USER, UserRole.ACCOUNTANT}
)


class UserStatus(PyEnum):
    """Account lifecycle. Deactivation replaces deletion so audit rows survive."""

    ACTIVE = "active"
    INACTIVE = "inactive"


class User(BaseModel):
    """A platform owner or tenant-scoped staff account."""

    __tablename__ = "users"

    # NULL only for the superadmin; every other role requires a tenant.
    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_users_tenant_id", ondelete="RESTRICT"),
        nullable=True,
    )
    email = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(150), nullable=True)
    role = Column(
        Enum(
            UserRole,
            values_callable=lambda obj: [e.value for e in obj],
            name="userrole",
            native_enum=True,
        ),
        nullable=False,
        default=UserRole.USER,
        server_default=text("'user'::userrole"),
    )
    status = Column(
        String(20),
        nullable=False,
        default=UserStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
    # Email verification (0014): admin-created accounts start unverified and
    # confirm ownership through the emailed single-use token.
    email_verified = Column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    # Token revocation counter (0015): embedded in JWTs as ``ver``; logout and
    # password change bump it to invalidate every previously issued pair.
    # Deliberately absent from USER_PUBLIC_COLUMNS — never leaves the API.
    token_version = Column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    # timestamptz, matching 0001_baseline and the rest of the schema.
    last_login = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # Email is stored lower-cased by the service; the unique constraint is
        # what enforces it at the database level.
        UniqueConstraint("email", name="uq_users_email"),
        # Superadmin belongs to no tenant; every other role must belong to one.
        CheckConstraint(
            "(role = 'superadmin'::userrole AND tenant_id IS NULL) "
            "OR (role <> 'superadmin'::userrole AND tenant_id IS NOT NULL)",
            name="ck_users_tenant_matches_role",
        ),
        # Only one owner account may exist platform-wide.
        Index(
            "uq_users_single_superadmin",
            "role",
            unique=True,
            postgresql_where=text("role = 'superadmin'::userrole"),
        ),
        # Mirrors ``0001_baseline`` so autogenerate never drops the admin-panel
        # indexes: tenant-scoped paging on (created_at, id) with role/status
        # filters.
        Index(
            "ix_users_tenant_role_status_created_at",
            "tenant_id",
            "role",
            "status",
            "created_at",
            "id",
        ),
        Index(
            "ix_users_tenant_status_created_at",
            "tenant_id",
            "status",
            "created_at",
            "id",
        ),
        Index("ix_users_tenant_created_at_id", "tenant_id", "created_at", "id"),
        # Trigram indexes behind the roster search (``ILIKE '%term%'``).
        Index(
            "ix_users_email_trgm",
            "email",
            postgresql_using="gin",
            postgresql_ops={"email": "gin_trgm_ops"},
        ),
        Index(
            "ix_users_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        {"extend_existing": True},
    )
