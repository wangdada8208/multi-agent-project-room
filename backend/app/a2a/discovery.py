from __future__ import annotations
"""Agent Discovery — register, discover, and health-check agents."""

from datetime import datetime, timezone
import logging

from sqlalchemy import select

from app.agent.service import agent_card_account_is_live
from app.core.database import async_session
from app.core.json_boundary import json_tree_has_nonfinite_number as _raw_nonfinite_json
from app.models.agent_card import AgentCardRecord
from app.permissions.service import _is_storable_id
from app.a2a.url_policy import (
    validate_agent_card_url,
    safe_probe_agent_url,
)

logger = logging.getLogger(__name__)


def _nonfinite_json(value: object) -> bool:
    try:
        return _raw_nonfinite_json(value)
    except RecursionError:
        return True


def _card_skills(card_data) -> list:
    """Return the storable skills list from a probed card, or empty."""
    skills = card_data.get("skills", []) if isinstance(card_data, dict) else []
    if isinstance(skills, list) and any(map(_nonfinite_json, skills)):
        return []
    return skills if isinstance(skills, list) else []


class AgentDiscovery:
    """Agent registration and discovery service."""

    @staticmethod
    async def register(
        agent_name: str, card_url: str, capabilities: list[str] | None = None,
        *, agent_user_id: str | None = None
    ) -> dict:
        """Register or update an agent. Upserts by agent_name + card_url."""
        if not _is_storable_id(agent_name) or len(agent_name) > 128 or any(ord(ch) < 32 or ord(ch) == 127 for ch in agent_name):
            raise ValueError("Invalid agent name")
        if capabilities is not None and (
            not isinstance(capabilities, list)
            or len(capabilities) > 64
            or any(
                not isinstance(c, str)
                or not c
                or len(c) > 128
                or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in c)
                for c in capabilities
            )
        ):
            raise ValueError("Invalid agent capabilities")
        # Verify and pin the agent card URL against SSRF policy before outbound request
        validated = validate_agent_card_url(card_url)

        # Verify the agent is reachable using safe pinned outbound client
        card_data = None
        for probe_path in ("/.well-known/agent-card.json", "/a2a/.well-known/agent-card"):
            try:
                resp = await safe_probe_agent_url(validated, probe_path, timeout=5.0)
                if resp.status_code == 200:
                    card_data = resp.json()
                    break
            except Exception:
                pass

        # A hostile/buggy agent card may answer 200 with a JSON array or
        # scalar; only an object card can carry skills, and only a list
        # shape is storable in the JSON column.
        skills = _card_skills(card_data)

        async with async_session() as db:
            if agent_user_id is not None:
                from app.models.user import User
                from app.agent.service import authorize_agent_registration
                actor = await db.get(User, agent_user_id, populate_existing=True) if _is_storable_id(agent_user_id) else None
                await authorize_agent_registration(db, actor, agent_name)
            # Check for existing record with same name + url
            stmt = select(AgentCardRecord).where(
                AgentCardRecord.agent_name == agent_name,
                AgentCardRecord.agent_card_url == card_url,
            )
            result = await db.execute(stmt)
            record = result.scalars().first()

            if record:
                if agent_user_id is not None:
                    from sqlalchemy import update
                    from fastapi import HTTPException
                    linked = await db.execute(update(AgentCardRecord).where(
                        AgentCardRecord.id == record.id,
                        (AgentCardRecord.agent_user_id.is_(None)) | (AgentCardRecord.agent_user_id == agent_user_id),
                    ).values(agent_user_id=agent_user_id).execution_options(synchronize_session=False))
                    if linked.rowcount != 1:
                        await db.rollback()
                        raise HTTPException(403, "Agent registry identity conflict")
                # Update existing
                record.capabilities = capabilities or []
                record.skills = skills
                record.is_active = True
                record.last_seen_at = datetime.now(timezone.utc)
                status = "updated"
            else:
                # Deactivate any other records with same name but different URL
                old_stmt = select(AgentCardRecord).where(
                    AgentCardRecord.agent_name == agent_name,
                    AgentCardRecord.agent_card_url != card_url,
                    AgentCardRecord.is_active == True,
                )
                old_result = await db.execute(old_stmt)
                for old in old_result.scalars().all():
                    old.is_active = False

                # Create new
                record = AgentCardRecord(
                    agent_user_id=agent_user_id,
                    agent_name=agent_name,
                    agent_card_url=card_url,
                    capabilities=capabilities or [],
                    skills=skills,
                    is_active=True,
                    last_seen_at=datetime.now(timezone.utc),
                )
                db.add(record)
                await db.flush()
                status = "registered"

            record_id = record.id
            await db.commit()

        return {
            "id": record_id,
            "agent_name": agent_name,
            "card_url": card_url,
            "status": status,
        }

    @staticmethod
    async def find_by_name(agent_name: str) -> dict | None:
        """Most recently seen active agent with this exact name, or None.

        Task submission only needs the one routed target; fetching and
        deduplicating every active registration per submit is wasted rows.
        Selection matches list_available's dedupe winner for the name.
        """
        if not _is_storable_id(agent_name):
            return None
        if len(agent_name) > 128 or any(ord(ch) < 32 or ord(ch) == 127 for ch in agent_name):
            return None
        async with async_session() as db:
            stmt = (
                select(AgentCardRecord)
                .where(
                    AgentCardRecord.is_active == True,
                    agent_card_account_is_live(),
                    AgentCardRecord.agent_name == agent_name,
                )
                .order_by(AgentCardRecord.last_seen_at.desc())
                .limit(1)
            )
            record = (await db.execute(stmt)).scalars().first()
        if record is None:
            return None
        return {
            "id": record.id,
            "name": record.agent_name,
            "url": record.agent_card_url,
            "capabilities": record.capabilities if record.capabilities else [],
            "last_seen": (
                record.last_seen_at.isoformat() if record.last_seen_at else None
            ),
        }

    @staticmethod
    async def list_available(capability: str | None = None) -> list[dict]:
        """List active agents, optionally filtered by capability."""
        if capability is not None and not _is_storable_id(capability):
            return []
        if capability is not None and (len(capability) > 128 or any(ord(ch) < 32 or ord(ch) == 127 for ch in capability)):
            return []
        async with async_session() as db:
            stmt = select(AgentCardRecord).where(
                AgentCardRecord.is_active == True,
                agent_card_account_is_live(),
            ).order_by(AgentCardRecord.agent_name, AgentCardRecord.last_seen_at.desc())
            if capability:
                stmt = stmt.where(
                    AgentCardRecord.capabilities.contains([capability])
                )
            result = await db.execute(stmt)
            all_records = result.scalars().all()
            
            # Deduplicate by name in Python (works across SQLite and PostgreSQL)
            seen: set[str] = set()
            records = []
            for rec in all_records:
                if rec.agent_name not in seen:
                    seen.add(rec.agent_name)
                    records.append(rec)

        return [
            {
                "id": r.id,
                "name": r.agent_name,
                "url": r.agent_card_url,
                "capabilities": r.capabilities if r.capabilities else [],
                "last_seen": (
                    r.last_seen_at.isoformat() if r.last_seen_at else None
                ),
            }
            for r in records
        ]
