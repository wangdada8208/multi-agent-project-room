"""Persist dual-domain revocation intents.

Revision ID: o50c20261202
Revises: n40c20261202
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision: str = "o50c20261202"
down_revision: str = "n40c20261202"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "revocation_intents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("room_id", sa.String(length=36), sa.ForeignKey("rooms.id"), nullable=False),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("target_key", sa.String(length=96), nullable=False),
        sa.Column("target_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("target_seat_id", sa.String(length=36), sa.ForeignKey("agent_seats.id"), nullable=True),
        sa.Column("target_xmtp_address", sa.String(length=42), nullable=True),
        sa.Column("xmtp_group_id", sa.String(length=128), nullable=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=64), nullable=False),
        sa.Column("requested_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("confirmed_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("target_key", "generation", name="uq_revocation_target_generation"),
    )
    op.create_index(
        "ix_revocation_intents_room_status",
        "revocation_intents",
        ["room_id", "status"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_revocation_intents_target",
        "revocation_intents",
        ["target_type", "target_user_id", "target_seat_id"],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_revocation_intents_target", table_name="revocation_intents", if_exists=True)
    op.drop_index("ix_revocation_intents_room_status", table_name="revocation_intents", if_exists=True)
    op.drop_table("revocation_intents")
