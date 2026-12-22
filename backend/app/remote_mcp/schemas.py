from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from app.remote_mcp.tokens import REMOTE_MCP_SCOPES


class RemoteMcpTokenCreateRequest(BaseModel):
    model_config = {"extra": "forbid"}

    room_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    scopes: list[str]
    expires_in_days: int | None = Field(default=None, ge=1, le=30)

    @field_validator("name")
    @classmethod
    def name_must_be_visible_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be empty")
        return cleaned

    @field_validator("scopes")
    @classmethod
    def scopes_must_be_non_empty_whitelist_subset(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("scopes must not be empty")
        allowed = set(REMOTE_MCP_SCOPES)
        if any(scope not in allowed for scope in value):
            raise ValueError("scopes contain an unsupported value")
        deduplicated: list[str] = []
        for scope in value:
            if scope not in deduplicated:
                deduplicated.append(scope)
        return deduplicated
