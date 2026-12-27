"""Email verification for admin-created accounts.

Adds ``users.email_verified`` / ``users.email_verified_at`` plus the
``email_verification_tokens`` table backing the verify-email flow: a tenant's
first admin (created with the tenant) and every staff user created by an admin
receive a branded verification email with a single-use, expiring token.

Existing accounts are backfilled as verified so nobody is locked out of a
flow that did not exist when their account was created.

Revision ID: 0014_email_verification
Revises: 0013_outreach_source_rules
Create Date: 2026-12-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0014_email_verification"
down_revision = "0013_outreach_source_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "email_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Accounts that predate the verification flow stay usable: mark them
    # verified instead of forcing every existing user through a new email.
    op.execute(
        "UPDATE users SET email_verified = true, email_verified_at = now()"
    )

    op.create_table(
        "email_verification_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_email_verification_tokens_user_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        # SHA-256 hex of the emailed token — the raw token never touches disk.
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "token_hash", name="uq_email_verification_tokens_token_hash"
        ),
    )

    # Lookup by user when issuing/invalidating a fresh token.
    op.create_index(
        "ix_email_verification_tokens_user_id",
        "email_verification_tokens",
        ["user_id"],
    )

    # Deny-by-default RLS, mirroring 0001_baseline and the per-tenant tables:
    # the API connects as the table owner; anon and authenticated are closed.
    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE email_verification_tokens ENABLE ROW LEVEL SECURITY;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON TABLE email_verification_tokens FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON TABLE email_verification_tokens FROM authenticated;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                CREATE POLICY email_verification_tokens_service_role_all
                    ON email_verification_tokens
                    FOR ALL TO service_role USING (true) WITH CHECK (true);
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_table("email_verification_tokens")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "email_verified")