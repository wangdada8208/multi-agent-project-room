from __future__ import annotations
"""Approval service — create, list, approve, reject."""

import logging
from datetime import datetime, timezone, timedelta
import hashlib
import json
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.approval.models import Approval, ActionGrant
from app.models.room_permission import RoomPermission
from app.a2a import task_manager as tm
from app.ws.connection_manager import connection_manager

logger = logging.getLogger(__name__)


class ApprovalDecisionConflict(ValueError):
    """A terminal approval was asked to move to the opposite terminal state."""


def validate_approval_metadata(metadata: dict | None) -> None:
    """Reject grant/task metadata shapes that cannot survive the decision path."""
    if metadata is None:
        return
    if not isinstance(metadata, dict):
        raise ValueError("approval metadata must be an object")
    for key in ("scope", "action_type", "agent_name"):
        value = metadata.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > 100):
            raise ValueError(f"approval metadata {key} must be a string of at most 100 characters")
    params = metadata.get("params")
    if params is not None and not isinstance(params, (dict, list, str)):
        raise ValueError("approval metadata params must be an object, array, string, or null")
    task_id = metadata.get("task_id")
    if task_id is not None and (not isinstance(task_id, str) or len(task_id) > 100):
        raise ValueError("approval metadata task_id must be a string of at most 100 characters")


async def create_approval(
    db: AsyncSession,
    room_id: str,
    requestor_id: str,
    title: str,
    description: str = "",
    risk_level: str = "low",
    metadata: dict | None = None,
) -> Approval:
    """Create a new approval request."""
    validate_approval_metadata(metadata)
    task_id = (metadata or {}).get("task_id")
    if task_id:
        task = await tm.get_task(str(task_id))
        if task is None or task.get("room_id") != room_id:
            raise ValueError("task_id does not belong to this room")

    approval = Approval(
        room_id=room_id,
        requestor_id=requestor_id,
        title=title,
        description=description,
        risk_level=risk_level,
        status="pending",
        approval_meta=metadata,
    )
    db.add(approval)
    await db.commit()
    logger.info("approval created id=%s room=%s requestor=%s", approval.id, room_id, requestor_id)

    # Broadcast approval_update event
    approval_data = approval.to_dict()
    await connection_manager.broadcast(
        room_id,
        {'type': 'approval_update', 'approval': approval_data},
    )
    # Broadcast system message for human readability
    await connection_manager.broadcast(
        room_id,
        {'type': 'system', 'content': f'📋 审批请求: {title} ({risk_level})'},
    )
    if task_id:
        await tm.link_approval(str(task_id), approval.id)

    return approval


async def list_approvals(
    db: AsyncSession,
    room_id: str,
    status: str | None = None,
    page: int = 1,
    limit: int = 50,
) -> list[Approval]:
    """List approvals for a room, with optional status filter."""
    stmt = (
        select(Approval)
        .where(Approval.room_id == room_id)
        .order_by(Approval.created_at.desc())
    )
    if status:
        stmt = stmt.where(Approval.status == status)
    stmt = stmt.offset((page - 1) * limit).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def decide_approval(
    db: AsyncSession,
    approval: Approval,
    decider_id: str,
    decision: str,  # "approved" | "rejected"
    decider_permission: RoomPermission | None,
) -> Approval | None:
    """Approve or reject a pending approval exactly once."""
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be 'approved' or 'rejected'")
    if (
        decider_permission is None
        or decider_permission.room_id != approval.room_id
        or decider_permission.user_id != decider_id
        or decider_permission.role not in ("owner", "member")
    ):
        raise ValueError("Decider has insufficient role to decide approval")

    def terminal_or_conflict() -> Approval:
        if approval.status == decision:
            return approval
        raise ApprovalDecisionConflict(
            f"Approval already {approval.status}; cannot mark it {decision}"
        )

    if approval.status != "pending":
        return terminal_or_conflict()
    if decision == "approved":
        validate_approval_metadata(approval.approval_meta)

    now = datetime.now(timezone.utc)
    claim = await db.execute(
        update(Approval)
        .where(Approval.id == approval.id, Approval.status == "pending")
        .values(status=decision, decided_by=decider_id, decided_at=now)
        .execution_options(synchronize_session="evaluate")
    )
    if claim.rowcount != 1:
        await db.rollback()
        await db.refresh(approval)
        return terminal_or_conflict()

    await db.commit()
    logger.info("approval decided id=%s decision=%s decider=%s", approval.id, decision, decider_id)

    approval_data = approval.to_dict()
    room_id_local = approval.room_id
    await connection_manager.broadcast(
        room_id_local,
        {'type': 'approval_update', 'approval': approval_data},
    )
    emoji = '✅' if decision == 'approved' else '❌'
    status_text = '审批已批准' if decision == 'approved' else '审批已拒绝'
    await connection_manager.broadcast(
        room_id_local,
        {'type': 'system', 'content': f'{emoji} {status_text}: {approval.title}'},
    )
    if decision == "approved":
        meta = approval.approval_meta or {}
        scope = meta.get("scope") or meta.get("action_type") or "default"
        params = meta.get("params") or meta.get("action_params")
        agent_name = meta.get("agent_name") or "agent"
        action_grant = await issue_action_grant(
            db=db,
            approval=approval,
            scope=scope,
            params=params,
            granted_to_agent=agent_name,
        )
        approval_data["grant"] = action_grant.to_dict()

    task_id = (approval.approval_meta or {}).get("task_id")
    if task_id:
        if decision == "approved":
            await tm.link_approval(str(task_id), approval.id, status="working")
        else:
            await tm.cancel_task(str(task_id))

    return approval


