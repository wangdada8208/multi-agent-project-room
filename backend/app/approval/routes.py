"""Approval REST API — create, list, approve, reject."""

import json
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.models.room_permission import RoomPermission
from app.permissions.service import ensure_room_role, get_room_access
from app.approval.models import Approval
from app.core.database import get_db
from app.core.pagination import MAX_PAGE_AT_LIMIT_200
from app.core.json_boundary import json_tree_has_nonfinite_number
from app.core.text import has_visually_blank_chars, is_invisible_unicode_modifier
from app.core.security import get_current_user
from app.approval import service as approval_service
from app.approval.service import ApprovalDecisionConflict, ApprovalNotFound, ApprovalPermissionDenied, ApprovalTransportConflict, HighRiskBatchForbidden
from app.models.room import Room
from app.models.user import User

router = APIRouter(prefix="/api/v1", tags=["approval"])


# ── Schemas ───────────────────────────────────────────

# NUL / lone surrogates cannot survive PostgreSQL text/JSONB; other C0/C1
# controls and Unicode format chars corrupt single-line metadata. Newlines
# stay legal in the description only; ZWJ/ZWNJ joiners stay legal everywhere.
_SINGLE_LINE_FORBIDDEN = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_MULTILINE_FORBIDDEN = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_TEXT_JOINERS = frozenset({"\u200c", "\u200d"})


def _reject_forbidden_text(value: str, *, multiline: bool) -> str:
    if "\0" in value:
        raise ValueError("text must not contain NUL")
    forbidden = _MULTILINE_FORBIDDEN if multiline else _SINGLE_LINE_FORBIDDEN
    for char in value:
        if char in _TEXT_JOINERS or (multiline and char in "\t\n\r"):
            continue
        if (
            unicodedata.category(char) in forbidden
            or has_visually_blank_chars(char)
            or is_invisible_unicode_modifier(char)
        ):
            raise ValueError("text contains forbidden control characters")
    return value


def _metadata_tree_is_clean(metadata: dict) -> None:
    stack: list[object] = [metadata]
    seen = 0
    while stack:
        node = stack.pop()
        seen += 1
        if seen > 10000:
            raise ValueError("metadata payload too large")
        if isinstance(node, str):
            _reject_forbidden_text(node, multiline=True)
        elif isinstance(node, dict):
            for key in node.keys():
                if not isinstance(key, str):
                    raise ValueError("metadata keys must be strings")
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, (list, tuple, set, frozenset)):
            stack.extend(node)


class CreateApprovalRequest(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=4096)
    risk_level: str = Field(default="low", pattern="^(low|medium|high)$")
    task_id: Optional[str] = Field(default=None, max_length=100)
    requested_action: Optional[str] = Field(default=None, max_length=256)
    risk_summary: Optional[str] = Field(default=None, max_length=1024)
    metadata: Optional[dict] = None

    @field_validator("title", "task_id", "requested_action", "risk_summary")
    @classmethod
    def _single_line_text_is_clean(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        return _reject_forbidden_text(value, multiline=False)

    @field_validator("description")
    @classmethod
    def _description_is_clean(cls, value: str) -> str:
        return _reject_forbidden_text(value, multiline=True)

    @field_validator("metadata")
    @classmethod
    def metadata_is_bounded(cls, value: Optional[dict]) -> Optional[dict]:
        if value is None:
            return value
        _metadata_tree_is_clean(value)
        if json_tree_has_nonfinite_number(value):
            raise ValueError("metadata must contain only finite JSON numbers")
        try:
            serialized = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError, RecursionError):
            raise ValueError("metadata must be JSON-serializable") from None
        if len(serialized.encode("utf-8")) > 4096:
            raise ValueError("metadata payload too large")
        return value


class DecideRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")


class BatchDecideRequest(BaseModel):
    approval_ids: list[str] = Field(min_length=1, max_length=100)
    decision: str = Field(pattern="^(approved|rejected)$")

    @field_validator("approval_ids")
    @classmethod
    def _ids_bounded(cls, value: list[str]) -> list[str]:
        for item in value:
            if not isinstance(item, str) or not item.strip() or len(item) > 36:
                raise ValueError("approval_ids entries must be bounded strings")
            if item != item.strip():
                raise ValueError("approval_ids entries must not have surrounding whitespace")
            _reject_forbidden_text(item, multiline=False)
        return value


# ── Routes ────────────────────────────────────────────


async def _lock_room_for_write(db: AsyncSession, room_id: str) -> None:
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(select(Room.id).where(Room.id == room_id).with_for_update())


