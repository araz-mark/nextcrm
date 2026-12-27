"""Lead tags per tenant.

Adds ``lead_tags`` — every tenant owns a list of tags (VIP, hot lead, ...) used
to label leads. Nothing is seeded: tenants start empty and add their own.

Revision ID: 0005_lead_tags
Revises: 0004_lead_sources
Create Date: 2026-12-23
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_lead_tags"
down_revision = "0004_lead_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lead_tags",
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
                name="fk_lead_tags_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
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
        sa.UniqueConstraint("tenant_id", "slug", name="uq_lead_tags_tenant_slug"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_lead_tags_tenant_name"),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_lead_tags_name_not_blank"
        ),
    )

    # Per-tenant alphabetical listing; leads on tenant_id for tenant-wide scans.
    op.create_index(
        "ix_lead_tags_tenant_name",
        "lead_tags",
        ["tenant_id", "name"],
    )

    op.execute(
        """
        CREATE TRIGGER lead_tags_set_updated_at
        BEFORE UPDATE ON lead_tags
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    # Deny-by-default RLS, mirroring 0001_baseline and 0003/0004: the API
    # connects as the table owner and scopes rows by tenant; anon and
    # authenticated are closed.
    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE lead_tags ENABLE ROW LEVEL SECURITY;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON TABLE lead_tags FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON TABLE lead_tags FROM authenticated;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                CREATE POLICY lead_tags_service_role_all ON lead_tags
                    FOR ALL TO service_role USING (true) WITH CHECK (true);
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    # Dropping the table also removes its indexes, constraints, trigger and policy.
    op.drop_table("lead_tags")
