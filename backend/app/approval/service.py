from __future__ import annotations
"""Approval service — create, list, approve, reject."""

import logging
import math
from datetime import datetime, timezone, timedelta
import hashlib
import json
import unicodedata
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.orm.attributes import set_committed_value

from app.approval.models import Approval, ActionGrant
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.a2a import task_manager as tm
from app.a2a.models import A2ATask
from app.core.json_boundary import json_tree_has_nonfinite_number
from app.core.text import has_visually_blank_chars, is_invisible_unicode_modifier
from app.ws.connection_manager import connection_manager

logger = logging.getLogger(__name__)


class ApprovalDecisionConflict(ValueError):
    """A terminal approval was asked to move to the opposite terminal state."""


class ApprovalTransportConflict(ValueError):
    """The Hub decision path cannot carry plaintext for this room transport."""


class ApprovalPermissionDenied(ValueError):
    """The decider is not a current room member with decision authority."""


class HighRiskBatchForbidden(ValueError):
    """A batch decision payload contained high-risk approvals (Wave 128B).

    High-risk items must be confirmed one by one through the single-decision
    channel; the whole batch is rejected with zero writes.
    """

    def __init__(self, high_risk_ids: list[str]):
        super().__init__("high_risk_needs_individual_confirm")
        self.high_risk_ids = list(high_risk_ids)


class ApprovalNotFound(LookupError):
    """A batch payload named an approval id that does not exist."""


_METADATA_TEXT_JOINERS = frozenset({"\u200c", "\u200d"})
_FORBIDDEN_TEXT_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})


def _reject_forbidden_metadata_text(value: str) -> None:
    for char in value:
        if char in _METADATA_TEXT_JOINERS or char in "\t\n\r":
            continue
        if (
            unicodedata.category(char) in _FORBIDDEN_TEXT_CATEGORIES
            or has_visually_blank_chars(char)
            or is_invisible_unicode_modifier(char)
        ):
            raise ValueError("approval metadata contains forbidden control characters")


def _validate_metadata_tree(metadata: dict) -> None:
    """Walk every key/value iteratively (no recursion limit) rejecting text
    PostgreSQL JSONB/text cannot store, e.g. NUL and lone surrogates."""
    stack: list[object] = [metadata]
    seen = 0
    while stack:
        node = stack.pop()
        seen += 1
        if seen > 10000:
            raise ValueError("approval metadata payload too large")
        if isinstance(node, str):
            _reject_forbidden_metadata_text(node)
        elif isinstance(node, dict):
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, (list, tuple, set, frozenset)):
            stack.extend(node)


def _check_single_line_identifier(value: str, message: str) -> None:
    if any(
        unicodedata.category(c) in _FORBIDDEN_TEXT_CATEGORIES
        or has_visually_blank_chars(c)
        or is_invisible_unicode_modifier(c)
        for c in value
    ):
        raise ValueError(message)


def _require_storable_text(value: str | None, field: str) -> None:
    """Reject NUL / lone surrogates that would fail at the PostgreSQL layer."""
    if value is None:
        return
    if "\0" in value or any(unicodedata.category(c) == "Cs" for c in value):
        raise ValueError(f"approval {field} must not contain NUL or invalid characters")


def validate_approval_metadata(metadata: dict | None) -> None:
    """Reject grant/task metadata shapes that cannot survive the decision path."""
    if metadata is None:
        return
    if not isinstance(metadata, dict):
        raise ValueError("approval metadata must be an object")
    for key in ("scope", "action_type", "agent_name"):
        value = metadata.get(key)
        if value is not None:
            if not isinstance(value, str) or len(value) > 100:
                raise ValueError(f"approval metadata {key} must be a string of at most 100 characters")
            # Single-line identifiers: newline/tab are forbidden here even
            # though free-form params text may carry them (tree walk below).
            _require_storable_text(value, key)
            _check_single_line_identifier(value, f"approval metadata {key} must be a string of at most 100 characters")
    params = metadata.get("params")
    if params is not None and not isinstance(params, (dict, list, str)):
        raise ValueError("approval metadata params must be an object, array, string, or null")
    task_id = metadata.get("task_id")
    if task_id is not None:
        if not isinstance(task_id, str) or len(task_id) > 100:
            raise ValueError("approval metadata task_id must be a string of at most 100 characters")
        _require_storable_text(task_id, "task_id")
        _check_single_line_identifier(task_id, "approval metadata task_id must be a string of at most 100 characters")
    _validate_metadata_tree(metadata)
    if json_tree_has_nonfinite_number(metadata):
        raise ValueError("approval metadata must contain only finite JSON numbers")
    try:
        serialized = json.dumps(metadata, ensure_ascii=False)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("approval metadata must be JSON-serializable") from None
    if len(serialized.encode("utf-8")) > 4096:
        raise ValueError("approval metadata payload too large")


