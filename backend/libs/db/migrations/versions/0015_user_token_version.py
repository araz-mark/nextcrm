"""Per-user token revocation counter.

Adds ``users.token_version`` (integer, default 0). Every access/refresh token
pair embeds the value as a ``ver`` claim; logout and password change bump the
column so all previously issued pairs stop validating on the next request.
Tokens minted before this revision carry no claim and read as version 0, so
existing sessions survive the deploy until their next logout/password change.

Revision ID: 0015_user_token_version
Revises: 0014_email_verification
Create Date: 2026-12-27
"""

from alembic import op
import sqlalchemy as sa

revision = "0015_user_token_version"
down_revision = "0014_email_verification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "token_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")