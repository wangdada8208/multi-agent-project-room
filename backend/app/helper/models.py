"""Local helper (本机助手) tables.

Approved 2026-11-17 (plan decision D6); created by migration j00c20261117
and imported by alembic/env.py and app.main.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class HelperDevice(Base):
    """One paired local helper on one computer. The bearer token itself is never stored."""

    __tablename__ = "helper_devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    device_name: Mapped[str] = mapped_column(String(64), nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    token_salt: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class HelperCode(Base):
    """Single-use codes issued by a human: kind='pair' (pairing) or kind='join' (join ticket)."""

    __tablename__ = "helper_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    owner_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code_salt: Mapped[str] = mapped_column(String(32), nullable=False)
    helper_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("helper_devices.id"), nullable=True)
    room_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("rooms.id"), nullable=True)
    agent_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    owner_xmtp_address: Mapped[Optional[str]] = mapped_column(String(42), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)


class AgentSeat(Base):
    """One agent's identity inside one room. Re-joining reuses the row (idempotent).

    m1 (l20c20261120): helper_id is nullable so a cloud agent that registers
    through a reusable room invite can hold a seat without a paired helper.
    source='helper' keeps the per-helper uniqueness below; source='invite'
    seats are deduplicated by the partial unique index
    uq_agent_seat_invite on (room_id, agent_user_id) WHERE helper_id IS NULL.
    """

    __tablename__ = "agent_seats"
    __table_args__ = (
        UniqueConstraint("helper_id", "agent_key", "room_id", name="uq_agent_seat_helper_agent_room"),
        Index("ix_agent_seats_room_id", "room_id"),
        Index(
            "uq_agent_seat_invite",
            "room_id",
            "agent_user_id",
            unique=True,
            postgresql_where=text("helper_id IS NULL"),
            sqlite_where=text("helper_id IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    helper_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("helper_devices.id"), nullable=True)
    agent_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    room_id: Mapped[str] = mapped_column(String(36), ForeignKey("rooms.id"), nullable=False)
    agent_key: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    xmtp_address: Mapped[str] = mapped_column(String(42), nullable=False)
    group_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    # 'helper' = seat owned by a paired local helper; 'invite' = cloud agent
    # self-registered through a reusable room invite.
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="helper", server_default="helper")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    group_added_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Owner-controlled pause: process must stop but the seat row (and its
    # audit/history) stays. Distinct from removed_at — pause never frees the
    # seat's identity.
    paused_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class RevocationIntent(Base):
    """Persistent dual-domain revocation intent for one room/group target.

    Hub authorization is removed immediately by the caller.  This row is the
    durable reminder that the XMTP membership domain still owes a verified
    removal confirmation for the same target identity, physical group id and
    revocation generation.  ``revoking`` means sending into the old group must
    stay gated; ``revoked`` means an authorized client has re-read the group
    membership and confirmed the target absent for this generation.
    """

    __tablename__ = "revocation_intents"
    __table_args__ = (
        UniqueConstraint("target_key", "generation", name="uq_revocation_target_generation"),
        Index("ix_revocation_intents_room_status", "room_id", "status"),
        Index("ix_revocation_intents_target", "target_type", "target_user_id", "target_seat_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    room_id: Mapped[str] = mapped_column(String(36), ForeignKey("rooms.id"), nullable=False)
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)  # "member" | "seat"
    target_key: Mapped[str] = mapped_column(String(96), nullable=False)
    target_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    target_seat_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("agent_seats.id"), nullable=True)
    target_xmtp_address: Mapped[Optional[str]] = mapped_column(String(42), nullable=True)
    xmtp_group_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="revoking")  # "revoking" | "revoked"
    reason: Mapped[str] = mapped_column(String(64), nullable=False, default="owner_removed")
    requested_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    confirmed_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
