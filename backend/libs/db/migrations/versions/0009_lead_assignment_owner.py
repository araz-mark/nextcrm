"""Distinguish a lead's primary owner from its followers.

``0008_leads`` modelled ``lead_assignments`` as a flat many-to-many between
leads and tenant users. The lead form splits assignments into one primary
owner plus any number of followers, so this revision adds an ``is_owner`` flag
and a partial unique index guaranteeing at most one owner per lead.

Revision ID: 0009_lead_assignment_owner
Revises: 0008_leads
Create Date: 2026-12-24
"""

from alembic import op
import sqlalchemy as sa

revision = "0009_lead_assignment_owner"
down_revision = "0008_leads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lead_assignments",
        sa.Column(
            "is_owner",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    # At most one owner assignment per lead; followers stay unconstrained.
    op.create_index(
        "uq_lead_assignments_one_owner",
        "lead_assignments",
        ["lead_id"],
        unique=True,
        postgresql_where=sa.text("is_owner"),
    )


def downgrade() -> None:
    op.drop_index("uq_lead_assignments_one_owner", table_name="lead_assignments")
    op.drop_column("lead_assignments", "is_owner")