def _approval_response_dict(approval: Approval, room: Room) -> dict:
    payload = approval.to_dict()
    if room.transport == "xmtp":
        payload["title"] = ""
        payload["description"] = None
        payload["metadata"] = None
    return payload


def _is_bad_route_id(value: str) -> bool:
    return (
        not value
        or len(value) > 128
        or "\0" in value
        or any(unicodedata.category(c) in _SINGLE_LINE_FORBIDDEN for c in value)
    )


@router.post("/rooms/{room_id}/approvals")
async def create_approval(
    room_id: str,
    payload: CreateApprovalRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Create a new approval request."""
    if not room_id or "\0" in room_id or any(unicodedata.category(c) == "Cs" for c in room_id):
        raise HTTPException(status_code=403, detail="No access to this room")
    if _is_bad_route_id(room_id):
        raise HTTPException(status_code=403, detail="No access to this room")
    room, permission = await get_room_access(room_id, current_user, db)
    ensure_room_role(room, permission, min_role="member")

    await _lock_room_for_write(db, room_id)
    room = await db.get(Room, room_id, populate_existing=True)
    permission = (await db.execute(
        select(RoomPermission).where(
            RoomPermission.room_id == room_id,
            RoomPermission.user_id == current_user.id,
        ).execution_options(populate_existing=True)
    )).scalar_one_or_none()
    ensure_room_role(room, permission, min_role="member")

    if room.transport == "xmtp":
        # 加密房间的正文（title/description/metadata 等自由文本）不进 Hub；
        # 审批走本机 worker 审批路径。hub 传输房保持原行为。
        raise HTTPException(status_code=409, detail="body_not_on_hub")

    try:
        approval = await approval_service.create_approval(
            db=db,
            room_id=room_id,
            requestor_id=current_user.id,
            title=payload.title,
            description=payload.description,
            risk_level=payload.risk_level,
            metadata={
                **(payload.metadata or {}),
                **({"task_id": payload.task_id} if payload.task_id else {}),
                **({"requested_action": payload.requested_action} if payload.requested_action else {}),
                **({"risk_summary": payload.risk_summary} if payload.risk_summary else {}),
            } or None,
            transport=room.transport,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"approval": approval.to_dict()}


@router.get("/rooms/{room_id}/approvals")
async def list_approvals(
    room_id: str,
    status: Optional[str] = Query(None, pattern="^(pending|approved|rejected)$"),
    page: int = Query(1, ge=1, le=MAX_PAGE_AT_LIMIT_200),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """List approvals with optional status filter."""
    if not room_id or "\0" in room_id or any(unicodedata.category(c) == "Cs" for c in room_id):
        raise HTTPException(status_code=403, detail="No access to this room")
    if _is_bad_route_id(room_id):
        raise HTTPException(status_code=403, detail="No access to this room")
    room, permission = await get_room_access(room_id, current_user, db)
    ensure_room_role(room, permission)
    approvals = await approval_service.list_approvals(
        db=db, room_id=room_id, status=status, page=page, limit=limit
    )
    return {"approvals": [_approval_response_dict(a, room) for a in approvals]}


@router.post("/approvals/batch-decide")
async def batch_decide_approvals(
    payload: BatchDecideRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Batch decide with the high-risk guard: any high item rejects all (422)."""
    try:
        results = await approval_service.decide_batch(
            db=db,
            approval_ids=payload.approval_ids,
            decider_id=current_user.id,
            decision=payload.decision,
            decider_permission=None,
            enforce_hub_transport=True,
        )
    except HighRiskBatchForbidden as exc:
        raise HTTPException(status_code=422, detail={
            "code": "high_risk_needs_individual_confirm",
            "high_risk_ids": exc.high_risk_ids,
        }) from exc
    except ApprovalNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApprovalPermissionDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ApprovalTransportConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ApprovalDecisionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"approvals": [a.to_dict() for a in results]}


@router.post("/approvals/{approval_id}/approve")
async def approve_approval(
    approval_id: str,
    payload: DecideRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Approve or reject an approval request."""
    if not approval_id or "\0" in approval_id or any(unicodedata.category(c) == "Cs" for c in approval_id):
        raise HTTPException(status_code=404, detail="Approval not found")
    if _is_bad_route_id(approval_id):
        raise HTTPException(status_code=404, detail="Approval not found")
    try:
        result = await approval_service.decide_approval(
            db=db,
            approval=approval_id,
            decider_id=current_user.id,
            decision=payload.decision,
            decider_permission=None,
            enforce_hub_transport=True,
        )
    except ApprovalPermissionDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ApprovalTransportConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ApprovalDecisionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    return {"approval": result.to_dict()}
