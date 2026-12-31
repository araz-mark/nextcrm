"""Tenant company profile fields for invoices and proposals.

Adds the company identity printed on invoices and proposals to ``tenants``:
legal name, address, website, logo URL and terms & conditions. Tenant admins
fill these in from Settings -> Company Profile.

Revision ID: 0016_tenant_company_profile
Revises: 0015_user_token_version
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0016_tenant_company_profile"
down_revision = "0015_user_token_version"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column("legal_name", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "tenants",
        sa.Column("address", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "tenants",
        sa.Column("website", sa.String(length=2048), nullable=True),
    )
    op.add_column(
        "tenants",
        sa.Column("logo_url", sa.Text(), nullable=True),
    )
    op.add_column(
        "tenants",
        sa.Column("terms_and_conditions", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tenants", "terms_and_conditions")
    op.drop_column("tenants", "logo_url")
    op.drop_column("tenants", "website")
    op.drop_column("tenants", "address")
    op.drop_column("tenants", "legal_name")
