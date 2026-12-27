"""Add subscription_plan (basic / silver / premium) to tenants.

The baseline shipped with only the billing cadence (``subscription_type``).
Tenant feature tiers are a separate axis: the plan decides what a tenant can
use inside the CRM, so it lives in its own enum + column with ``basic`` as the
default for already-existing rows.

Revision ID: 0002_tenant_subscription_plan
Revises: 0001_baseline
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_tenant_subscription_plan"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

# ``create_type=False`` keeps add_column from emitting CREATE TYPE a second
# time; the enum is created explicitly in upgrade() below.
_SUBSCRIPTION_PLAN = postgresql.ENUM(
    "basic", "silver", "premium", name="subscriptionplan", create_type=False
)


def upgrade() -> None:
    _SUBSCRIPTION_PLAN.create(op.get_bind(), checkfirst=True)

    op.add_column(
        "tenants",
        sa.Column(
            "subscription_plan",
            _SUBSCRIPTION_PLAN,
            nullable=False,
            server_default=sa.text("'basic'::subscriptionplan"),
        ),
    )
    # Plan + status is the filter pair for superadmin tenant reporting.
    op.create_index(
        "ix_tenants_subscription_plan_status",
        "tenants",
        ["subscription_plan", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_tenants_subscription_plan_status", table_name="tenants")
    op.drop_column("tenants", "subscription_plan")
    _SUBSCRIPTION_PLAN.drop(op.get_bind(), checkfirst=True)