def approval_broadcast_dict(approval: Approval, transport: str | None) -> dict:
    payload = approval.to_dict()
    if transport == "xmtp":
        payload["title"] = ""
        payload["description"] = None
        payload["metadata"] = None
    return payload


async def _broadcast_approval_frames(room_id: str, approval_data: dict, system_text: str) -> None:
    await connection_manager.broadcast(
        room_id,
        {'type': 'approval_update', 'approval': approval_data},
    )
    await connection_manager.broadcast(
        room_id,
        {'type': 'system', 'content': system_text},
    )


def _validate_grant_id_chars(grant_id: str) -> None:
    if len(grant_id) > 128 or any(
        unicodedata.category(c) in _FORBIDDEN_TEXT_CATEGORIES
        or has_visually_blank_chars(c)
        or is_invisible_unicode_modifier(c)
        for c in grant_id
    ):
        raise ValueError("Action grant not found")


async def _task_rt(db: AsyncSession, room_id: str, task_id: str) -> tuple[str | None, str | None]:
    row = (await db.execute(
        select(A2ATask.room_id, Room.transport)
        .select_from(A2ATask)
        .outerjoin(Room, Room.id == room_id)
        .where(A2ATask.id == task_id)
    )).first()
    return (row[0], row[1]) if row is not None else (None, None)


async def create_approval(
    db: AsyncSession, room_id: str, requestor_id: str, title: str, description: str = "",
    risk_level: str = "low", metadata: dict|None = None, transport: str|None = None,
) -> Approval:
    """Create a new approval request."""
    validate_approval_metadata(metadata)
    task_id = (metadata or {}).get("task_id")
    if task_id:
        if transport is None: task_room_id, transport = await _task_rt(db, room_id, str(task_id))
        else: task_room_id = await db.scalar(select(A2ATask.room_id).where(A2ATask.id == str(task_id)))
        task = {"room_id": task_room_id} if task_room_id is not None else None
        if task is None or task.get("room_id") != room_id: raise ValueError("task_id does not belong to this room")
    approval = Approval(room_id=room_id, requestor_id=requestor_id, title=title, description=description, risk_level=risk_level, status="pending", approval_meta=metadata)
    db.add(approval)
    try:
        _chk_create(room_id, requestor_id, title, description, risk_level)
    except ValueError:
        db.expunge(approval)
        raise
    _require_storable_text(title, "title")
    _require_storable_text(description, "description")
    if transport is None:
        transport = await db.scalar(select(Room.transport).where(Room.id == room_id))
    await db.commit()
    logger.info("approval created id=%s room=%s requestor=%s", approval.id, room_id, requestor_id)

    # Broadcast approval_update event
    approval_data = approval_broadcast_dict(approval, transport)
    # Broadcast system message for human readability
    system_text = f'📋 审批请求 ({risk_level})' if transport == "xmtp" else f'📋 审批请求: {title} ({risk_level})'
    await _broadcast_approval_frames(room_id, approval_data, system_text)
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
    if not isinstance(room_id, str) or not room_id or "\0" in room_id or any(unicodedata.category(c) == "Cs" for c in room_id):
        raise ValueError("room_id must be a valid string")
    if status is not None and status not in ("pending", "approved", "rejected"):
        raise ValueError("status must be 'pending', 'approved', or 'rejected'")
    if type(page) is not int or page < 1:
        raise ValueError("page must be a positive integer")
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    stmt = (
        select(Approval)
        .where(Approval.room_id == room_id)
        .order_by(Approval.created_at.desc(), Approval.id.desc())
    )
    if status:
        stmt = stmt.where(Approval.status == status)
    stmt = stmt.offset((page - 1) * limit).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def _load_decision_states_batch(
    db: AsyncSession,
    approval_ids: list[str],
    decider_id: str,
    room_by_id: dict[str, str],
) -> dict[tuple[str, str], tuple[Approval | None, Room | None, RoomPermission | None, User | None]]:
    """Batch-load and lock (PG17) approval/room/permission/decider rows in ascending room order."""
    if not approval_ids:
        return {}
    if db.get_bind().dialect.name != "postgresql":
        rows = (await db.execute(
            select(Approval, Room, RoomPermission, User)
            .select_from(Approval)
            .outerjoin(Room, Room.id == Approval.room_id)
            .outerjoin(
                RoomPermission,
                (RoomPermission.room_id == Room.id) & (RoomPermission.user_id == decider_id),
            )
            .outerjoin(User, User.id == decider_id)
            .where(Approval.id.in_(approval_ids))
            .execution_options(populate_existing=True)
        )).all()
        return {(row[0].id, decider_id): (row[0], row[1], row[2], row[3]) for row in rows}
    room_ids = sorted({room_by_id[aid] for aid in approval_ids if aid in room_by_id})
    if not room_ids:
        return {}
    room_cte = (
        select(Room)
        .where(Room.id.in_(room_ids))
        .order_by(Room.id)
        .with_for_update(of=Room)
        .cte("locked_batch_decision_rooms")
    )
    LockedRoom = aliased(Room, room_cte)
    permission_cte = (
        select(RoomPermission)
        .select_from(RoomPermission)
        .join(room_cte, RoomPermission.room_id == room_cte.c.id)
        .where(RoomPermission.user_id == decider_id)
        .order_by(RoomPermission.room_id)
        .with_for_update(of=RoomPermission)
        .cte("locked_batch_decision_permissions")
    )
    LockedPermission = aliased(RoomPermission, permission_cte)
    rows = (await db.execute(
        select(Approval, LockedRoom, LockedPermission, User)
        .select_from(Approval)
        .join(room_cte, room_cte.c.id == Approval.room_id)
        .outerjoin(permission_cte, permission_cte.c.room_id == room_cte.c.id)
        .outerjoin(User, User.id == decider_id)
        .where(Approval.id.in_(approval_ids))
        .execution_options(populate_existing=True)
    )).all()
    return {(row[0].id, decider_id): (row[0], row[1], row[2], row[3]) for row in rows}


