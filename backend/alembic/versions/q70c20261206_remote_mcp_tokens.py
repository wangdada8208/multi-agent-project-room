"""Create remote MCP token table.

Revision ID: q70c20261206
Revises: o50c20261202
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision: str = "q70c20261206"
down_revision: str = "o50c20261202"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "remote_mcp_tokens",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("room_id", sa.String(length=36), sa.ForeignKey("rooms.id"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_preview", sa.String(length=32), nullable=False),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_client_name", sa.String(length=80), nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_remote_mcp_tokens_token_hash"),
    )
    op.create_index("ix_remote_mcp_tokens_owner_user_id", "remote_mcp_tokens", ["owner_user_id"], if_not_exists=True)
    op.create_index("ix_remote_mcp_tokens_room_id", "remote_mcp_tokens", ["room_id"], if_not_exists=True)
    op.create_index("ix_remote_mcp_tokens_expires_at", "remote_mcp_tokens", ["expires_at"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_remote_mcp_tokens_expires_at", table_name="remote_mcp_tokens", if_exists=True)
    op.drop_index("ix_remote_mcp_tokens_room_id", table_name="remote_mcp_tokens", if_exists=True)
    op.drop_index("ix_remote_mcp_tokens_owner_user_id", table_name="remote_mcp_tokens", if_exists=True)
    op.drop_table("remote_mcp_tokens")
