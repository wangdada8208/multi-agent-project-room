"""Agent REST API."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import service as agent_service
from app.core.database import get_db
from app.core.pagination import canonical_integer_query_value
from app.core.security import get_current_user
from app.models.user import User

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


class RegisterAgentRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    url: str = Field(default="", max_length=512)
    capabilities: list[str] = Field(default_factory=list, max_length=32)
    skills: list[dict] = Field(default_factory=list, max_length=32)

    @field_validator("capabilities")
    @classmethod
    def bounded_capabilities(cls, value: list[str]) -> list[str]:
        for capability in value:
            if not capability or len(capability) > 128:
                raise ValueError("capabilities entries must be 1..128 characters")
        return agent_service.validate_capability_entries(value)

    @field_validator("skills")
    @classmethod
    def bounded_skills(cls, value: list[dict]) -> list[dict]:
        for skill in agent_service.validate_skill_entries(value):
            encoded = json.dumps(skill, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            if len(encoded.encode("utf-8")) > 1024:
                raise ValueError("skills entries must serialize to at most 1024 bytes")
        return value


@router.post("/register")
async def register_agent(
    payload: RegisterAgentRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    name = await agent_service.authorize_agent_registration(db, user, payload.name)
    url = payload.url or f"local://{name}"
    agent_service.validate_registration_url(name, url)
    agent = await agent_service.register_agent(
        db=db,
        agent_user_id=user.id,
        name=name,
        url=url,
        capabilities=payload.capabilities,
        skills=payload.skills,
        preauthorized=True,
    )
    return {"agent": agent}


def _check_pagination(request: Request, limit: int, offset: int) -> None:
    if (
        not canonical_integer_query_value(request.query_params.getlist("limit"), limit)
        or not canonical_integer_query_value(request.query_params.getlist("offset"), offset)
    ):
        raise HTTPException(status_code=422, detail="Invalid pagination")


@router.get("")
async def list_agents(
    request: Request,
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1000000),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _check_pagination(request, limit, offset)
    agents = await agent_service.list_agents(db, limit=limit + 1, offset=offset)
    has_more = len(agents) > limit
    return {
        "agents": agents[:limit],
        "limit": limit,
        "offset": offset,
        "has_more": has_more,
    }


@router.get("/{agent_id}")
async def get_agent(agent_id: str, db: AsyncSession = Depends(get_db)) -> dict:
    if not agent_id or "\0" in agent_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in agent_id):
        raise HTTPException(status_code=404, detail="Agent not found")
    if len(agent_id) > 128 or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in agent_id):
        raise HTTPException(status_code=404, detail="Agent not found")
    agent = await agent_service.get_agent(db, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"agent": agent}