async def _load_decision_state(
    db: AsyncSession,
    approval_id: str,
    decider_id: str,
) -> tuple[Approval | None, Room | None, RoomPermission | None, User | None]:
    """Load approval, room, permission and decider at the write serialization point."""
    batch_states = db.info.get("approval.decide_batch_states")
    if batch_states is not None:
        return batch_states.get((approval_id, decider_id), (None, None, None, None))
    if db.get_bind().dialect.name != "postgresql":
        approval = await db.get(Approval, approval_id, populate_existing=True)
        if approval is None:
            return None, None, None, None
        room = await db.get(Room, approval.room_id, populate_existing=True)
        decider = await db.get(User, decider_id, populate_existing=True)
        permission = (await db.execute(
            select(RoomPermission).where(
                RoomPermission.room_id == approval.room_id,
                RoomPermission.user_id == decider_id,
            ).execution_options(populate_existing=True)
        )).scalar_one_or_none()
        return approval, room, permission, decider

    # PostgreSQL applies each CTE in dependency order: first lock the room row,
    # then lock and read the permission row.  Member removal and room close use
    # the same room row lock, so a blocked read cannot consume a stale
    # pre-removal permission after the removal commits.
    room_cte = (
        select(Room)
        .join(Approval, Approval.room_id == Room.id)
        .where(Approval.id == approval_id)
        .with_for_update(of=Room)
        .cte("locked_decision_room")
    )
    LockedRoom = aliased(Room, room_cte)
    permission_cte = (
        select(RoomPermission)
        .select_from(RoomPermission)
        .join(room_cte, RoomPermission.room_id == room_cte.c.id)
        .where(RoomPermission.user_id == decider_id)
        .with_for_update(of=RoomPermission)
        .cte("locked_decision_permission")
    )
    LockedPermission = aliased(RoomPermission, permission_cte)
    row = (await db.execute(
        select(Approval, LockedRoom, LockedPermission, User)
        .select_from(Approval)
        .join(room_cte, room_cte.c.id == Approval.room_id)
        .outerjoin(permission_cte, permission_cte.c.room_id == room_cte.c.id)
        .outerjoin(User, User.id == decider_id)
        .where(Approval.id == approval_id)
        .execution_options(populate_existing=True)
    )).first()
    if row is None:
        return None, None, None, None
    return row


