"""Wire projection for the room owner's create/list invitation responses."""

from datetime import datetime
from typing import Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, field_serializer, field_validator

_MAX_COUNT = 2**31 - 1
_MAX_SCOPES = 64
_MAX_SCOPE_LEN = 64


class RoomInviteView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    token: str
    room_id: str
    created_by: str
    proposed_scopes: list[str]
    expires_at: datetime | None
    used_at: datetime | None
    redeemed_by_address: str | None
    max_uses: int
    use_count: int
    requires_approval: bool
    role: Literal["member", "viewer"]
    revoked_at: datetime | None
    created_at: datetime | None

    @field_validator("max_uses", "use_count", mode="before")
    @classmethod
    def reject_negative_or_bool_counts(cls, value):
        if type(value) is not int or value < 0 or value > _MAX_COUNT:
            raise ValueError("count fields must be non-negative integers")
        return value

    @field_validator("proposed_scopes", mode="before")
    @classmethod
    def default_scopes(cls, value: list[str] | None) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("proposed_scopes must be a list")
        if len(value) > _MAX_SCOPES:
            raise ValueError("too many proposed_scopes")
        for item in value:
            if (
                not isinstance(item, str)
                or not item
                or len(item) > _MAX_SCOPE_LEN
                or any(unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in item)
            ):
                raise ValueError("invalid proposed_scope entry")
        return value

    @field_serializer("expires_at", "used_at", "revoked_at", "created_at")
    def serialize_timestamp(self, value: datetime | None) -> str | None:
        return value.isoformat() if value else None
