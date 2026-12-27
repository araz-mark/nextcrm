"""Lead pipeline stages per tenant.

Adds ``lead_stages`` — every tenant owns an ordered list of stages with
contiguous 1-based positions. ``New`` and ``Won`` are seeded as built-in
stages for every existing tenant (and provisioned by
``TenantService.create_tenant`` for new tenants); built-ins can be reordered
but never renamed or deleted.

Revision ID: 0003_lead_stages
Revises: 0002_tenant_subscription_plan
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_lead_stages"
down_revision = "0002_tenant_subscription_plan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lead_stages",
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
                name="fk_lead_stages_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "is_builtin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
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
        sa.UniqueConstraint("tenant_id", "slug", name="uq_lead_stages_tenant_slug"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_lead_stages_tenant_name"),
        sa.CheckConstraint("position >= 1", name="ck_lead_stages_position_positive"),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_lead_stages_name_not_blank"
        ),
    )

    # Ordered per-tenant pipeline listing.
    op.create_index(
        "ix_lead_stages_tenant_position",
        "lead_stages",
        ["tenant_id", "position"],
    )

    # Seed the built-in New / Won stages for every tenant that already exists.
    op.execute(
        """
        INSERT INTO lead_stages (tenant_id, name, slug, position, is_builtin)
        SELECT id, 'New', 'new', 1, true FROM tenants
        UNION ALL
        SELECT id, 'Won', 'won', 2, true FROM tenants
        """
    )

    op.execute(
        """
        CREATE TRIGGER lead_stages_set_updated_at
        BEFORE UPDATE ON lead_stages
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    # Deny-by-default RLS, mirroring 0001_baseline: the API connects as the
    # table owner and scopes rows by tenant; anon/authenticated are closed.
    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE lead_stages ENABLE ROW LEVEL SECURITY;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON TABLE lead_stages FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON TABLE lead_stages FROM authenticated;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                CREATE POLICY lead_stages_service_role_all ON lead_stages
                    FOR ALL TO service_role USING (true) WITH CHECK (true);
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    # Dropping the table also removes its indexes, constraints, trigger and policy.
    op.drop_table("lead_stages")