async def decide_approval(
    db: AsyncSession,
    approval: Approval | str,
    decider_id: str,
    decision: str,  # "approved" | "rejected"
    decider_permission: RoomPermission | None,
    enforce_hub_transport: bool = False,
    *,
    commit: bool = True,
    claimed_transports: dict[str, str | None] | None = None,
) -> Approval | None:
    """Approve or reject a pending approval exactly once."""
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be 'approved' or 'rejected'")

    approval_id = approval.id if isinstance(approval, Approval) else str(approval)
    approval, room, fresh_permission, decider = await _load_decision_state(
        db, approval_id, decider_id
    )
    if approval is None:
        return None
    if (
        decider_permission is not None
        and (
            decider_permission.room_id != approval.room_id
            or decider_permission.user_id != decider_id
            or decider_permission.role not in ("owner", "member")
        )
    ):
        raise ApprovalPermissionDenied("Decider has insufficient role to decide approval")
    if not (room and room.is_active
            and decider and getattr(decider, "is_active", True) and decider.user_type == "human"
            and fresh_permission and fresh_permission.role in ("owner", "member")):
        raise ApprovalPermissionDenied("Decider has insufficient role to decide approval")
    if enforce_hub_transport and room.transport == "xmtp":
        raise ApprovalTransportConflict("body_not_on_hub")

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
        if commit:
            await db.rollback()
        await db.refresh(approval)
        return terminal_or_conflict()

    room_id_local = approval.room_id
    transport = room.transport if room else None
    approval_data = approval_broadcast_dict(approval, transport)
    emoji = '✅' if decision == 'approved' else '❌'
    status_text = '审批已批准' if decision == 'approved' else '审批已拒绝'
    system_text = f'{emoji} {status_text}' if transport == "xmtp" else f'{emoji} {status_text}: {approval.title}'

    if decision == "approved":
        meta = approval.approval_meta or {}
        scope = meta.get("scope") or meta.get("action_type") or "default"
        params = meta.get("params") or meta.get("action_params")
        agent_name = meta.get("agent_name") or "agent"
        await issue_action_grant(
            db=db,
            approval=approval,
            scope=scope,
            params=params,
            granted_to_agent=agent_name,
            commit=False,
        )

    if commit:
        await db.commit()
        logger.info("approval decided id=%s decision=%s decider=%s", approval.id, decision, decider_id)
        await _broadcast_approval_frames(room_id_local, approval_data, system_text)

        task_id = (approval.approval_meta or {}).get("task_id")
        if task_id:
            if decision == "approved":
                await tm.link_approval(str(task_id), approval.id, status="working")
            else:
                await tm.cancel_task(str(task_id))
    elif claimed_transports is not None:
        claimed_transports[approval.id] = transport

    return approval


async def decide_batch(
    db: AsyncSession,
    approval_ids: list[str],
    decider_id: str,
    decision: str,
    decider_permission: RoomPermission | None = None,
    enforce_hub_transport: bool = False,
) -> list[Approval]:
    """Decide many approvals, with the high-risk batch guard (Wave 128B).

    Any ``risk_level == "high"`` item rejects the WHOLE batch
    (:class:`HighRiskBatchForbidden`, zero writes) — high-risk approvals
    must go through individual confirmation. The single-item
    :func:`decide_approval` CAS semantics are reused unchanged per item,
    but the batch runs them in ONE transaction: any later failure (a
    terminal conflict, a permission refusal in another room, an XMTP
    transport conflict) rolls back every earlier item instead of leaving
    a silently half-decided batch behind. Items are claimed in ascending
    (room_id, approval_id) order so concurrent batches take room locks in
    the same global order; results and broadcasts follow input order.
    """
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be 'approved' or 'rejected'")
    if not isinstance(approval_ids, (list, tuple)):
        raise ValueError("approval_ids must be a list")
    for raw_id in approval_ids:
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError("approval_ids entries must be non-empty strings")
        _require_storable_text(raw_id, "approval_id")
        if len(raw_id) > 128 or raw_id != raw_id.strip():
            raise ValueError("approval_ids entries must be non-empty strings")
        _check_single_line_identifier(raw_id, "approval_ids entries must be non-empty strings")
    ordered_ids = list(dict.fromkeys(str(a) for a in approval_ids))
    if not ordered_ids:
        raise ValueError("approval_ids must not be empty")
    rows = (await db.execute(
        select(Approval.id, Approval.risk_level, Approval.room_id)
        .where(Approval.id.in_(ordered_ids))
    )).all()
    risk_by_id = {row[0]: row[1] for row in rows}
    room_by_id = {row[0]: row[2] for row in rows}
    missing = [aid for aid in ordered_ids if aid not in risk_by_id]
    if missing:
        raise ApprovalNotFound(f"approval not found: {missing[0]}")
    high_risk_ids = [aid for aid in ordered_ids if risk_by_id.get(aid) == "high"]
    if high_risk_ids:
        raise HighRiskBatchForbidden(high_risk_ids)
    process_ids = sorted(ordered_ids, key=lambda aid: (room_by_id[aid], aid))
    results_by_id: dict[str, Approval] = {}
    claimed_transports: dict[str, str | None] = {}
    side_effects: list[tuple[str, str, dict, str, str | None]] = []
    try:
        if len(process_ids) > 1:
            batch_states = await _load_decision_states_batch(db, process_ids, decider_id, room_by_id)
            db.info["approval.decide_batch_states"] = batch_states
        for approval_id in process_ids:
            result = await decide_approval(
                db=db, approval=approval_id, decider_id=decider_id, decision=decision,
                decider_permission=decider_permission,
                enforce_hub_transport=enforce_hub_transport,
                commit=False,
                claimed_transports=claimed_transports,
            )
            if result is None:
                raise ApprovalNotFound(f"approval not found: {approval_id}")
            results_by_id[approval_id] = result
        for approval_id in ordered_ids:
            if approval_id not in claimed_transports:
                continue
            result = results_by_id[approval_id]
            transport = claimed_transports[approval_id]
            payload = approval_broadcast_dict(result, transport)
            emoji = '✅' if decision == 'approved' else '❌'
            status_text = '审批已批准' if decision == 'approved' else '审批已拒绝'
            system_text = (
                f'{emoji} {status_text}' if transport == "xmtp"
                else f'{emoji} {status_text}: {result.title}'
            )
            task_id = (result.approval_meta or {}).get("task_id")
            side_effects.append((
                result.room_id, result.id, payload, system_text, str(task_id) if task_id else None,
            ))
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    finally:
        db.info.pop("approval.decide_batch_states", None)
    for room_id_local, decided_id, payload, system_text, task_id in side_effects:
        logger.info("approval decided id=%s decision=%s decider=%s", decided_id, decision, decider_id)
        await _broadcast_approval_frames(room_id_local, payload, system_text)
        if task_id:
            if decision == "approved":
                await tm.link_approval(task_id, decided_id, status="working")
            else:
                await tm.cancel_task(task_id)
    return [results_by_id[aid] for aid in ordered_ids]


