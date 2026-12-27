"""Per-source outreach rules on bot channels.

Adds ``elevenlabs_channels.outreach_source_ids`` — an ordered list of lead
source UUIDs the auto-outreach applies to. An empty list (the default) keeps
the Phase A behaviour: every non-chat lead source qualifies. A non-empty list
restricts sends to leads whose ``source_id`` is listed. Chat ingestion
(widget / WhatsApp) never triggers outreach regardless of this list.

Meta template-sync credentials (WABA id + access token) need no schema change:
they live encrypted inside the existing ``elevenlabs_workspaces.settings``
JSONB, following the ``facebook_workspaces`` app-secret pattern.

Revision ID: 0013_outreach_source_rules
Revises: 0012_whatsapp_outreach
Create Date: 2026-12-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0013_outreach_source_rules"
down_revision = "0012_whatsapp_outreach"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "elevenlabs_channels",
        sa.Column(
            "outreach_source_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("elevenlabs_channels", "outreach_source_ids")