"""Wire projections for the existing room-permission responses."""

from datetime import datetime
import unicodedata

from pydantic import BaseModel, ConfigDict, field_validator


class RoomPermissionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    room_id: str
    user_id: str
    role: str
    invited_by: str | None
    xmtp_address: str | None
    created_at: str

    @field_validator("created_at", mode="before")
    @classmethod
    def serialize_created_at(cls, value: datetime | str) -> str:
        if not isinstance(value, datetime):
            if (
                not isinstance(value, str)
                or not value
                or len(value) > 64
                or any(
                    ord(ch) < 32
                    or ord(ch) == 127
                    or 0xD800 <= ord(ch) <= 0xDFFF
                    or unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                    for ch in value
                )
            ):
                raise ValueError("created_at must be a valid timestamp string")
        return value.isoformat() if isinstance(value, datetime) else value


class RoomPermissionMember(RoomPermissionView):
    username: str
    display_name: str
    avatar_url: str | None
    user_type: str
