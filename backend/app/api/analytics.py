"""Analytics API: privacy-scoped event tracking."""
from __future__ import annotations
import json
from typing import Annotated, Literal, Optional, Union
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.permissions.service import require_role
from app.core.database import get_db
from app.core.security import get_current_user
from app.core.text import machine_id_text_is_exact
from app.models.analytics import AnalyticsEvent
from app.models.user import User

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


class EmptyAnalyticsMetadata(BaseModel):
    """No metadata is meaningful for this event."""

    model_config = ConfigDict(extra="forbid")


class RoomCreateAnalyticsMetadata(BaseModel):
    """Closed room-create facts: creation path only, never room text."""

    model_config = ConfigDict(extra="forbid")

    via: Literal["home_template_drawer", "home_blank_drawer"]


class MessageSendAnalyticsMetadata(BaseModel):
    """Closed message-send fact: sender kind only, never message content."""

    model_config = ConfigDict(extra="forbid")

    sender_type: Literal["human", "agent", "system"]


class AnalyticsEventBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_id: Optional[str] = Field(default=None, max_length=36)

    @field_validator("room_id")
    @classmethod
    def _exact_machine_room_id(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not machine_id_text_is_exact(value, max_length=36):
            raise ValueError("room_id must be exact machine text")
        return value


class RoomEnterTrackEvent(AnalyticsEventBase):
    event_type: Literal["room_enter"]
    metadata: Optional[EmptyAnalyticsMetadata] = None


class RoomCreateTrackEvent(AnalyticsEventBase):
    event_type: Literal["room_create"]
    metadata: Optional[RoomCreateAnalyticsMetadata] = None


class MessageSendTrackEvent(AnalyticsEventBase):
    event_type: Literal["message_send"]
    metadata: Optional[MessageSendAnalyticsMetadata] = None


TrackEventRequest = Annotated[
    Union[RoomEnterTrackEvent, RoomCreateTrackEvent, MessageSendTrackEvent],
    Field(discriminator="event_type"),
]


def _meta_ok(metadata_json: str | None) -> None:
    _check_meta_text(metadata_json)
    if metadata_json is not None and len(metadata_json.encode("utf-8")) > 4096:
        raise HTTPException(status_code=400, detail="metadata too large")


@router.post("/track")
async def track_event(
    payload: TrackEventRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Record a product analytics event."""
    if payload.room_id is not None:
        await require_role(payload.room_id, current_user, db, min_role="viewer")
    metadata_json = (
        json.dumps(payload.metadata.model_dump(exclude_none=True))
        if payload.metadata is not None
        else None
    )
    if metadata_json is not None and len(metadata_json) > 4096:
        raise HTTPException(status_code=400, detail="metadata too large")
    _meta_ok(metadata_json)
    event = AnalyticsEvent(
        event_type=payload.event_type,
        user_id=current_user.id,
        room_id=payload.room_id,
        metadata_json=metadata_json,
    )
    db.add(event)
    await db.commit()
    return {"ok": True}


def _check_meta_text(m):
    if m is not None and (
        not isinstance(m, str)
        or len(m) > 4096
        or "\0" in m
        or any(0xD800 <= ord(ch) <= 0xDFFF for ch in m)
    ):
        raise HTTPException(400, "metadata too large")
