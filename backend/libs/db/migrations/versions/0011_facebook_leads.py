"""Facebook Lead Ads workspace per tenant.

Adds ``facebook_workspaces`` — one row per tenant with the encrypted page
access token (used to fetch lead field data from the Graph API), the
unguessable webhook token that doubles as the Meta verify token, an active
flag and a settings JSONB blob (page id, etc.).

Deny-by-default RLS and ``set_updated_at()`` trigger, matching earlier
migrations.

Revision ID: 0011_facebook_leads
Revises: 0010_elevenlabs_inbox
Create Date: 2026-12-25
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0011_facebook_leads"
down_revision = "0010_elevenlabs_inbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "facebook_workspaces",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_facebook_workspaces_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("page_access_token_enc", sa.Text(), nullable=True),
        sa.Column("webhook_token", sa.String(length=96), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", name="uq_facebook_workspaces_tenant"),
        sa.UniqueConstraint(
            "webhook_token", name="uq_facebook_workspaces_webhook_token"
        ),
        sa.CheckConstraint(
            "length(btrim(webhook_token)) > 0",
            name="ck_facebook_workspaces_token_not_blank",
        ),
    )

    op.execute(
        """
        CREATE TRIGGER facebook_workspaces_set_updated_at
        BEFORE UPDATE ON facebook_workspaces
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE facebook_workspaces ENABLE ROW LEVEL SECURITY;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON TABLE facebook_workspaces FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON TABLE facebook_workspaces FROM authenticated;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                CREATE POLICY facebook_workspaces_service_role_all ON facebook_workspaces
                    FOR ALL TO service_role USING (true) WITH CHECK (true);
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_table("facebook_workspaces")
