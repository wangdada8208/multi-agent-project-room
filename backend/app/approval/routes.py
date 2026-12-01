"""Approval REST API — create, list, approve, reject."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, select
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.models.room_permission import RoomPermission
from app.permissions.service import ensure_room_role, get_room_access
from app.approval.models import Approval
from app.core.database import get_db
from app.core.security import get_current_user
from app.approval import service as approval_service
from app.approval.service import ApprovalDecisionConflict
from app.models.room import Room
from app.models.user import User

router = APIRouter(prefix="/api/v1", tags=["approval"])


# ── Schemas ───────────────────────────────────────────


class CreateApprovalRequest(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    description: str = ""
    risk_level: str = Field(default="low", pattern="^(low|medium|high)$")
    task_id: Optional[str] = None
    requested_action: Optional[str] = None
    risk_summary: Optional[str] = None
    metadata: Optional[dict] = None


class DecideRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")


# ── Routes ────────────────────────────────────────────


@router.post("/rooms/{room_id}/approvals")
async def create_approval(
    room_id: str,
    payload: CreateApprovalRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Create a new approval request."""
    room, permission = await get_room_access(room_id, current_user, db)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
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
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"approval": approval.to_dict()}


@router.get("/rooms/{room_id}/approvals")
async def list_approvals(
    room_id: str,
    status: Optional[str] = Query(None, pattern="^(pending|approved|rejected)$"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """List approvals with optional status filter."""
    room, permission = await get_room_access(room_id, current_user, db)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    ensure_room_role(room, permission)
    approvals = await approval_service.list_approvals(
        db=db, room_id=room_id, status=status, page=page, limit=limit
    )
    return {"approvals": [a.to_dict() for a in approvals]}


@router.post("/approvals/{approval_id}/approve")
async def approve_approval(
    approval_id: str,
    payload: DecideRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Approve or reject an approval request."""
    row = (await db.execute(
        select(Approval, Room, RoomPermission)
        .join(Room, Approval.room_id == Room.id)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == current_user.id,
            ),
        )
        .where(Approval.id == approval_id)
    )).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    approval, room, permission = row
    ensure_room_role(room, permission, min_role="member")
    if room.transport == "xmtp":
        raise HTTPException(status_code=409, detail="body_not_on_hub")
    try:
        result = await approval_service.decide_approval(
            db=db,
            approval=approval,
            decider_id=current_user.id,
            decision=payload.decision,
            decider_permission=permission,
        )
    except ApprovalDecisionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    return {"approval": result.to_dict()}