def compute_params_hash(params: dict | list | str | None) -> str:
    """Compute deterministic SHA-256 hash of parameters."""
    if params is None:
        raw = ""
    elif isinstance(params, str):
        raw = params
    else:
        raw = json.dumps(params, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def issue_action_grant(
    db: AsyncSession,
    approval: Approval,
    scope: str = "default",
    params: dict | list | str | None = None,
    granted_to_agent: str = "agent",
    expires_in_seconds: int = 300,
) -> ActionGrant:
    """Issue a single-use ActionGrant cryptographically linked to an approved approval."""
    p_hash = compute_params_hash(params)
    now = datetime.now(timezone.utc)
    grant = ActionGrant(
        approval_id=approval.id,
        task_id=(approval.approval_meta or {}).get("task_id"),
        room_id=approval.room_id,
        granted_to_agent=granted_to_agent,
        scope=scope,
        params_hash=p_hash,
        expires_at=now + timedelta(seconds=expires_in_seconds),
        consumed_at=None,
    )
    db.add(grant)
    await db.commit()
    logger.info("action grant issued id=%s approval_id=%s scope=%s", grant.id, approval.id, scope)
    return grant


async def verify_and_consume_grant(
    db: AsyncSession,
    grant_id: str,
    scope: str,
    params: dict | list | str | None = None,
    agent_name: str | None = None,
) -> ActionGrant:
    """Verify grant validity, single-use, scope, expiration, and parameter integrity, then consume."""
    grant = await db.get(ActionGrant, grant_id)
    if not grant:
        raise ValueError("Action grant not found")
    if grant.consumed_at is not None:
        raise ValueError("Action grant has already been consumed")

    now = datetime.now(timezone.utc)
    expires_at = grant.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if now > expires_at:
        raise ValueError("Action grant has expired")

    if grant.scope != scope:
        raise ValueError(f"Action grant scope mismatch: expected {grant.scope}, got {scope}")

    if agent_name and grant.granted_to_agent.lower() != agent_name.lower():
        raise ValueError(f"Action grant recipient mismatch: expected {grant.granted_to_agent}, got {agent_name}")

    expected_hash = compute_params_hash(params)
    if grant.params_hash != expected_hash:
        raise ValueError("Action grant parameter hash mismatch: arguments have been tampered with")

    claim = await db.execute(
        update(ActionGrant)
        .where(ActionGrant.id == grant_id, ActionGrant.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    if claim.rowcount != 1:
        await db.rollback()
        raise ValueError("Action grant has already been consumed")
    await db.commit()
    await db.refresh(grant)
    logger.info("action grant consumed id=%s scope=%s", grant.id, scope)
    return grant
