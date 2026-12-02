"""Add core composite lookup indexes.

Revision ID: n40c20261202
Revises: m30c20261120
Create Date: 2026-12-02
"""
from alembic import op

revision: str = "n40c20261202"
down_revision: str = "m30c20261120"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_room_permissions_user_room",
        "room_permissions",
        ["user_id", "room_id"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_agent_task_deliveries_agent_delivery",
        "agent_task_deliveries",
        ["agent_user_id", "delivery_id"],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_task_deliveries_agent_delivery",
        table_name="agent_task_deliveries",
        if_exists=True,
    )
    op.drop_index(
        "ix_room_permissions_user_room",
        table_name="room_permissions",
        if_exists=True,
    )
