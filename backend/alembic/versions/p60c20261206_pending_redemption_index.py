"""Index hot pending redemption reads.

Revision ID: p60c20261206
Revises: o50c20261202
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision: str = "p60c20261206"
down_revision: str = "o50c20261202"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_redemptions_pending_created",
        "room_invite_redemptions",
        ["created_at", "id"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
        sqlite_where=sa.text("status = 'pending'"),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_redemptions_pending_created",
        table_name="room_invite_redemptions",
        if_exists=True,
    )