def compute_params_hash(params: dict | list | str | None) -> str:
    """Compute deterministic SHA-256 hash of parameters."""
    if params is None:
        raw = ""
    elif isinstance(params, str):
        raw = params
    else:
        if json_tree_has_nonfinite_number(params):
            raise ValueError("params must contain only finite JSON numbers")
        try:
            raw = json.dumps(params, sort_keys=True, ensure_ascii=False)
        except (TypeError, ValueError, RecursionError):
            raise ValueError("params must be JSON-serializable") from None
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def issue_action_grant(
    db: AsyncSession,
    approval: Approval,
    scope: str = "default",
    params: dict | list | str | None = None,
    granted_to_agent: str = "agent",
    expires_in_seconds: int = 300,
    *,
    commit: bool = True,
) -> ActionGrant:
    """Issue a single-use ActionGrant cryptographically linked to an approved approval."""
    if (
        isinstance(expires_in_seconds, bool)
        or not isinstance(expires_in_seconds, (int, float))
        or not math.isfinite(expires_in_seconds)
        or abs(expires_in_seconds) > 86400
    ):
        raise ValueError("expires_in_seconds must be finite and within [-86400, 86400]")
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
    await db.flush()
    if commit:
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
    if not isinstance(grant_id, str) or not grant_id:
        raise ValueError("Action grant not found")
    _require_storable_text(grant_id, "grant_id")
    _validate_grant_id_chars(grant_id)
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
        .where(
            ActionGrant.id == grant_id,
            ActionGrant.consumed_at.is_(None),
            ActionGrant.expires_at > now,
        )
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if claim.rowcount != 1:
        await db.rollback()
        raise ValueError("Action grant has already been consumed")
    await db.commit()
    set_committed_value(grant, "consumed_at", now)
    logger.info("action grant consumed id=%s scope=%s", grant.id, scope)
    return grant


def _chk_create(room_id: str, requestor_id: str, title: str, description: str, risk_level: str) -> None:
    if not isinstance(room_id, str) or not room_id or not isinstance(requestor_id, str) or not requestor_id:
        raise ValueError("room_id and requestor_id must be non-empty strings")
    if risk_level not in ("low", "medium", "high"):
        raise ValueError("risk_level must be 'low', 'medium', or 'high'")
    if not isinstance(title, str) or not title.strip() or not isinstance(description, str):
        raise ValueError("title must be a non-empty string and description must be a string")
